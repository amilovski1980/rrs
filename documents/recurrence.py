"""Génération des factures mensuelles récurrentes."""
from __future__ import annotations

import uuid
from datetime import date, timedelta

from django.db import transaction
from django.utils import timezone

from .models import Invoice, InvoiceLine, InvoiceRecurrence
from .services import recompute_invoice_totals_from_lines


def _due_date_from(source: Invoice) -> date:
    """Conserve le délai de règlement de la facture modèle."""
    today = timezone.localdate()
    if source.due_date and source.created_at:
        days = (source.due_date - source.created_at.date()).days
    else:
        days = (source.company.payment_terms_days if source.company_id else 0) or 30
    return today + timedelta(days=max(0, days))


@transaction.atomic
def generate_recurrence_invoice(recurrence: InvoiceRecurrence) -> Invoice | None:
    """Crée un brouillon à partir de la facture modèle et avance l'échéance."""
    locked = InvoiceRecurrence.objects.select_for_update().filter(pk=recurrence.pk).first()
    if locked is None:
        return None
    recurrence = locked
    if not recurrence.active:
        return None
    source = recurrence.source_invoice
    if source is None:
        recurrence.active = False
        recurrence.save(update_fields=["active"])
        return None

    invoice = Invoice(
        company=recurrence.company,
        client=recurrence.client,
        client_name=recurrence.client_name,
        client_siren=recurrence.client_siren,
        client_tva_intra=recurrence.client_tva_intra,
        project=recurrence.project,
        status="draft",
        source="recurring",
        number=f"BR-{uuid.uuid4().hex[:10]}",
        amount_ht=0,
        vat_rate=source.vat_rate,
        reverse_charge=source.reverse_charge,
        vat_exemption_reason=source.vat_exemption_reason,
        due_date=_due_date_from(source),
        recurrence=recurrence,
    )
    invoice.save()

    lines = list(source.lines.all())
    InvoiceLine.objects.bulk_create(
        [
            InvoiceLine(
                invoice=invoice,
                product=line.product,
                description=line.description,
                quantity=line.quantity,
                unit_price=line.unit_price,
                vat_rate=line.vat_rate,
                position=line.position,
            )
            for line in lines
        ]
    )
    recompute_invoice_totals_from_lines(invoice)

    recurrence.last_generated_at = timezone.now()
    recurrence.advance()
    recurrence.save(update_fields=["last_generated_at", "next_run", "active"])
    return invoice


def run_due_recurrences(today: date | None = None, limit_per_recurrence: int = 24) -> list[Invoice]:
    """Génère toutes les factures dues ; renvoie les brouillons créés."""
    today = today or timezone.localdate()
    generated: list[Invoice] = []
    due = InvoiceRecurrence.objects.filter(active=True, next_run__lte=today).select_related(
        "source_invoice"
    )
    for recurrence in due:
        for _ in range(limit_per_recurrence):
            current = InvoiceRecurrence.objects.filter(pk=recurrence.pk).first()
            if current is None or not current.active or current.next_run > today:
                break
            invoice = generate_recurrence_invoice(current)
            if invoice is None:
                break
            generated.append(invoice)
    return generated
