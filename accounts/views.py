import logging
from urllib.parse import quote

from django.conf import settings
from django.contrib import messages
from django.contrib.auth import login, logout, update_session_auth_hash
from django.contrib.auth.decorators import login_required
from django.contrib.auth.views import PasswordResetConfirmView, PasswordResetView
from django.core import signing
from django.core.mail import send_mail
from django.shortcuts import redirect, render
from django.urls import reverse_lazy
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.http import require_http_methods, require_POST
from django.views.generic import TemplateView

from admin_backoffice.email_templates import display_name, send_template_email
from core.demo import ADMIN_EMAIL, DEMO_EMAIL, seed_admin, seed_demo

from core.context import resolve_company
from core.public_theme import is_dark, themed_redirect, themed_reverse, themed_template

from .forms import (
    EmailOnlyForm,
    FrenchPasswordResetForm,
    FrenchSetPasswordForm,
    LoginForm,
    OwnPasswordForm,
    ProfileForm,
)
from .models import MagicLink, User

logger = logging.getLogger(__name__)

EMAIL_VERIFY_SALT = "rrs-email-verification"
EMAIL_VERIFY_MAX_AGE = 7 * 24 * 3600


def open_account(email):
    """Ouvre le cockpit de démonstration. Les autres adresses ne sont pas créées ici."""
    email = (email or "").lower().strip()
    if email == DEMO_EMAIL:
        user, _company = seed_demo()
        return user
    return User.objects.filter(email__iexact=email).first()


def _safe_next(request, candidate: str) -> str:
    if candidate and url_has_allowed_host_and_scheme(
        candidate,
        allowed_hosts={request.get_host()},
        require_https=request.is_secure(),
    ):
        return candidate
    return ""


def _client_ip(request):
    ip = (request.META.get("REMOTE_ADDR") or "").strip()
    if ip and len(ip) <= 45:
        return ip
    return None


def login_view(request):
    """Connexion email + mot de passe. La démo publique reste ouverte sans mot de passe."""
    def _target():
        if request.POST.get("dev_pro"):
            return "/dev/"
        return _safe_next(request, request.POST.get("next") or "") or "cockpit"

    form = LoginForm(request.POST or None, initial={"email": (request.GET.get("email") or "").strip()})
    if request.method == "POST" and form.is_valid():
        email = form.cleaned_data["email"]
        password = form.cleaned_data.get("password") or ""
        if email == DEMO_EMAIL:
            user = open_account(email)
            login(request, user, backend="django.contrib.auth.backends.ModelBackend")
            request.session["demo_mode"] = True
            return redirect(_target())
        if email == (ADMIN_EMAIL or "").strip().lower():
            # Un ADMIN_PASSWORD d'environnement pose le premier mot de passe staff,
            # sans jamais remplacer un mot de passe déjà choisi.
            seed_admin()
        user = User.objects.filter(email__iexact=email, is_active=True).first()
        if user is None:
            User().set_password(password)
            ok = False
        else:
            ok = user.check_password(password)
        if not ok:
            form.add_error(None, "Email ou mot de passe incorrect.")
        else:
            login(request, user, backend="django.contrib.auth.backends.ModelBackend")
            request.session.pop("demo_mode", None)
            return redirect(_target())
    return render(request, themed_template(request, "accounts/magic_link_form.html"), {
        "form": form,
        "next": request.GET.get("next") or "",
    })


@login_required
@require_POST
def email_verify_send(request):
    """Envoie un lien signé pour valider l'adresse email du compte connecté."""
    user = request.user
    if user.email_verified:
        messages.info(request, "Votre adresse email est déjà validée.")
        return redirect("cockpit")
    token = signing.dumps({"uid": str(user.pk)}, salt=EMAIL_VERIFY_SALT, compress=True)
    link = request.build_absolute_uri(
        themed_reverse(request, "email_verify_confirm", token=token)
    )
    subject = "Validez votre adresse email — Road Runner Solutions"
    body = (
        f"Bonjour {display_name(user)},\n\n"
        "Pour valider votre adresse email et activer toutes les fonctions de votre cockpit, "
        "ouvrez ce lien :\n\n"
        f"{link}\n\n"
        "Ce lien est valable 7 jours. Si vous n'êtes pas à l'origine de cette demande, "
        "ignorez simplement cet email.\n\n"
        "Road Runner Solutions"
    )
    try:
        send_mail(
            subject,
            body,
            settings.DEFAULT_FROM_EMAIL,
            [user.email],
            fail_silently=False,
        )
        messages.success(request, f"Lien de validation envoyé à {user.email}.")
    except Exception:
        logger.exception("Envoi du lien de validation email impossible")
        messages.error(
            request,
            "L'email de validation n'a pas pu être envoyé. Vérifiez la configuration SMTP.",
        )
    return redirect("cockpit")


@require_http_methods(["GET"])
def email_verify_confirm(request, token):
    """Valide l'adresse email depuis le lien signé."""
    user = None
    try:
        payload = signing.loads(token, salt=EMAIL_VERIFY_SALT, max_age=EMAIL_VERIFY_MAX_AGE)
        user = User.objects.filter(pk=payload.get("uid")).first()
    except (signing.BadSignature, signing.SignatureExpired):
        user = None
    if user is None:
        messages.error(request, "Ce lien de validation est invalide ou a expiré.")
        return redirect("magic_link_request")
    if not user.email_verified:
        user.email_verified = True
        user.save(update_fields=["email_verified"])
        messages.success(request, "Votre adresse email est validée.")
    if request.user.is_authenticated and request.user.pk == user.pk:
        return redirect("cockpit")
    return redirect(
        themed_reverse(request, "magic_link_request")
        + "?email=" + quote(user.email) + "&verified=1"
    )


def magic_link_email(request):
    """Lien de secours par email. La réponse ne dit pas si l'adresse existe."""
    form = EmailOnlyForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        email = form.cleaned_data["email"]
        user = User.objects.filter(email__iexact=email, is_active=True).first()
        if user is not None:
            try:
                raw, _link = MagicLink.issue(user, minutes=30, ip=_client_ip(request))
                url = request.build_absolute_uri(themed_reverse(request, "magic_link_verify", token=raw))
                send_template_email(
                    "magic_link",
                    user.email,
                    {
                        "name": display_name(user),
                        "email": user.email,
                        "magic_url": url,
                    },
                    request=request,
                )
            except Exception:
                logger.exception("Lien de connexion non envoyé")
        return themed_redirect(request, "magic_link_email_done")
    return render(request, themed_template(request, "accounts/magic_link_email.html"), {"form": form})


def magic_link_email_done(request):
    return render(request, themed_template(request, "accounts/magic_link_email_done.html"))


def magic_link_verify(request, token):
    user = MagicLink.verify(token)
    if user is None or not user.is_active:
        return render(request, themed_template(request, "accounts/magic_link_invalid.html"), status=410)
    login(request, user, backend="django.contrib.auth.backends.ModelBackend")
    if not user.has_usable_password():
        messages.info(
            request,
            "Définissez un mot de passe pour vos prochaines connexions. Vous pouvez aussi le faire plus tard.",
        )
        return redirect("profile")
    return redirect("cockpit")


@require_http_methods(["GET", "POST"])
def logout_view(request):
    logout(request)
    return redirect("/compte/")


@require_POST
def toggle_app_theme(request):
    """Bascule clair / sombre de l'application, mémorisée par cookie."""
    current = "light" if request.COOKIES.get("rrs_app_theme") == "light" else "dark"
    new = "dark" if current == "light" else "light"
    next_url = (request.POST.get("next") or "").strip()
    if not next_url.startswith("/") or next_url.startswith("//"):
        next_url = "/cockpit/"
    if new == "light" and next_url.startswith("/dark/"):
        next_url = next_url[5:] or "/"
    response = redirect(next_url)
    response.set_cookie("rrs_app_theme", new, max_age=31536000, samesite="Lax")
    return response


@login_required
@require_http_methods(["GET", "POST"])
def profile(request):
    action = (request.POST.get("action") or "password").strip()
    password_form = OwnPasswordForm(request.user)
    profile_form = ProfileForm(instance=request.user)
    if request.method == "POST":
        if action == "profile":
            profile_form = ProfileForm(request.POST, instance=request.user)
            if profile_form.is_valid():
                profile_form.save()
                messages.success(request, "Profil et signature mis à jour.")
                return redirect("profile")
        else:
            password_form = OwnPasswordForm(request.user, request.POST)
            if password_form.is_valid():
                request.user.set_password(password_form.cleaned_data["new_password1"])
                request.user.save(update_fields=["password"])
                update_session_auth_hash(request, request.user)
                messages.success(request, "Mot de passe mis à jour.")
                return redirect("profile")
    company = resolve_company(request)
    return render(request, "accounts/profile.html", {
        "user": request.user,
        "profile_form": profile_form,
        "password_form": password_form,
        "has_password": request.user.has_usable_password(),
        "company": company,
        "signature_preview": request.user.signature_text(company),
    })


class _DarkPublicTemplates:
    """Même vue, gabarit /dark quand l'URL est dans l'espace dark."""

    def get_template_names(self):
        return [themed_template(self.request, name) for name in super().get_template_names()]


class FrenchPasswordResetView(_DarkPublicTemplates, PasswordResetView):
    form_class = FrenchPasswordResetForm
    template_name = "accounts/password_reset_form.html"
    email_template_name = "accounts/password_reset_email.txt"
    subject_template_name = "accounts/password_reset_subject.txt"
    success_url = reverse_lazy("password_reset_done")

    def get_success_url(self):
        return themed_reverse(self.request, "password_reset_done")

    def form_valid(self, form):
        email_template = self.email_template_name
        if is_dark(self.request):
            email_template = "accounts/password_reset_email_dark.txt"
        try:
            form.save(
                use_https=self.request.is_secure(),
                token_generator=self.token_generator,
                from_email=self.from_email,
                email_template_name=email_template,
                subject_template_name=self.subject_template_name,
                request=self.request,
                html_email_template_name=self.html_email_template_name,
                extra_email_context=self.extra_email_context,
            )
        except Exception:
            logger.exception("Email de mot de passe non envoyé")
        return redirect(self.get_success_url())


class FrenchPasswordResetDoneView(_DarkPublicTemplates, TemplateView):
    template_name = "accounts/password_reset_done.html"


class FrenchPasswordResetConfirmView(_DarkPublicTemplates, PasswordResetConfirmView):
    form_class = FrenchSetPasswordForm
    template_name = "accounts/password_reset_confirm.html"
    success_url = reverse_lazy("password_reset_complete")

    def get_success_url(self):
        return themed_reverse(self.request, "password_reset_complete")


class FrenchPasswordResetCompleteView(_DarkPublicTemplates, TemplateView):
    template_name = "accounts/password_reset_complete.html"
