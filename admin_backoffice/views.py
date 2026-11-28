import logging

from django.conf import settings
from django.contrib import messages
from django.contrib.auth import login as auth_login
from django.contrib.auth.mixins import LoginRequiredMixin, UserPassesTestMixin
from django.core.exceptions import PermissionDenied
from django.db.models import Count, Q, Sum
from django.db.models.deletion import ProtectedError
from django.http import Http404, HttpResponse, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse, reverse_lazy
from django.utils import timezone
from django.views.decorators.http import require_POST
from django.views.generic import CreateView, DeleteView, ListView, TemplateView, UpdateView

from accounts.forms import FrenchPasswordResetForm
from accounts.models import User
from ai.models import AiDraftEntry, Conversation, Message
from ai.providers import (
    XAI_CHAT_BASE,
    list_ai_models,
    probe_models_tools,
    probe_models_vision,
    text_provider,
    test_ai_connection,
    voice_agent_config,
    voice_config,
)
from billing.models import Plan, Subscription
from companies.models import Company

from .access import staff_required, user_is_admin
from .agent_prompts import (
    DEFAULT_ADMIN_PROMPT,
    DEFAULT_GLOBAL_PROMPT,
    TIER_LABELS,
    admin_prompt_text,
    default_prompt_for_plan,
    effective_plan_prompt,
    global_prompt_text,
    tier_for_plan,
)
from .audit import journaliser
from .email_templates import (
    EMAIL_DEFINITIONS,
    get_definition,
    render_email,
    template_values,
)
from .forms import (
    CompanyAdminForm,
    EmailTemplateForm,
    PlanAdminForm,
    SiteConfigurationForm,
    SmsSendForm,
    SmsTemplateForm,
    SubscriptionAdminForm,
    UserAdminForm,
)
from .integrations import (
    integration_cards,
    probe,
    probe_smtp,
    smtp_material,
    stripe_material,
)
from .models import BannedIP, EmailTemplate, SiteConfiguration, SmsMessage, SmsTemplate, SystemLog, VisitorHit
from .sms import (
    dispatch_sms,
    ensure_providers,
    get_settings,
    provider_card,
    save_provider_post,
    send_test_sms,
    test_provider,
)

logger = logging.getLogger(__name__)


def _variation_pourcent(actuelle, precedente):
    """Variation entre deux périodes, en %. None s'il n'y a pas de base de comparaison."""
    if precedente <= 0:
        return None
    return round((actuelle - precedente) / precedente * 100)


def _serie_quotidienne(queryset, champ_date, jours, maintenant=None):
    """Compte journalier d'un queryset sur les N derniers jours (barres CSS sans librairie)."""
    maintenant = maintenant or timezone.now()
    serie = []
    for decalage in range(jours - 1, -1, -1):
        debut = (maintenant - timezone.timedelta(days=decalage)).replace(
            hour=0, minute=0, second=0, microsecond=0
        )
        fin = debut + timezone.timedelta(days=1)
        total = queryset.filter(
            **{f"{champ_date}__gte": debut, f"{champ_date}__lt": fin}
        ).count()
        serie.append({"label": debut.strftime("%d/%m"), "total": total})
    maximum = max((point["total"] for point in serie), default=0)
    for point in serie:
        point["hauteur"] = round(point["total"] / maximum * 100) if maximum else 0
    return serie


class AdminStaffMixin(LoginRequiredMixin, UserPassesTestMixin):
    """Réservé au personnel actif. Un client connecté reçoit 403, jamais le cockpit."""

    admin_section = ""
    crumbs_label = "Administration"

    def test_func(self):
        return user_is_admin(self.request.user)

    def handle_no_permission(self):
        if self.request.user.is_authenticated:
            raise PermissionDenied("Accès réservé à l'administration.")
        return super().handle_no_permission()

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["admin_section"] = self.admin_section
        context["crumbs_label"] = self.crumbs_label
        return context


class AdminFormMixin(AdminStaffMixin):
    page_title = ""
    page_sub = ""
    cancel_url_name = ""
    success_message = "Enregistré."

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["page_title"] = self.page_title
        context["page_sub"] = self.page_sub
        if self.cancel_url_name:
            context["cancel_url"] = reverse(self.cancel_url_name)
        return context

    def form_valid(self, form):
        response = super().form_valid(form)
        messages.success(self.request, self.success_message)
        journaliser(self.request, f"{self.success_message} — {self.object}")
        return response


class DashboardView(AdminStaffMixin, TemplateView):
    """Tableau de bord : indicateurs réels, tendances 30 j et graphique 14 j.

    Chaque famille d'indicateurs est isolée : un échec est journalisé et le
    reste du tableau de bord s'affiche quand même (état « indisponible »
    explicite, jamais un masquage silencieux).
    """

    template_name = "admin_backoffice/dashboard.html"
    admin_section = "dashboard"
    crumbs_label = "Vue d'ensemble"

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        maintenant = timezone.now()
        limite_30j = maintenant - timezone.timedelta(days=30)
        limite_60j = maintenant - timezone.timedelta(days=60)

        context.update({
            "total_users": "—",
            "users_nouveaux_30j": None,
            "users_variation": None,
            "users_series": [],
            "recent_users": [],
            "total_companies": "—",
            "companies_nouveaux_30j": None,
            "companies_variation": None,
            "mrr": "—",
            "mrr_abonnements": None,
            "subs_past_due": 0,
            "subs_par_statut": [],
            "total_plans": "—",
            "plans_actifs": None,
            "ai_validation_rate": "—",
            "total_ai_drafts": "—",
            "ai_pending_drafts": "—",
            "ai_messages": None,
            "ai_conversations": None,
            "recent_companies": [],
            "recent_logs": [],
        })

        try:
            from core.demo import exclude_demo_users

            user_qs = exclude_demo_users(User.objects.all())
            nouveaux_30j = user_qs.filter(created_at__gte=limite_30j).count()
            nouveaux_precedents = user_qs.filter(
                created_at__gte=limite_60j, created_at__lt=limite_30j
            ).count()
            context.update({
                "total_users": user_qs.count(),
                "users_nouveaux_30j": nouveaux_30j,
                "users_variation": _variation_pourcent(nouveaux_30j, nouveaux_precedents),
                "users_series": _serie_quotidienne(user_qs, "created_at", 14, maintenant),
                "recent_users": user_qs.order_by("-created_at")[:6],
            })
        except Exception as exc:
            logger.error("Dashboard : indicateurs utilisateurs indisponibles : %s", exc)
            context["users_indisponible"] = True

        try:
            societes_30j = Company.objects.filter(created_at__gte=limite_30j).count()
            societes_precedentes = Company.objects.filter(
                created_at__gte=limite_60j, created_at__lt=limite_30j
            ).count()
            context.update({
                "total_companies": Company.objects.count(),
                "recent_companies": Company.objects.select_related("owner").order_by("-created_at")[:5],
                "companies_nouveaux_30j": societes_30j,
                "companies_variation": _variation_pourcent(societes_30j, societes_precedentes),
            })
        except Exception as exc:
            logger.error("Dashboard : indicateurs sociétés indisponibles : %s", exc)
            context["companies_indisponible"] = True

        try:
            abonnements_actifs = Subscription.objects.filter(status__in=["active", "trialing"])
            mrr_val = abonnements_actifs.aggregate(total=Sum("plan__price_eur"))["total"] or 0
            par_statut = {
                ligne["status"]: ligne["total"]
                for ligne in Subscription.objects.values("status").annotate(total=Count("id"))
            }
            context.update({
                "mrr": f"{mrr_val:,.2f} €",
                "mrr_abonnements": abonnements_actifs.count(),
                "subs_past_due": par_statut.get("past_due", 0) + par_statut.get("unpaid", 0),
                "subs_par_statut": [
                    {"code": code, "label": label, "total": par_statut.get(code, 0)}
                    for code, label in Subscription.STATUSES
                ],
                "total_plans": Plan.objects.count(),
                "plans_actifs": Plan.objects.filter(is_active=True).count(),
            })
        except Exception as exc:
            logger.error("Dashboard : indicateurs facturation indisponibles : %s", exc)
            context["facturation_indisponible"] = True

        try:
            drafts = AiDraftEntry.objects.all()
            total = drafts.count()
            valides = drafts.filter(status="validated").count()
            context.update({
                "ai_validation_rate": f"{(valides / total * 100):.1f}%" if total > 0 else "0%",
                "total_ai_drafts": total,
                "ai_pending_drafts": drafts.filter(status="pending").count(),
                "ai_messages": Message.objects.count(),
                "ai_conversations": Conversation.objects.count(),
            })
        except Exception as exc:
            logger.error("Dashboard : indicateurs IA indisponibles : %s", exc)
            context["ia_indisponible"] = True

        try:
            context["recent_logs"] = SystemLog.objects.select_related("user").order_by("-timestamp")[:8]
        except Exception as exc:
            logger.error("Dashboard : journal système indisponible : %s", exc)
            context["logs_indisponible"] = True

        return context


class SiteSettingsView(AdminStaffMixin, TemplateView):
    template_name = "admin_backoffice/settings.html"
    admin_section = "settings"
    crumbs_label = "Paramètres"

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        config, _ = SiteConfiguration.objects.get_or_create(id=1)
        smtp = smtp_material()
        stripe = stripe_material()
        context["config"] = config
        context["form"] = kwargs.get("form") or SiteConfigurationForm(instance=config)
        context["smtp_status"] = smtp
        context["stripe_configured"] = stripe["configured"]
        context["sms_providers"] = [provider_card(row) for row in ensure_providers()]
        context["sms_active"] = get_settings().active_provider
        context["test_email"] = self.request.user.email or ""
        context["test_phone"] = getattr(self.request.user, "phone", "") or ""
        context["secrets"] = {
            "smtp_password": bool(smtp["password"]),
            "stripe_secret_key": bool(config.stripe_secret_key),
            "stripe_publishable_key": bool(config.stripe_publishable_key),
            "stripe_webhook_secret": bool(config.stripe_webhook_secret),
            "llm_api_key": bool(config.llm_api_key),
            "xai_api_key": bool(config.xai_api_key),
            "aminia_api_key": bool(config.aminia_api_key),
            "insee_api_key": bool(config.insee_api_key),
            "einvoicing_api_key": bool(config.einvoicing_api_key),
            "elevenlabs_api_key": bool(config.elevenlabs_api_key),
        }
        context["ai_defaults"] = {
            "qwen": getattr(settings, "LLM_BASE_URL", "") or "http://localhost:8000/v1",
            "ollama": getattr(settings, "OLLAMA_BASE_URL", "") or "http://localhost:11434/v1",
            "xai": XAI_CHAT_BASE,
        }
        # État réel de la connexion (base de données > variables d'environnement).
        context["ai_effective"] = {
            "chat": text_provider(),
            "voice": voice_config(),
            "speech": voice_agent_config(),
        }
        # Instructions réellement envoyées à l'agent (lecture seule ici,
        # modifiables sur la page « Consignes de l'agent »).
        context["ai_admin_prompt"] = admin_prompt_text()
        context["ai_global_prompt"] = global_prompt_text()
        return context

    def post(self, request, *args, **kwargs):
        config, _ = SiteConfiguration.objects.get_or_create(id=1)
        form = SiteConfigurationForm(request.POST, instance=config)
        if form.is_valid():
            form.save()
            messages.success(request, "Configuration mise à jour.")
            journaliser(request, "Configuration du site mise à jour.")
            return redirect("admin_backoffice:settings")
        messages.error(request, "La configuration n'a pas pu être enregistrée.")
        return self.render_to_response(self.get_context_data(form=form))


@staff_required
@require_POST
def settings_test(request):
    """Tests réels depuis le centre de configuration, sans exposer les secrets."""
    action = (request.POST.get("action") or "").strip()
    anchors = {
        "smtp": "email",
        "stripe": "stripe",
        "sms": "sms",
        "einvoicing": "einvoicing",
    }
    if action == "smtp":
        result = probe_smtp(request.POST.get("recipient") or "")
    elif action == "stripe":
        result = probe("stripe")
    elif action == "sms":
        provider = (request.POST.get("provider") or "").strip()
        recipient = (request.POST.get("recipient") or "").strip()
        if not provider:
            result = {"ok": False, "message": "SMS : choisissez un fournisseur."}
        elif not recipient:
            result = {"ok": False, "message": "SMS : indiquez un numéro de test."}
        else:
            result = send_test_sms(provider, recipient, actor=request.user)
    elif action == "einvoicing":
        config = SiteConfiguration.objects.filter(pk=1).first()
        enabled = bool(getattr(config, "einvoicing_enabled", False))
        configured = bool((getattr(config, "einvoicing_api_url", "") or "").strip())
        if enabled and configured:
            result = {
                "ok": True,
                "message": "Facturation électronique : activation et URL de dépôt renseignées.",
            }
        else:
            result = {
                "ok": False,
                "message": "Facturation électronique : activez le module et renseignez l'URL de dépôt.",
            }
    else:
        result = {"ok": False, "message": "Test inconnu."}
    journaliser(request, f"Test configuration {action or 'inconnu'} — {'ok' if result.get('ok') else 'échec'}")
    if result.get("ok"):
        messages.success(request, result["message"])
    else:
        messages.warning(request, result["message"])
    return redirect(reverse("admin_backoffice:settings") + f"#{anchors.get(action, 'top')}")


@staff_required
def maintenance_purge(request):
    """Purge des données de test d'un compte : factures, écritures, banque.

    Accessible au staff uniquement. Double confirmation : saisir l'e-mail du
    compte ET le mot « SUPPRIMER ». Supprime, pour toutes les sociétés du
    compte : factures (lignes/paiements/avoirs en cascade), écritures
    comptables (grand livre), opérations et relevés bancaires.
    Clients, produits, société et paramètres sont CONSERVÉS.
    """
    from django.db import transaction

    from accounting.models import EntryLine, JournalEntry
    from banking.models import BankStatement, BankTransaction
    from companies.models import Company
    from documents.models import Invoice

    email = (request.POST.get("email") or request.GET.get("email") or "").strip()
    stats = None
    target = None
    if email:
        target = User.objects.filter(email__iexact=email).first()
        if target is not None:
            companies = Company.objects.filter(owner=target)
            stats = {
                "companies": companies.count(),
                "invoices": Invoice.objects.filter(company__in=companies).count(),
                "entries": JournalEntry.objects.filter(company__in=companies).count(),
                "bank": BankTransaction.objects.filter(company__in=companies).count(),
                "statements": BankStatement.objects.filter(company__in=companies).count(),
            }

    if request.method == "POST" and request.POST.get("confirm") == "SUPPRIMER":
        if target is None:
            messages.error(request, f"Aucun compte pour l'e-mail « {email} ».")
        else:
            companies = Company.objects.filter(owner=target)
            counts = {
                "invoices": Invoice.objects.filter(company__in=companies).count(),
                "entries": JournalEntry.objects.filter(company__in=companies).count(),
                "bank": BankTransaction.objects.filter(company__in=companies).count(),
                "statements": BankStatement.objects.filter(company__in=companies).count(),
            }
            with transaction.atomic():
                Invoice.objects.filter(company__in=companies).delete()
                JournalEntry.objects.filter(company__in=companies).delete()
                BankTransaction.objects.filter(company__in=companies).delete()
                BankStatement.objects.filter(company__in=companies).delete()
            messages.success(
                request,
                "Purge terminée pour {email} : {i} facture(s), {e} écriture(s), "
                "{b} opération(s) bancaire(s), {s} relevé(s) supprimés.".format(
                    email=target.email,
                    i=counts["invoices"], e=counts["entries"],
                    b=counts["bank"], s=counts["statements"],
                ),
            )
            journaliser(request, f"Purge données de test — {target.email}")
            return redirect(reverse("admin_backoffice:maintenance_purge") + f"?email={target.email}")

    return render(request, "admin_backoffice/maintenance_purge.html", {
        "email": email,
        "target": target,
        "stats": stats,
        "orphan_lines": EntryLine.objects.filter(
            entry__company__owner__email__iexact=email
        ).count() if email and target else 0,
    })


@staff_required
def site_appearance(request):
    """Apparence du site public : page d'accueil, couleur d'accent, logos."""
    config, _ = SiteConfiguration.objects.get_or_create(id=1)
    if request.method == "POST":
        config.home_title = (request.POST.get("home_title") or "").strip()[:160]
        config.home_subtitle = (request.POST.get("home_subtitle") or "").strip()[:260]
        accent = (request.POST.get("site_accent") or "").strip()
        if accent and not accent.startswith("#"):
            accent = ""
        config.site_accent = accent[:7]
        fields = ["home_title", "home_subtitle", "site_accent"]

        for prefix in ("logo", "wordmark"):
            label = "Logo large" if prefix == "wordmark" else "Logo"
            for theme in ("dark", "light"):
                if request.POST.get(f"remove_{prefix}_{theme}"):
                    setattr(config, f"{prefix}_{theme}", None)
                    setattr(config, f"{prefix}_{theme}_type", "")
                    fields += [f"{prefix}_{theme}", f"{prefix}_{theme}_type"]
                upload = request.FILES.get(f"{prefix}_{theme}")
                if upload is not None:
                    if upload.size and upload.size > 2 * 1024 * 1024:
                        messages.error(request, f"{label} trop lourd : 2 Mo maximum.")
                    elif not (upload.content_type or "").startswith("image/"):
                        messages.error(request, f"{label} : image PNG/JPG/WEBP/SVG attendue.")
                    else:
                        setattr(config, f"{prefix}_{theme}", upload.read())
                        setattr(config, f"{prefix}_{theme}_type", upload.content_type or "image/png")
                        fields += [f"{prefix}_{theme}", f"{prefix}_{theme}_type"]

        config.save(update_fields=list(dict.fromkeys(fields)))
        messages.success(request, "Apparence du site enregistrée.")
        journaliser(request, "Apparence du site mise à jour")
        return redirect(reverse("admin_backoffice:site_appearance"))

    return render(request, "admin_backoffice/site_appearance.html", {
        "config": config,
    })


def public_site_logo(request, theme: str):
    """Logo public personnalisé (dark/light) — serviable sans connexion."""
    config = SiteConfiguration.objects.filter(pk=1).first()
    field = "logo_dark" if theme == "dark" else "logo_light"
    data = getattr(config, field, None) if config else None
    if not data:
        return HttpResponse(status=404)
    kind = getattr(config, f"logo_{'dark' if theme == 'dark' else 'light'}_type", "") or "image/png"
    response = HttpResponse(bytes(data), content_type=kind)
    response["Cache-Control"] = "public, max-age=3600"
    return response


def public_site_wordmark(request, theme: str):
    """Logo large (wordmark) public personnalisé — serviable sans connexion."""
    config = SiteConfiguration.objects.filter(pk=1).first()
    field = "wordmark_dark" if theme == "dark" else "wordmark_light"
    data = getattr(config, field, None) if config else None
    if not data:
        return HttpResponse(status=404)
    kind = getattr(config, f"wordmark_{'dark' if theme == 'dark' else 'light'}_type", "") or "image/png"
    response = HttpResponse(bytes(data), content_type=kind)
    response["Cache-Control"] = "public, max-age=3600"
    return response


@staff_required
def seo_console(request):
    """SEO & Google Search Console : configuration, analytics et agent IA."""
    from .seo import SeoError, ask_seo_agent, fetch_search_analytics

    config, _ = SiteConfiguration.objects.get_or_create(id=1)
    analytics: list[dict] = []
    error = ""
    advice = ""
    question = ""
    dimension = (request.POST.get("dimension") or request.GET.get("dimension") or "query").strip()
    if dimension not in ("query", "page"):
        dimension = "query"

    if request.method == "POST":
        action = request.POST.get("action") or "save"
        if action == "save":
            config.seo_gsc_site = (request.POST.get("seo_gsc_site") or "").strip()
            config.seo_service_email = (request.POST.get("seo_service_email") or "").strip()
            config.seo_private_key = (request.POST.get("seo_private_key") or "").strip()
            config.seo_title = (request.POST.get("seo_title") or "").strip()[:120]
            config.seo_description = (request.POST.get("seo_description") or "").strip()[:320]
            config.save(update_fields=[
                "seo_gsc_site", "seo_service_email", "seo_private_key",
                "seo_title", "seo_description",
            ])
            messages.success(request, "Configuration SEO enregistrée.")
            journaliser(request, "Configuration SEO mise à jour")
            return redirect(reverse("admin_backoffice:seo") + "?dimension=" + dimension)
        if action == "analyse":
            try:
                analytics = fetch_search_analytics(config, dimension=dimension)
            except SeoError as exc:
                error = str(exc)
            journaliser(request, f"Analyse Search Console ({dimension})")
        elif action == "agent":
            question = (request.POST.get("question") or "").strip() or (
                "Analyse la situation et propose un plan de boost SEO concret pour les 30 prochains jours."
            )
            try:
                analytics = fetch_search_analytics(config, dimension=dimension)
            except SeoError as exc:
                analytics = []
                error = str(exc) + " (l'agent répond sans les données)"
            try:
                advice = ask_seo_agent(question, analytics, dimension=dimension)
            except SeoError as exc:
                error = str(exc)
            journaliser(request, "Question à l'agent SEO")

    return render(request, "admin_backoffice/seo.html", {
        "config": config,
        "analytics": analytics,
        "error": error,
        "advice": advice,
        "question": question,
        "dimension": dimension,
    })


@staff_required
@require_POST
def settings_ai_models(request):
    """Liste réelle des modèles exposés par l'API choisie (sans envoyer de secret)."""
    config = SiteConfiguration.objects.filter(pk=1).first()
    chosen = (request.POST.get("provider") or (config.ai_text_provider if config else "") or "qwen").strip()
    if chosen not in ("qwen", "xai", "ollama", "aminia"):
        chosen = "qwen"
    base = (request.POST.get("base") or "").strip()
    if not base:
        if chosen == "xai":
            base = XAI_CHAT_BASE
        elif chosen == "ollama":
            base = getattr(settings, "OLLAMA_BASE_URL", "") or "http://localhost:11434/v1"
        elif chosen == "aminia":
            base = (config.aminia_base_url if config else "") or getattr(settings, "AMINIA_AI_BASE_URL", "")
        else:
            base = (config.llm_base_url if config else "") or getattr(settings, "LLM_BASE_URL", "")
    if chosen == "xai":
        key = (config.xai_api_key if config else "") or getattr(settings, "XAI_API_KEY", "")
    elif chosen == "aminia":
        key = (config.aminia_api_key if config else "") or getattr(settings, "AMINIA_AI_API_KEY", "")
    else:
        key = (config.llm_api_key if config else "") or getattr(settings, "LLM_API_KEY", "")
    try:
        result = list_ai_models(base, key)
    except ValueError as exc:
        return JsonResponse({"ok": False, "provider": chosen, "base": base, "message": str(exc)})
    except Exception as exc:  # réseau inattendu
        return JsonResponse({"ok": False, "provider": chosen, "base": base, "message": f"Erreur : {exc}"})
    payload = {"ok": True, "provider": chosen, **result}
    if request.POST.get("probe") in ("1", "true"):
        payload["tools"] = probe_models_tools(
            payload["chat_base"], key, payload["models"]
        )
        payload["tools_tested"] = len(payload["tools"])
    if request.POST.get("probe_vision") in ("1", "true"):
        payload["vision"] = probe_models_vision(
            payload["chat_base"], key, payload["models"]
        )
        payload["vision_tested"] = len(payload["vision"])
    return JsonResponse(payload)


@staff_required
@require_POST
def settings_ai_voice_sync(request):
    """Crée / met à jour l'agent ElevenLabs avec les outils RRS (client tools)."""
    config, _ = SiteConfiguration.objects.get_or_create(id=1)
    key = (config.elevenlabs_api_key or "").strip() or getattr(
        settings, "ELEVENLABS_API_KEY", ""
    )
    if not key:
        return JsonResponse({
            "ok": False,
            "message": "Enregistrez d'abord la clé API ElevenLabs, puis relancez.",
        })
    from ai.providers import elevenlabs_sync_tools
    from admin_backoffice.agent_prompts import global_prompt_text

    prompt = (
        global_prompt_text()
        + "\n\nCadre d'exécution des outils : les outils RRS sont exécutés par le client "
        "(pilotes de Road Runner Solutions) ; un appel d'outil renvoie un résultat JSON "
        "que tu annonces à voix haute avant d'attendre un oui pour valider quoi que ce soit."
    )
    try:
        result = elevenlabs_sync_tools(
            key, (config.elevenlabs_agent_id or "").strip(), "Aminia — Road Runner Solutions", prompt
        )
    except RuntimeError as exc:
        return JsonResponse({"ok": False, "message": str(exc)})
    except Exception as exc:
        return JsonResponse({"ok": False, "message": f"Erreur : {exc}"})
    created = bool(result.get("created"))
    config.elevenlabs_agent_id = result.get("agent_id") or config.elevenlabs_agent_id
    config.save(update_fields=["elevenlabs_agent_id"])
    return JsonResponse({
        "ok": True,
        "agent_id": config.elevenlabs_agent_id,
        "tools_created": len(result.get("created") or []),
        "tools_attached": result.get("attached"),
        "message": (
            "Agent ElevenLabs créé avec {} outil(s) RRS (id {})."
        ).format(len(result.get("created") or []), config.elevenlabs_agent_id),
    })


@staff_required
@require_POST
def settings_ai_connection(request):
    """Test réel du chat : vérifie la clé, l'URL et la gestion des outils."""
    config = SiteConfiguration.objects.filter(pk=1).first()
    chosen = (request.POST.get("provider") or (config.ai_text_provider if config else "") or "qwen").strip()
    if chosen not in ("qwen", "xai", "ollama", "aminia"):
        chosen = "qwen"
    base = (request.POST.get("base") or "").strip()
    model = (request.POST.get("model") or "").strip()
    if chosen == "xai":
        base = base or XAI_CHAT_BASE
        key = (config.xai_api_key if config else "") or getattr(settings, "XAI_API_KEY", "")
        model = model or ((config.xai_text_model if config else "") or getattr(settings, "XAI_TEXT_MODEL", "") or "grok-3")
    elif chosen == "aminia":
        base = base or ((config.aminia_base_url if config else "") or getattr(settings, "AMINIA_AI_BASE_URL", ""))
        key = (config.aminia_api_key if config else "") or getattr(settings, "AMINIA_AI_API_KEY", "")
        model = model or ((config.aminia_model if config else "") or getattr(settings, "AMINIA_AI_MODEL", ""))
    else:
        base = base or ((config.llm_base_url if config else "") or getattr(settings, "LLM_BASE_URL", ""))
        key = (config.llm_api_key if config else "") or getattr(settings, "LLM_API_KEY", "")
        model = model or ((config.llm_model if config else "") or getattr(settings, "LLM_MODEL", ""))
    if not base:
        return JsonResponse({"ok": False, "message": "Renseignez l'URL de base avant de tester."})
    if not model:
        return JsonResponse({"ok": False, "message": "Choisissez un modèle (Lister les modèles) avant de tester."})
    result = test_ai_connection(base, key, model)
    okay = bool(result.get("ok"))
    if okay:
        message = (
            "Connexion OK — {model} {tools}."
        ).format(
            model=model,
            tools=(
                "gère les outils de l'agent"
                if result.get("tools")
                else "ne gère PAS les outils (tool-calling absent)"
            ),
        )
        return JsonResponse({
            "ok": True,
            "tools": bool(result.get("tools")),
            "chat_base": result.get("chat_base"),
            "provider": chosen,
            "message": message,
        })
    message = f"Test échoué — {result.get('detail', 'réponse vide')}"
    return JsonResponse({
        "ok": False,
        "tools": False,
        "chat_base": result.get("chat_base"),
        "provider": chosen,
        "message": message,
    })


class CompanyListView(AdminStaffMixin, ListView):
    model = Company
    template_name = "admin_backoffice/companies_list.html"
    context_object_name = "companies"
    paginate_by = 20
    admin_section = "companies"
    crumbs_label = "Sociétés"

    def get_queryset(self):
        qs = Company.objects.select_related("owner").order_by("-created_at")
        q = (self.request.GET.get("q") or "").strip()
        if q:
            qs = qs.filter(
                Q(denomination__icontains=q)
                | Q(siren__icontains=q)
                | Q(owner__email__icontains=q)
                | Q(owner__first_name__icontains=q)
                | Q(owner__last_name__icontains=q)
            )
        self.q = q
        return qs

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["q"] = getattr(self, "q", "")
        return context


class CompanyCreateView(AdminFormMixin, CreateView):
    model = Company
    form_class = CompanyAdminForm
    template_name = "admin_backoffice/form_page.html"
    success_url = reverse_lazy("admin_backoffice:companies")
    admin_section = "companies"
    crumbs_label = "Sociétés"
    page_title = "Nouvelle société"
    page_sub = "Création manuelle, hors parcours d'inscription client."
    cancel_url_name = "admin_backoffice:companies"
    success_message = "Société créée."


class CompanyUpdateView(AdminFormMixin, UpdateView):
    model = Company
    form_class = CompanyAdminForm
    template_name = "admin_backoffice/form_page.html"
    success_url = reverse_lazy("admin_backoffice:companies")
    admin_section = "companies"
    crumbs_label = "Sociétés"
    page_title = "Modifier la société"
    page_sub = "Identité, régime et propriétaire."
    cancel_url_name = "admin_backoffice:companies"
    success_message = "Société mise à jour."


class CompanyDeleteView(AdminStaffMixin, DeleteView):
    model = Company
    template_name = "admin_backoffice/confirm_delete.html"
    success_url = reverse_lazy("admin_backoffice:companies")
    admin_section = "companies"
    crumbs_label = "Sociétés"

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["cancel_url"] = self.success_url
        return context

    def form_valid(self, form):
        from django.db.models import ProtectedError

        self.object = self.get_object()
        # Suppression dans l'ordre des protections (avoirs, écritures,
        # journaux, comptes) : évite la course de cascade → 500.
        try:
            from django.db import transaction

            from companies.views import delete_company_with_dependencies

            with transaction.atomic():
                delete_company_with_dependencies(self.object)
        except ProtectedError as exc:
            blocked = ", ".join(
                sorted({p.__class__.__name__ for p in getattr(exc, "protected_objects", [])[:6]})
            )
            messages.error(
                self.request,
                "Suppression impossible : des objets protégés subsistent"
                + (f" ({blocked})" if blocked else "")
                + ". Nettoyez-les puis relancez la suppression.",
            )
            journaliser(self.request, f"Suppression société impossible — {self.object}")
            return redirect(self.success_url)
        messages.success(self.request, "Société supprimée.")
        journaliser(self.request, f"Société supprimée — {self.object}")
        return redirect(self.success_url)


class PlanListView(AdminStaffMixin, ListView):
    model = Plan
    template_name = "admin_backoffice/plans_list.html"
    context_object_name = "plans"
    admin_section = "plans"
    crumbs_label = "Forfaits"

    def get_queryset(self):
        return Plan.objects.annotate(abonnes=Count("subscription")).order_by("price_eur", "name")


class PlanCreateView(AdminFormMixin, CreateView):
    model = Plan
    form_class = PlanAdminForm
    template_name = "admin_backoffice/form_page.html"
    success_url = reverse_lazy("admin_backoffice:plans")
    admin_section = "plans"
    crumbs_label = "Forfaits"
    page_title = "Nouveau forfait"
    page_sub = "Prix, limites, fonctions et consigne de l'agent."
    cancel_url_name = "admin_backoffice:plans"
    success_message = "Forfait créé."


class PlanUpdateView(AdminFormMixin, UpdateView):
    model = Plan
    form_class = PlanAdminForm
    template_name = "admin_backoffice/form_page.html"
    success_url = reverse_lazy("admin_backoffice:plans")
    admin_section = "plans"
    crumbs_label = "Forfaits"
    page_title = "Modifier le forfait"
    page_sub = "Prix, limites, fonctions et consigne de l'agent."
    cancel_url_name = "admin_backoffice:plans"
    success_message = "Forfait mis à jour."


class PlanDeleteView(AdminStaffMixin, DeleteView):
    model = Plan
    template_name = "admin_backoffice/confirm_delete.html"
    success_url = reverse_lazy("admin_backoffice:plans")
    admin_section = "plans"
    crumbs_label = "Forfaits"

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["cancel_url"] = self.success_url
        return context

    def form_valid(self, form):
        try:
            response = super().form_valid(form)
        except ProtectedError:
            messages.error(self.request, "Ce forfait est encore utilisé par des abonnements.")
            return redirect("admin_backoffice:plans")
        messages.success(self.request, "Forfait supprimé.")
        journaliser(self.request, "Forfait supprimé.")
        return response


class SubscriptionListView(AdminStaffMixin, ListView):
    model = Subscription
    template_name = "admin_backoffice/subscriptions_list.html"
    context_object_name = "subscriptions"
    paginate_by = 20
    admin_section = "subscriptions"
    crumbs_label = "Abonnements"

    def get_queryset(self):
        qs = Subscription.objects.select_related("user", "plan").order_by("-created_at")
        self.q = (self.request.GET.get("q") or "").strip()
        self.status = (self.request.GET.get("status") or "").strip()
        if self.q:
            qs = qs.filter(
                Q(user__email__icontains=self.q)
                | Q(user__first_name__icontains=self.q)
                | Q(user__last_name__icontains=self.q)
                | Q(plan__name__icontains=self.q)
            )
        if self.status:
            qs = qs.filter(status=self.status)
        return qs

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["q"] = self.q
        context["status"] = self.status
        context["statuses"] = Subscription.STATUSES
        return context


class SubscriptionCreateView(AdminFormMixin, CreateView):
    model = Subscription
    form_class = SubscriptionAdminForm
    template_name = "admin_backoffice/form_page.html"
    success_url = reverse_lazy("admin_backoffice:subscriptions")
    admin_section = "subscriptions"
    crumbs_label = "Abonnements"
    page_title = "Nouvel abonnement"
    page_sub = "Rattache un utilisateur à un forfait."
    cancel_url_name = "admin_backoffice:subscriptions"
    success_message = "Abonnement créé."


class SubscriptionUpdateView(AdminFormMixin, UpdateView):
    model = Subscription
    form_class = SubscriptionAdminForm
    template_name = "admin_backoffice/form_page.html"
    success_url = reverse_lazy("admin_backoffice:subscriptions")
    admin_section = "subscriptions"
    crumbs_label = "Abonnements"
    page_title = "Modifier l'abonnement"
    page_sub = "Statut, forfait et fin de période."
    cancel_url_name = "admin_backoffice:subscriptions"
    success_message = "Abonnement mis à jour."


class SubscriptionDeleteView(AdminStaffMixin, DeleteView):
    model = Subscription
    template_name = "admin_backoffice/confirm_delete.html"
    success_url = reverse_lazy("admin_backoffice:subscriptions")
    admin_section = "subscriptions"
    crumbs_label = "Abonnements"

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["cancel_url"] = self.success_url
        return context

    def form_valid(self, form):
        messages.success(self.request, "Abonnement supprimé.")
        journaliser(self.request, f"Abonnement supprimé — {self.object}")
        return super().form_valid(form)


class UserListView(AdminStaffMixin, ListView):
    model = User
    template_name = "admin_backoffice/users_list.html"
    context_object_name = "users"
    paginate_by = 20
    admin_section = "users"
    crumbs_label = "Utilisateurs"

    def get_queryset(self):
        from core.demo import exclude_demo_users

        qs = (
            exclude_demo_users(User.objects.all())
            .prefetch_related("companies")
            .order_by("-created_at")
        )
        self.q = (self.request.GET.get("q") or "").strip()
        self.role = (self.request.GET.get("role") or "").strip()
        self.active = (self.request.GET.get("active") or "").strip()
        self.phone = (self.request.GET.get("phone") or "").strip()
        if self.q:
            qs = qs.filter(
                Q(email__icontains=self.q)
                | Q(phone__icontains=self.q)
                | Q(first_name__icontains=self.q)
                | Q(last_name__icontains=self.q)
            )
        if self.role == "superuser":
            qs = qs.filter(is_superuser=True)
        elif self.role == "staff":
            qs = qs.filter(is_staff=True, is_superuser=False)
        elif self.role == "client":
            qs = qs.filter(is_staff=False, is_superuser=False)
        if self.active in ("0", "1"):
            qs = qs.filter(is_active=self.active == "1")
        if self.phone in ("0", "1"):
            qs = qs.filter(phone_verified=self.phone == "1")
        return qs

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context.update({
            "q": self.q,
            "role": self.role,
            "active": self.active,
            "phone": self.phone,
        })
        return context


class UserCreateView(AdminFormMixin, CreateView):
    model = User
    form_class = UserAdminForm
    template_name = "admin_backoffice/form_page.html"
    success_url = reverse_lazy("admin_backoffice:users")
    admin_section = "users"
    crumbs_label = "Utilisateurs"
    page_title = "Nouvel utilisateur"
    page_sub = "Le mot de passe est facultatif. Sinon, la personne le définit via « mot de passe oublié »."
    cancel_url_name = "admin_backoffice:users"
    success_message = "Utilisateur créé."

    def get_form_kwargs(self):
        kwargs = super().get_form_kwargs()
        kwargs["actor"] = self.request.user
        return kwargs


class UserUpdateView(AdminFormMixin, UpdateView):
    model = User
    form_class = UserAdminForm
    template_name = "admin_backoffice/user_form.html"
    success_url = reverse_lazy("admin_backoffice:users")
    admin_section = "users"
    crumbs_label = "Utilisateurs"
    page_title = "Modifier l'utilisateur"
    page_sub = "Rôle, activation, téléphone et mot de passe. L'actuel n'est jamais affiché."
    cancel_url_name = "admin_backoffice:users"
    success_message = "Utilisateur mis à jour."

    def get_object(self, queryset=None):
        obj = super().get_object(queryset)
        if obj.is_superuser and not self.request.user.is_superuser:
            raise PermissionDenied("Seul un super-administrateur peut modifier ce compte.")
        return obj

    def get_form_kwargs(self):
        kwargs = super().get_form_kwargs()
        kwargs["actor"] = self.request.user
        return kwargs

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["has_password"] = self.object.has_usable_password()
        return context

    def form_valid(self, form):
        changed_password = bool((form.cleaned_data.get("password1") or "").strip())
        response = super().form_valid(form)
        if changed_password:
            journaliser(self.request, f"Mot de passe défini — {self.object.email}")
        return response


class UserDeleteView(AdminStaffMixin, DeleteView):
    model = User
    template_name = "admin_backoffice/confirm_delete.html"
    success_url = reverse_lazy("admin_backoffice:users")
    admin_section = "users"
    crumbs_label = "Utilisateurs"

    def get_object(self, queryset=None):
        obj = super().get_object(queryset)
        if obj.is_superuser and not self.request.user.is_superuser:
            raise PermissionDenied("Seul un super-administrateur peut supprimer ce compte.")
        return obj

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["cancel_url"] = self.success_url
        return context

    def form_valid(self, form):
        if self.object.pk == self.request.user.pk:
            messages.error(self.request, "Vous ne pouvez pas supprimer votre propre compte.")
            return redirect("admin_backoffice:users")
        journaliser(self.request, f"Utilisateur supprimé — {self.object.email}")
        messages.success(self.request, "Utilisateur supprimé.")
        return super().form_valid(form)


@staff_required
@require_POST
def user_toggle(request, pk):
    user = get_object_or_404(User, pk=pk)
    if user.pk == request.user.pk:
        messages.error(request, "Vous ne pouvez pas désactiver votre propre compte.")
        return redirect("admin_backoffice:users")
    if user.is_superuser and not request.user.is_superuser:
        raise PermissionDenied("Seul un super-administrateur peut modifier ce compte.")
    user.is_active = not user.is_active
    user.save(update_fields=["is_active"])
    etat = "activé" if user.is_active else "désactivé"
    messages.success(request, f"Compte {etat}.")
    journaliser(request, f"Compte {etat} — {user.email}")
    return redirect("admin_backoffice:users")


@staff_required
@require_POST
def user_send_reset(request, pk):
    """Envoie le lien de définition de mot de passe. N'affiche jamais un secret."""
    user = get_object_or_404(User, pk=pk)
    if user.is_superuser and not request.user.is_superuser:
        raise PermissionDenied("Seul un super-administrateur peut modifier ce compte.")
    if request.POST.get("confirm") != "on":
        messages.error(request, "Cochez la confirmation pour envoyer l'email de mot de passe.")
        return redirect("admin_backoffice:user_edit", pk=user.pk)
    if not user.is_active:
        messages.error(request, "Ce compte est inactif : aucun email n'a été envoyé.")
        return redirect("admin_backoffice:user_edit", pk=user.pk)
    form = FrenchPasswordResetForm({"email": user.email})
    if not form.is_valid() or not list(form.get_users(user.email)):
        messages.error(request, "Aucun email n'a été envoyé pour ce compte.")
        return redirect("admin_backoffice:user_edit", pk=user.pk)
    try:
        form.save(
            request=request,
            use_https=request.is_secure(),
            email_template_name="accounts/password_reset_email.txt",
            subject_template_name="accounts/password_reset_subject.txt",
        )
    except Exception:
        logger.exception("Email de mot de passe non envoyé")
        messages.error(request, "L'email n'a pas pu être envoyé. Réessayez dans un instant.")
        return redirect("admin_backoffice:user_edit", pk=user.pk)
    messages.success(request, f"Email de réinitialisation envoyé à {user.email}.")
    journaliser(request, f"Email de réinitialisation envoyé — {user.email}")
    return redirect("admin_backoffice:user_edit", pk=user.pk)


@staff_required
@require_POST
def impersonate_start(request, pk):
    """Ouvre le cockpit d'un client. Jamais un compte staff ou inactif."""
    target = get_object_or_404(User, pk=pk)
    if target.pk == request.user.pk or target.is_staff or target.is_superuser or not target.is_active:
        raise PermissionDenied("Ce compte ne peut pas être consulté ainsi.")
    if request.session.get("admin_impersonator_id"):
        raise PermissionDenied("Une consultation est déjà en cours.")
    admin_id = str(request.user.pk)
    admin_email = request.user.email
    journaliser(request, f"Consultation du cockpit de {target.email}")
    auth_login(request, target, backend="django.contrib.auth.backends.ModelBackend")
    request.session["admin_impersonator_id"] = admin_id
    request.session["admin_impersonator_email"] = admin_email
    return redirect("cockpit")


@require_POST
def impersonate_stop(request):
    admin_id = request.session.get("admin_impersonator_id")
    if not admin_id:
        raise PermissionDenied("Aucune consultation en cours.")
    admin = User.objects.filter(pk=admin_id, is_active=True, is_staff=True).first()
    if admin is None:
        request.session.pop("admin_impersonator_id", None)
        raise PermissionDenied("Le compte administrateur d'origine n'est plus valide.")
    consulted = request.user.email if request.user.is_authenticated else ""
    auth_login(request, admin, backend="django.contrib.auth.backends.ModelBackend")
    journaliser(request, f"Fin de consultation du cockpit de {consulted}", user=admin)
    messages.success(request, "Vous êtes de retour dans l'administration.")
    return redirect("admin_backoffice:users")


class SystemLogsView(AdminStaffMixin, ListView):
    model = SystemLog
    template_name = "admin_backoffice/logs.html"
    context_object_name = "logs"
    paginate_by = 50
    admin_section = "logs"
    crumbs_label = "Journal"

    def get_queryset(self):
        qs = SystemLog.objects.select_related("user").order_by("-timestamp")
        self.q = (self.request.GET.get("q") or "").strip()
        self.level = (self.request.GET.get("level") or "").strip()
        self.source = (self.request.GET.get("source") or "").strip()
        if self.q:
            qs = qs.filter(message__icontains=self.q)
        if self.level:
            qs = qs.filter(level=self.level)
        if self.source:
            qs = qs.filter(source=self.source)
        return qs

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["q"] = self.q
        context["level"] = self.level
        context["source"] = self.source
        context["levels"] = SystemLog.LEVELS
        context["sources"] = SystemLog.SOURCES
        return context


class AnalyticsView(AdminStaffMixin, TemplateView):
    """Monitoring système : trafic, villes, erreurs et bannissement d'IP."""

    template_name = "admin_backoffice/analytics.html"
    admin_section = "analytics"
    crumbs_label = "Analytique"

    def get_context_data(self, **kwargs):
        from datetime import timedelta

        context = super().get_context_data(**kwargs)
        day_ago = timezone.now() - timedelta(hours=24)
        hits = VisitorHit.objects.all()
        context["hits_total"] = hits.count()
        context["hits_24h"] = hits.filter(created_at__gte=day_ago).count()
        context["unique_ips"] = hits.exclude(ip="").values("ip").distinct().count()
        context["errors_24h"] = hits.filter(
            created_at__gte=day_ago, status__gte=500
        ).count()
        context["top_paths"] = list(
            hits.filter(created_at__gte=day_ago)
            .values("path")
            .annotate(total=Count("id"))
            .order_by("-total")[:8]
        )
        context["top_cities"] = list(
            hits.filter(created_at__gte=day_ago)
            .exclude(city="")
            .values("city", "country")
            .annotate(total=Count("id"))
            .order_by("-total")[:8]
        )
        context["recent_hits"] = hits.order_by("-created_at")[:40]
        context["banned"] = BannedIP.objects.order_by("-created_at")
        context["banned_count"] = BannedIP.objects.filter(active=True).count()
        context["server_logs"] = (
            SystemLog.objects.filter(source="server").order_by("-timestamp")[:12]
        )
        context["agent_logs"] = (
            SystemLog.objects.filter(source="agent").order_by("-timestamp")[:12]
        )
        return context


@staff_required
@require_POST
def ban_ip(request):
    ip = (request.POST.get("ip") or "").strip()[:45]
    reason = (request.POST.get("reason") or "").strip()[:200]
    if ip:
        BannedIP.objects.update_or_create(
            ip=ip, defaults={"reason": reason, "active": True}
        )
        try:
            from .middleware import _banned_cache

            _banned_cache["at"] = 0.0
        except Exception:
            pass
        journaliser(request, f"IP bannie — {ip} {reason}".strip(), source="server")
        messages.success(request, f"Adresse IP {ip} bannie.")
    else:
        messages.warning(request, "Indiquez une adresse IP.")
    return redirect("admin_backoffice:analytics")


@staff_required
@require_POST
def unban_ip(request, pk):
    entry = get_object_or_404(BannedIP, pk=pk)
    entry.active = False
    entry.save(update_fields=["active"])
    try:
        from .middleware import _banned_cache

        _banned_cache["at"] = 0.0
    except Exception:
        pass
    journaliser(request, f"IP débannie — {entry.ip}", source="server")
    messages.success(request, f"Adresse IP {entry.ip} débannie.")
    return redirect("admin_backoffice:analytics")


class AiMonitoringView(AdminStaffMixin, TemplateView):
    template_name = "admin_backoffice/ai_monitoring.html"
    admin_section = "ai"
    crumbs_label = "Suivi IA"

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        drafts = AiDraftEntry.objects.select_related("company")
        context["total_drafts"] = drafts.count()
        context["validated_count"] = drafts.filter(status="validated").count()
        context["rejected_count"] = drafts.filter(status="rejected").count()
        context["pending_count"] = drafts.filter(status="pending").count()
        context["recent_drafts"] = drafts.order_by("-created_at")[:12]
        context["conversations"] = Conversation.objects.count()
        context["messages_count"] = Message.objects.count()
        context["by_model"] = list(
            drafts.values("model_name").annotate(total=Count("id")).order_by("-total")[:6]
        )
        return context


class AiPromptView(AdminStaffMixin, TemplateView):
    template_name = "admin_backoffice/ai_prompt.html"
    admin_section = "prompts"
    crumbs_label = "Consignes de l'agent"

    def _plans(self):
        peers = list(Plan.objects.order_by("price_eur", "name"))
        rows = []
        for plan in peers:
            rows.append({
                "plan": plan,
                "prompt": effective_plan_prompt(plan),
                "tier_label": TIER_LABELS.get(tier_for_plan(plan, peers), ""),
                "field": f"plan_prompt_{plan.pk}",
                "custom": bool((plan.ai_prompt or "").strip()),
            })
        return rows

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["current_prompt"] = global_prompt_text()
        context["admin_prompt"] = admin_prompt_text()
        context["plans"] = self._plans()
        return context

    def post(self, request, *args, **kwargs):
        from django.conf import settings

        config = None
        new_prompt = request.POST.get("prompt")
        if new_prompt is not None:
            config, _ = SiteConfiguration.objects.get_or_create(id=1)
            text = new_prompt.strip()
            config.ai_system_prompt = "" if text == DEFAULT_GLOBAL_PROMPT.strip() else text
            config.save(update_fields=["ai_system_prompt"])
            settings.AI_SYSTEM_PROMPT = text or DEFAULT_GLOBAL_PROMPT

        new_admin_prompt = request.POST.get("admin_prompt")
        if new_admin_prompt is not None:
            if config is None:
                config, _ = SiteConfiguration.objects.get_or_create(id=1)
            admin_text = new_admin_prompt.strip()
            config.admin_ai_prompt = "" if admin_text == DEFAULT_ADMIN_PROMPT.strip() else admin_text
            config.save(update_fields=["admin_ai_prompt"])
        peers = list(Plan.objects.all())
        for plan in peers:
            key = f"plan_prompt_{plan.pk}"
            if key not in request.POST:
                continue
            submitted = request.POST.get(key, "").strip()
            default = default_prompt_for_plan(plan).strip()
            plan.ai_prompt = "" if submitted == default else submitted
            plan.save(update_fields=["ai_prompt"])
        messages.success(request, "Consignes de l'agent enregistrées.")
        journaliser(request, "Consignes de l'agent IA mises à jour.")
        return redirect("admin_backoffice:ai_prompt")


class IntegrationsView(AdminStaffMixin, TemplateView):
    template_name = "admin_backoffice/integrations.html"
    admin_section = "integrations"
    crumbs_label = "Intégrations"

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["cards"] = integration_cards()
        return context


@staff_required
@require_POST
def integrations_test(request, code):
    result = probe(code)
    journaliser(request, f"Test d'intégration {code} — {'ok' if result.get('ok') else 'échec'}")
    if result.get("ok"):
        messages.success(request, result["message"])
    else:
        messages.warning(request, result["message"])
    return redirect("admin_backoffice:integrations")


class SmsView(AdminStaffMixin, TemplateView):
    template_name = "admin_backoffice/sms.html"
    admin_section = "sms"
    crumbs_label = "SMS"

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        settings_row = get_settings()
        context["active_provider"] = settings_row.active_provider
        context["providers"] = [provider_card(row) for row in ensure_providers()]
        context["templates"] = SmsTemplate.objects.all()
        context["messages_log"] = SmsMessage.objects.select_related("template", "created_by")[:40]
        context["send_form"] = kwargs.get("send_form") or SmsSendForm()
        context["template_form"] = kwargs.get("template_form") or SmsTemplateForm()
        return context

    def post(self, request, *args, **kwargs):
        action = request.POST.get("action") or "config"
        if action == "template":
            form = SmsTemplateForm(request.POST)
            if form.is_valid():
                form.save()
                messages.success(request, "Modèle SMS enregistré.")
                journaliser(request, f"Modèle SMS créé — {form.instance.code}")
                return redirect("admin_backoffice:sms")
            messages.error(request, "Le modèle SMS n'a pas pu être enregistré.")
            return self.render_to_response(self.get_context_data(template_form=form))
        if action == "send":
            form = SmsSendForm(request.POST)
            if form.is_valid():
                entry = dispatch_sms(
                    recipient=form.cleaned_data["recipient"],
                    body=form.cleaned_data["body"],
                    template=form.cleaned_data.get("template"),
                    actor=request.user,
                )
                messages.info(request, f"Journal SMS : {entry.get_status_display()}. {entry.detail}")
                journaliser(request, f"Tentative SMS vers {entry.recipient} — {entry.status}")
                return redirect("admin_backoffice:sms")
            messages.error(request, "L'envoi n'a pas pu être journalisé.")
            return self.render_to_response(self.get_context_data(send_form=form))
        notice = save_provider_post(request)
        messages.success(request, notice)
        journaliser(request, "Configuration SMS mise à jour.")
        return redirect("admin_backoffice:sms")


@staff_required
@require_POST
def sms_test(request, code):
    result = test_provider(
        code,
        recipient=(request.POST.get("recipient") or "").strip(),
        actor=request.user,
    )
    journaliser(request, f"Test SMS {code} — {'ok' if result.get('ok') else 'incomplet'}")
    if result.get("ok"):
        messages.success(request, result["message"])
    else:
        messages.warning(request, result["message"])
    return redirect("admin_backoffice:sms")


class SmsTemplateUpdateView(AdminFormMixin, UpdateView):
    model = SmsTemplate
    form_class = SmsTemplateForm
    template_name = "admin_backoffice/form_page.html"
    success_url = reverse_lazy("admin_backoffice:sms")
    admin_section = "sms"
    crumbs_label = "SMS"
    page_title = "Modifier le modèle SMS"
    page_sub = "Le texte est journalisé tel quel tant qu'aucun fournisseur n'envoie réellement."
    cancel_url_name = "admin_backoffice:sms"
    success_message = "Modèle SMS mis à jour."


class SmsTemplateDeleteView(AdminStaffMixin, DeleteView):
    model = SmsTemplate
    template_name = "admin_backoffice/confirm_delete.html"
    success_url = reverse_lazy("admin_backoffice:sms")
    admin_section = "sms"
    crumbs_label = "SMS"

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["cancel_url"] = self.success_url
        return context

    def form_valid(self, form):
        messages.success(self.request, "Modèle SMS supprimé.")
        journaliser(self.request, f"Modèle SMS supprimé — {self.object}")
        return super().form_valid(form)


class EmailTemplateListView(AdminStaffMixin, TemplateView):
    template_name = "admin_backoffice/email_templates.html"
    admin_section = "emails"
    crumbs_label = "Emails automatiques"

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        rows = {row.code: row for row in EmailTemplate.objects.all()}
        context["templates"] = [
            {
                "definition": definition,
                "row": rows.get(definition.code),
                "custom": definition.code in rows,
            }
            for definition in EMAIL_DEFINITIONS
        ]
        return context


class EmailTemplateUpdateView(AdminFormMixin, UpdateView):
    model = EmailTemplate
    form_class = EmailTemplateForm
    template_name = "admin_backoffice/email_template_form.html"
    success_url = reverse_lazy("admin_backoffice:email_templates")
    admin_section = "emails"
    crumbs_label = "Emails automatiques"
    page_title = "Modifier un email automatique"
    page_sub = "Objet et corps réellement utilisés à l'envoi. Les placeholders sont documentés ci-dessous."
    cancel_url_name = "admin_backoffice:email_templates"
    success_message = "Modèle d'email enregistré."

    def get_definition(self):
        definition = get_definition(self.kwargs.get("code") or "")
        if definition is None:
            raise Http404("Modèle d'email inconnu.")
        return definition

    def get_object(self, queryset=None):
        definition = self.get_definition()
        return EmailTemplate.objects.filter(code=definition.code).first() or EmailTemplate(
            code=definition.code,
            subject=definition.subject,
            body=definition.body,
        )

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        definition = self.get_definition()
        sample = {
            "name": "Camille",
            "email": "camille@example.fr",
            "company_name": "Atelier Camille",
            "login_url": "https://exemple.fr/connexion/",
            "signup_url": "https://exemple.fr/inscription/verifier/…",
            "magic_url": "https://exemple.fr/connexion/lien/…",
            "reset_url": "https://exemple.fr/compte/mot-de-passe/…",
            "document_label": "facture",
            "document_number": "FAC-2026-00042",
            "document_amount": "2 880,00 €",
            "document_note": "Le règlement est attendu selon les conditions convenues.",
            "signature": "Camille Martin\nDirigeante\nAtelier Camille\ncamille@example.fr · 01 23 45 67 89",
        }
        preview_subject, preview_body = render_email(definition.code, context=sample)
        context.update({
            "definition": definition,
            "placeholders": definition.all_placeholders,
            "default_subject": definition.subject,
            "default_body": definition.body,
            "customized": template_values(definition.code)[2],
            "preview_subject": preview_subject,
            "preview_body": preview_body,
        })
        return context

    def form_valid(self, form):
        form.instance.code = self.get_definition().code
        form.instance.updated_by = self.request.user
        return super().form_valid(form)

    def post(self, request, *args, **kwargs):
        if request.POST.get("action") == "reset":
            definition = self.get_definition()
            EmailTemplate.objects.filter(code=definition.code).delete()
            messages.success(request, f"« {definition.name} » utilise de nouveau le texte par défaut.")
            journaliser(request, f"Modèle d'email réinitialisé — {definition.code}")
            return redirect("admin_backoffice:email_template_edit", code=definition.code)
        return super().post(request, *args, **kwargs)


@staff_required
def health_check(request):
    return HttpResponse("Admin Backoffice is ALIVE")
