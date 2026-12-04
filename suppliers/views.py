from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db.models import Prefetch
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views.decorators.http import require_POST

from core.context import resolve_company
from documents.vat import french_vat_from_siren
from integrations.insee import search_entreprises

from .forms import SupplierForm
from .models import Supplier

SUPPLIER_SEARCH_ERRORS = {
    "invalid": "Saisissez un nom de société, un SIREN ou un SIRET.",
    "rate_limit": "L'annuaire des entreprises est momentanément saturé. Réessayez dans quelques instants.",
    "error": "Recherche indisponible pour le moment. Vous pouvez saisir le fournisseur manuellement.",
    "empty": "Aucune société trouvée pour cette recherche.",
}


def _company_or_redirect(request):
    company = resolve_company(request)
    if company is None:
        return None, redirect("onboarding")
    return company, None


def _with_unpaid(suppliers, company):
    """Attache le reste à payer de chaque fournisseur (une seule requête)."""
    from purchases.models import PurchaseInvoice

    queryset = PurchaseInvoice.objects.filter(
        company=company, status="approved"
    ).prefetch_related("payments")
    suppliers = list(
        suppliers.prefetch_related(
            Prefetch("purchase_invoices", queryset=queryset, to_attr="open_invoices")
        )
    )
    for supplier in suppliers:
        supplier.unpaid = sum(
            (invoice.amount_remaining for invoice in supplier.open_invoices),
            start=0,
        )
    return suppliers


@login_required
def supplier_list(request):
    company, bounce = _company_or_redirect(request)
    if bounce:
        return bounce
    queryset = Supplier.objects.filter(company=company)
    query = (request.GET.get("q") or "").strip()
    active = (request.GET.get("actif") or "").strip()
    if query:
        from django.db.models import Q

        digits = "".join(char for char in query if char.isdigit())
        lookup = (
            Q(name__icontains=query)
            | Q(siret__icontains=query)
            | Q(tva_intra__icontains=query)
            | Q(email__icontains=query)
        )
        if digits:
            lookup |= Q(siret__startswith=digits) | Q(tva_intra__icontains=digits)
        queryset = queryset.filter(lookup)
    if active == "1":
        queryset = queryset.filter(is_active=True)
    elif active == "0":
        queryset = queryset.filter(is_active=False)
    if request.GET.get("export") == "csv":
        from core.csv_utils import csv_response

        rows = [
            [
                supplier.name,
                supplier.siret,
                supplier.tva_intra,
                supplier.email,
                supplier.phone,
                supplier.address,
                supplier.contact_name,
                supplier.payment_terms_days,
                "Oui" if supplier.is_active else "Non",
            ]
            for supplier in queryset
        ]
        return csv_response(
            "fournisseurs",
            [
                "Nom", "SIRET", "TVA intracommunautaire", "Email", "Téléphone",
                "Adresse", "Contact", "Délai de paiement", "Actif",
            ],
            rows,
        )
    suppliers = _with_unpaid(queryset, company)
    return render(
        request,
        "suppliers/list.html",
        {
            "company": company,
            "suppliers": suppliers,
            "query": query,
            "active": active,
            "show_create": bool(query) and not suppliers,
        },
    )


@login_required
def supplier_lookup(request):
    """Recherche une société par nom, SIREN ou SIRET pour préremplir le fournisseur."""
    company, bounce = _company_or_redirect(request)
    if bounce:
        return bounce
    query = " ".join((request.GET.get("q") or "").split())[:80]
    results = []
    search_message = ""
    if query:
        results, error = search_entreprises(query)
        if error:
            search_message = SUPPLIER_SEARCH_ERRORS.get(
                error, SUPPLIER_SEARCH_ERRORS["error"]
            )
        elif not results:
            search_message = SUPPLIER_SEARCH_ERRORS["empty"]
        for row in results:
            siren = (row.get("siren") or "")[:9]
            row["tva"] = french_vat_from_siren(siren)
            notes = [part for part in (f"SIREN {siren}" if siren else "",
                                       f"NAF {row.get('naf')}" if row.get("naf") else "",
                                       row.get("forme") or "") if part]
            row["notes"] = " · ".join(notes)
    return render(
        request,
        "suppliers/lookup.html",
        {
            "company": company,
            "query": query,
            "results": results,
            "search_message": search_message,
        },
    )


@login_required
def supplier_import(request):
    from core.csv_utils import digits, parse_bool, pick, read_csv
    from django.db import IntegrityError

    company, bounce = _company_or_redirect(request)
    if bounce:
        return bounce
    if request.method == "POST":
        upload = request.FILES.get("csv_file")
        if not upload:
            messages.error(request, "Choisissez un fichier CSV.")
        else:
            try:
                _header, rows = read_csv(upload)
            except ValueError as exc:
                messages.error(request, str(exc))
            else:
                created = updated = skipped = 0
                for row in rows:
                    name = pick(
                        row, "nom", "name", "raison sociale", "fournisseur", "supplier"
                    )[:200]
                    if len(name) < 2:
                        skipped += 1
                        continue
                    siret = digits(pick(row, "siret", "siren"), 14)
                    tva = pick(
                        row, "tva", "tva intra", "tva intracommunautaire", "vat"
                    )[:20]
                    email = pick(row, "email", "e-mail", "mail", "courriel")[:254]
                    phone = pick(
                        row, "telephone", "téléphone", "tel", "phone", "mobile"
                    )[:30]
                    address = pick(row, "adresse", "address")[:255]
                    contact_name = pick(
                        row, "contact", "contact name", "nom du contact"
                    )[:120]
                    terms_raw = pick(
                        row, "delai de paiement", "délai de paiement", "delai", "terms"
                    )
                    try:
                        terms = int("".join(ch for ch in terms_raw if ch.isdigit()) or 30)
                    except ValueError:
                        terms = 30
                    active = parse_bool(pick(row, "actif", "active", "statut"), True)
                    existing = None
                    if siret:
                        existing = Supplier.objects.filter(company=company, siret=siret).first()
                    if existing is None and tva:
                        existing = Supplier.objects.filter(company=company, tva_intra=tva).first()
                    if existing is None:
                        existing = Supplier.objects.filter(company=company, name__iexact=name).first()
                    try:
                        if existing is None:
                            Supplier.objects.create(
                                company=company,
                                name=name,
                                siret=siret,
                                tva_intra=tva,
                                email=email,
                                phone=phone,
                                address=address,
                                contact_name=contact_name,
                                payment_terms_days=max(0, terms),
                                is_active=active,
                                created_from="historical_import",
                            )
                            created += 1
                        else:
                            existing.name = name
                            if siret:
                                existing.siret = siret
                            if tva:
                                existing.tva_intra = tva
                            if email:
                                existing.email = email
                            if phone:
                                existing.phone = phone
                            if address:
                                existing.address = address
                            if contact_name:
                                existing.contact_name = contact_name
                            existing.payment_terms_days = max(0, terms)
                            existing.is_active = active
                            existing.save()
                            updated += 1
                    except IntegrityError:
                        skipped += 1
                messages.success(
                    request,
                    f"Import fournisseurs : {created} créé(s), {updated} mis à jour, {skipped} ignoré(s).",
                )
                return redirect("suppliers:list")
    return render(request, "documents/csv_import.html", {
        "company": company,
        "title": "Importer des fournisseurs",
        "subtitle": "Un fournisseur par ligne. Les doublons sont reconnus par SIRET, TVA ou nom.",
        "columns": "Nom, SIRET, TVA, Email, Téléphone, Adresse, Contact, Délai de paiement, Actif",
        "cancel_url": reverse("suppliers:list") + f"?societe={company.id}",
    })


@login_required
def supplier_create(request):
    company, bounce = _company_or_redirect(request)
    if bounce:
        return bounce
    initial = {}
    if request.method == "GET":
        for key in ("name", "siret", "tva", "address", "notes"):
            value = (request.GET.get(key) or "").strip()
            if value:
                initial[key] = value[:255]
        if initial.get("tva"):
            initial["tva_intra"] = initial.pop("tva")
    form = SupplierForm(request.POST or None, initial=initial)
    if request.method == "POST" and form.is_valid():
        supplier = form.save(commit=False)
        supplier.company = company
        supplier.created_from = "manual"
        supplier.save()
        messages.success(request, "Fournisseur créé.")
        return redirect("suppliers:detail", pk=supplier.pk)
    return render(
        request,
        "suppliers/form.html",
        {"company": company, "form": form, "supplier": None},
    )


@login_required
def supplier_edit(request, pk):
    company, bounce = _company_or_redirect(request)
    if bounce:
        return bounce
    supplier = get_object_or_404(Supplier, pk=pk, company=company)
    form = SupplierForm(request.POST or None, instance=supplier)
    if request.method == "POST" and form.is_valid():
        form.save()
        messages.success(request, "Fournisseur mis à jour.")
        return redirect("suppliers:detail", pk=supplier.pk)
    return render(
        request,
        "suppliers/form.html",
        {"company": company, "form": form, "supplier": supplier},
    )


@login_required
def supplier_detail(request, pk):
    company, bounce = _company_or_redirect(request)
    if bounce:
        return bounce
    supplier = get_object_or_404(Supplier, pk=pk, company=company)
    invoices = list(
        supplier.purchase_invoices.select_related("journal_entry")
        .prefetch_related("payments")
        .order_by("-invoice_date", "-created_at")
    )
    unpaid = sum(
        (invoice.amount_remaining for invoice in invoices if invoice.status == "approved"),
        start=0,
    )
    total = sum((invoice.amount_ttc for invoice in invoices), start=0)
    return render(
        request,
        "suppliers/detail.html",
        {
            "company": company,
            "supplier": supplier,
            "invoices": invoices,
            "unpaid": unpaid,
            "total": total,
        },
    )


@require_POST
@login_required
def supplier_toggle(request, pk):
    company, bounce = _company_or_redirect(request)
    if bounce:
        return bounce
    supplier = get_object_or_404(Supplier, pk=pk, company=company)
    supplier.is_active = not supplier.is_active
    supplier.save(update_fields=["is_active", "updated_at"])
    messages.success(
        request,
        "Fournisseur activé." if supplier.is_active else "Fournisseur désactivé.",
    )
    return redirect("suppliers:detail", pk=supplier.pk)
