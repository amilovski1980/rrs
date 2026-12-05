"""Émission, encaissement, conversion devis et avoirs."""
from decimal import Decimal
from datetime import timedelta
import uuid

from django.db import transaction
from django.utils import timezone

from accounting.models import EntryLine, JournalEntry

from .models import (
    CreditNote,
    Invoice,
    InvoiceLine,
    Payment,
    Quote,
    QuoteLine,
    next_invoice_number,
)


def _account(company, code):
    return company.accounts.filter(code=code).first()


def _entry(company, journal_code, label, reference, lines, on_date):
    existing = JournalEntry.objects.filter(
        company=company, reference=reference
    ).first()
    if existing:
        return existing
    journal = company.journals.filter(code=journal_code).first()
    if journal is None or any(account is None for account, _, _ in lines):
        return None
    with transaction.atomic():
        entry = JournalEntry.objects.create(
            company=company,
            journal=journal,
            date=on_date,
            label=label[:200],
            reference=reference[:50],
            validated=True,
        )
        for account, debit, credit in lines:
            EntryLine.objects.create(
                entry=entry,
                account=account,
                debit=debit,
                credit=credit,
            )
    return entry


def post_sale(invoice, on_date=None):
    """Écriture de vente 411 / 706 / 44571. Sans effet si elle existe déjà."""
    on_date = on_date or timezone.localdate()
    company = invoice.company
    ht = invoice.amount_ht
    vat = invoice.vat_amount
    ttc = invoice.amount_ttc
    sales = _account(company, "706") or _account(company, "701")
    lines = [(_account(company, "411"), ttc, Decimal("0.00"))]
    if vat > 0 and _account(company, "44571"):
        lines.append((sales, Decimal("0.00"), ht))
        lines.append((_account(company, "44571"), Decimal("0.00"), vat))
    else:
        lines.append((sales, Decimal("0.00"), ttc))
    return _entry(
        company,
        "VEN",
        f"Facture {invoice.number} — {invoice.client_name}",
        invoice.number,
        lines,
        on_date,
    )


def sync_sale(invoice):
    """Recalcule la vente et les encaissements après modification d'une facture.

    Les écritures de vente et de règlement sont supprimées puis recréées à
    l'identique (mêmes dates, mêmes montants encaissés), y compris pour une
    facture partiellement ou totalement payée.
    """
    if invoice.status == "draft":
        return None
    company = invoice.company
    number = invoice.number
    sale_entry = JournalEntry.objects.filter(
        company=company, reference=number
    ).first()
    sale_date = sale_entry.date if sale_entry else (
        invoice.created_at.date() if invoice.created_at else timezone.localdate()
    )
    JournalEntry.objects.filter(company=company, reference=number).delete()
    JournalEntry.objects.filter(
        company=company, reference__startswith=f"{number}-"
    ).delete()
    for payment in invoice.payments.all():
        entry = payment.journal_entry
        if entry is not None:
            payment.journal_entry = None
            payment.save(update_fields=["journal_entry"])
            entry.delete()
    posted = post_sale(invoice, sale_date)
    for payment in invoice.payments.all():
        reference = (payment.reference or f"{number}-P{payment.id.hex[:6]}")[:50]
        if reference == number:
            reference = f"{number}-P{payment.id.hex[:6]}"[:50]
        entry = _entry(
            company,
            "BQ",
            f"Encaissement {number} — {invoice.client_name}",
            reference,
            [
                (_account(company, "512"), payment.amount, Decimal("0.00")),
                (_account(company, "411"), Decimal("0.00"), payment.amount),
            ],
            payment.paid_at,
        )
        if entry is not None:
            payment.journal_entry = entry
            payment.save(update_fields=["journal_entry"])
    invoice.refresh_payment_status()
    return posted


def issue_invoice(invoice):
    """Attribue le numéro définitif et passe la vente au journal."""
    if invoice.status != "draft":
        post_sale(invoice)
        return invoice
    today = timezone.localdate()
    # Numéro + statut + écriture dans une même transaction : un échec ne
    # consomme pas de numéro et ne laisse pas la facture à moitié émise.
    with transaction.atomic():
        invoice.number = next_invoice_number(invoice.company, today.year)
        invoice.status = "issued"
        if not invoice.due_date:
            base = invoice.created_at.date() if invoice.created_at else today
            invoice.due_date = base + timedelta(
                days=invoice.company.payment_terms_days or 30
            )
        invoice.save(update_fields=["number", "status", "due_date"])
        post_sale(invoice, today)
    return invoice


def pay_invoice(invoice):
    """Passe la vente si besoin, puis l'encaissement 512 / 411 (paiement total)."""
    if invoice.status == "paid":
        return invoice
    if invoice.status == "draft":
        issue_invoice(invoice)
    else:
        post_sale(invoice)
    remaining = invoice.amount_remaining
    if remaining <= 0:
        remaining = invoice.amount_ttc
    today = timezone.localdate()
    register_payment(
        invoice,
        amount=remaining,
        method="transfer",
        paid_at=today,
        reference=f"{invoice.number}-REG",
        post_accounting=True,
    )
    return invoice


def register_payment(
    invoice,
    amount,
    method="transfer",
    paid_at=None,
    reference="",
    notes="",
    post_accounting=True,
):
    """Enregistre un paiement (partiel ou total) et met à jour le statut."""
    amount = Decimal(str(amount)).quantize(Decimal("0.01"))
    if amount <= 0:
        raise ValueError("Le montant du paiement doit être positif.")
    if invoice.status == "draft":
        raise ValueError("Impossible d'encaisser un brouillon : émettez la facture d'abord.")
    paid_at = paid_at or timezone.localdate()
    company = invoice.company
    with transaction.atomic():
        payment = Payment.objects.create(
            company=company,
            invoice=invoice,
            amount=amount,
            method=method,
            paid_at=paid_at,
            reference=(reference or "")[:100],
            notes=(notes or "")[:255],
        )
        if post_accounting:
            ref = (reference or f"{invoice.number}-P{payment.id.hex[:6]}")[:50]
            entry = _entry(
                company,
                "BQ",
                f"Encaissement {invoice.number} — {invoice.client_name}",
                ref,
                [
                    (_account(company, "512"), amount, Decimal("0.00")),
                    (_account(company, "411"), Decimal("0.00"), amount),
                ],
                paid_at,
            )
            if entry is not None:
                payment.journal_entry = entry
                payment.save(update_fields=["journal_entry"])
        invoice.refresh_payment_status()
    return payment


@transaction.atomic
def delete_payment(payment):
    """Supprime un encaissement et l'écriture BQ liée (pas d'orphelin)."""
    invoice = payment.invoice
    entry = payment.journal_entry
    payment.delete()
    if entry is not None:
        entry.delete()
    invoice.refresh_payment_status()
    if invoice.status == "paid" and invoice.amount_paid < invoice.amount_ttc:
        invoice.status = "issued"
        invoice.save(update_fields=["status"])


@transaction.atomic
def delete_invoice(invoice):
    """Supprime une facture et toutes ses écritures comptables liées.

    Un avoir lié bloque la suppression (document comptable protégé) : seul un
    avoir brouillon peut être supprimé avant la facture.
    """
    if invoice.credit_notes.exists():
        raise ValueError("Un avoir est lié à cette facture.")
    company = invoice.company
    number = invoice.number
    for payment in invoice.payments.all():
        entry = payment.journal_entry
        if entry is not None:
            payment.journal_entry = None
            payment.save(update_fields=["journal_entry"])
            entry.delete()
    JournalEntry.objects.filter(company=company, reference=number).delete()
    JournalEntry.objects.filter(
        company=company, reference__startswith=f"{number}-"
    ).delete()
    invoice.delete()


def convert_quote_to_invoice(quote):
    """Convertit un devis en facture brouillon (numéro FAC consommé à l'émission)."""
    if quote.status == "converted" and quote.converted_invoice_id:
        return quote.converted_invoice
    if quote.status == "rejected":
        raise ValueError("Un devis refusé ne peut pas être converti.")
    company = quote.company
    with transaction.atomic():
        invoice = Invoice.objects.create(
            company=company,
            number=f"BR-{uuid.uuid4().hex[:10]}",
            client=quote.client,
            client_name=quote.client_name,
            client_siren=quote.client_siren,
            client_tva_intra=quote.client_tva_intra
            or (getattr(quote.client, "tva_intra", "") if quote.client else ""),
            client_address=quote.client_address
            or (getattr(quote.client, "address", "") if quote.client else ""),
            project=quote.project,
            amount_ht=quote.amount_ht,
            vat_rate=quote.vat_rate,
            status="draft",
        )
        for line in quote.lines.all():
            InvoiceLine.objects.create(
                invoice=invoice,
                product=line.product,
                description=line.description,
                quantity=line.quantity,
                unit_price=line.unit_price,
                vat_rate=line.vat_rate,
                position=line.position,
            )
        recompute_invoice_totals_from_lines(invoice)
        quote.converted_invoice = invoice
        quote.status = "converted"
        quote.save(update_fields=["converted_invoice", "status", "updated_at"])
    return invoice


def issue_credit_note(credit_note):
    """Attribue un numéro d'avoir (série AVO) sans trou."""
    if credit_note.status != "draft":
        return credit_note
    today = timezone.localdate()
    credit_note.number = next_invoice_number(credit_note.company, today.year, prefix="AVO")
    credit_note.status = "issued"
    credit_note.save(update_fields=["number", "status"])
    return credit_note


def issue_quote_number(quote):
    """Attribue un numéro de devis (série DEV) si encore temporaire."""
    if quote.number.startswith("BR-") or quote.number.startswith("DV-TMP"):
        today = timezone.localdate()
        quote.number = next_invoice_number(quote.company, today.year, prefix="DEV")
        if quote.status == "draft":
            quote.status = "sent"
            quote.save(update_fields=["number", "status", "updated_at"])
        else:
            quote.save(update_fields=["number", "updated_at"])
    return quote


def recompute_invoice_totals_from_lines(invoice):
    """Recalcule amount_ht / vat_rate à partir des lignes si présentes."""
    lines = list(invoice.lines.all())
    if not lines:
        return invoice
    total_ht = sum((line.amount_ht for line in lines), Decimal("0.00")).quantize(
        Decimal("0.01")
    )
    bases: dict[Decimal, Decimal] = {}
    for line in lines:
        rate = Decimal(str(line.vat_rate)).quantize(Decimal("0.01"))
        bases[rate] = bases.get(rate, Decimal("0.00")) + line.amount_ht
    # Le modèle Invoice ne porte qu'un taux global : on conserve le taux
    # dominant pour l'affichage, la TVA réelle étant calculée ligne par ligne.
    invoice.amount_ht = total_ht
    invoice.vat_rate = (
        Decimal("0.00") if invoice.reverse_charge else max(bases, key=bases.get)
    )
    invoice.save(update_fields=["amount_ht", "vat_rate"])
    return invoice


def recompute_quote_totals_from_lines(quote):
    """Recalcule amount_ht / vat_rate d'un devis depuis ses lignes."""
    lines = list(quote.lines.all())
    if not lines:
        return quote
    total_ht = sum((line.amount_ht for line in lines), Decimal("0.00")).quantize(
        Decimal("0.01")
    )
    bases: dict[Decimal, Decimal] = {}
    for line in lines:
        rate = Decimal(str(line.vat_rate)).quantize(Decimal("0.01"))
        bases[rate] = bases.get(rate, Decimal("0.00")) + line.amount_ht
    quote.amount_ht = total_ht
    quote.vat_rate = max(bases, key=bases.get)
    quote.save(update_fields=["amount_ht", "vat_rate", "updated_at"])
    return quote
