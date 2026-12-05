import uuid
import calendar
from datetime import date, timedelta
from decimal import Decimal

from django.db import models
from django.db.models import Sum
from django.utils import timezone

# Mention facturation électronique (L.111-8 Code de commerce, arrêté 2026)
E_INVOICING_STATUSES = [
    ("draft", "Brouillon"),
    ("issued", "Émise"),
    ("received", "Réceptionnée (PA)"),
    ("paid", "Payée"),
    ("late", "Dépassé"),
    ("archived", "Archivée (import)"),
]

INVOICE_SOURCES = [
    ("native", "RRS Sandy"),
    ("historical_import", "Import d'historique"),
    ("recurring", "Facture récurrente"),
]

QUOTE_STATUSES = [
    ("draft", "Brouillon"),
    ("sent", "Envoyé"),
    ("accepted", "Accepté"),
    ("converted", "Converti en facture"),
    ("rejected", "Refusé"),
    ("expired", "Expiré"),
]

CREDIT_NOTE_STATUSES = [
    ("draft", "Brouillon"),
    ("issued", "Émis"),
    ("applied", "Appliqué"),
]

PROJECT_STATUSES = [
    ("open", "Ouvert"),
    ("in_progress", "En cours"),
    ("done", "Terminé"),
    ("cancelled", "Annulé"),
]

PAYMENT_METHODS = [
    ("transfer", "Virement"),
    ("card", "Carte"),
    ("check", "Chèque"),
    ("cash", "Espèces"),
    ("other", "Autre"),
]


class Client(models.Model):
    """Client de la société (isolation multi-tenant)."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    company = models.ForeignKey(
        "companies.Company", on_delete=models.CASCADE, related_name="clients"
    )
    name = models.CharField(max_length=200, verbose_name="Nom")
    siren = models.CharField(max_length=9, blank=True, verbose_name="SIREN")
    tva_intra = models.CharField(max_length=20, blank=True, verbose_name="TVA intracommunautaire")
    legal_form = models.CharField(max_length=30, blank=True, verbose_name="Forme juridique")
    rcs = models.CharField(max_length=40, blank=True, verbose_name="RCS")
    address = models.CharField(max_length=255, blank=True, verbose_name="Adresse")
    email = models.EmailField(blank=True, verbose_name="E-mail")
    phone = models.CharField(max_length=30, blank=True, verbose_name="Téléphone")
    notes = models.TextField(blank=True, verbose_name="Notes")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["name"]
        verbose_name = "Client"
        verbose_name_plural = "Clients"
        constraints = [
            models.UniqueConstraint(
                fields=["company", "siren"],
                condition=~models.Q(siren=""),
                name="uniq_client_siren_per_company",
            ),
        ]

    def __str__(self):
        return self.name


class Product(models.Model):
    """Produit ou service réutilisable sur les lignes de facture / devis."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    company = models.ForeignKey(
        "companies.Company", on_delete=models.CASCADE, related_name="products"
    )
    label = models.CharField(max_length=200, verbose_name="Libellé")
    description = models.TextField(blank=True, verbose_name="Description")
    unit_price = models.DecimalField(
        max_digits=12, decimal_places=2, default=Decimal("0.00"), verbose_name="Prix unitaire HT"
    )
    vat_rate = models.DecimalField(
        max_digits=4, decimal_places=2, default=Decimal("20.00"), verbose_name="Taux de TVA (%)"
    )
    unit = models.CharField(max_length=30, blank=True, default="unité", verbose_name="Unité")
    active = models.BooleanField(default=True, verbose_name="Actif")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["label"]
        verbose_name = "Produit / service"
        verbose_name_plural = "Produits / services"

    def __str__(self):
        return self.label


class Project(models.Model):
    """Projet pouvant être lié à des devis et factures."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    company = models.ForeignKey(
        "companies.Company", on_delete=models.CASCADE, related_name="projects"
    )
    client = models.ForeignKey(
        Client, on_delete=models.SET_NULL, null=True, blank=True, related_name="projects"
    )
    name = models.CharField(max_length=200, verbose_name="Nom")
    description = models.TextField(blank=True, verbose_name="Description")
    status = models.CharField(
        max_length=20, choices=PROJECT_STATUSES, default="open", verbose_name="État"
    )
    start_date = models.DateField(null=True, blank=True, verbose_name="Début")
    end_date = models.DateField(null=True, blank=True, verbose_name="Fin")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-created_at"]
        verbose_name = "Projet"
        verbose_name_plural = "Projets"

    def __str__(self):
        return self.name


class InvoiceSeries(models.Model):
    """Série de numérotation séquentielle sans trou par exercice et préfixe."""

    company = models.ForeignKey(
        "companies.Company", on_delete=models.CASCADE, related_name="series"
    )
    prefix = models.CharField(max_length=10, default="FAC")
    year = models.PositiveIntegerField()
    last_number = models.PositiveIntegerField(default=0)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["company", "year", "prefix"], name="uniq_serie_annee_prefix"
            )
        ]
        db_table = "documents_invoice_series"


def next_invoice_number(company, year, prefix="FAC"):
    """Numérotation atomique transactionnelle, sans collision avec l'existant.

    La série peut être en retard (imports, reprise de données, ancienne
    numérotation manuelle). On avance donc jusqu'au premier numéro libre de la
    société au lieu de faire confiance aveuglément à ``last_number``.
    """
    from django.db import transaction

    with transaction.atomic():
        series, _ = InvoiceSeries.objects.select_for_update().get_or_create(
            company=company, year=year, prefix=prefix
        )
        last = series.last_number
        while True:
            last += 1
            number = f"{prefix}-{year}-{last:05d}"
            taken = Invoice.objects.filter(company=company, number=number).exists()
            if not taken:
                break
        series.last_number = last
        series.save(update_fields=["last_number"])
        return number


class Invoice(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    company = models.ForeignKey(
        "companies.Company", on_delete=models.CASCADE, related_name="invoices"
    )
    number = models.CharField(max_length=30, editable=False)
    client = models.ForeignKey(
        Client,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="invoices",
        verbose_name="Client (fiche)",
    )
    client_name = models.CharField(max_length=200)
    client_siren = models.CharField(max_length=9, blank=True)
    client_tva_intra = models.CharField(
        max_length=20, blank=True, verbose_name="TVA intracommunautaire du client"
    )
    client_address = models.CharField(max_length=255, blank=True, verbose_name="Adresse du client")
    project = models.ForeignKey(
        Project,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="invoices",
        verbose_name="Projet",
    )
    amount_ht = models.DecimalField(max_digits=12, decimal_places=2)
    vat_rate = models.DecimalField(max_digits=4, decimal_places=2, default=0)
    reverse_charge = models.BooleanField(
        default=False,
        verbose_name="Autoliquidation de la TVA (UE)",
        help_text="Client professionnel établi dans un autre État membre : TVA due par le preneur.",
    )
    vat_exemption_reason = models.CharField(
        max_length=255, blank=True, verbose_name="Mention d'exonération de TVA"
    )
    status = models.CharField(max_length=12, choices=E_INVOICING_STATUSES, default="draft")
    source = models.CharField(
        max_length=20,
        choices=INVOICE_SOURCES,
        default="native",
        verbose_name="Provenance",
    )
    recurrence = models.ForeignKey(
        "InvoiceRecurrence",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="generated_invoices",
        verbose_name="Facture récurrente",
    )
    due_date = models.DateField(null=True, blank=True, verbose_name="Date d'échéance")
    file = models.FileField(upload_to="invoices/", null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]
        constraints = [
            models.UniqueConstraint(
                fields=["company", "number"], name="uniq_invoice_company_number"
            )
        ]

    def __str__(self):
        return self.number

    @property
    def vat_amount(self):
        if self.reverse_charge:
            return Decimal("0.00")
        # Une facture peut contenir plusieurs taux de TVA : le montant se calcule
        # ligne par ligne, le taux global n'étant qu'un résumé d'affichage.
        if self.pk:
            lines = list(self.lines.all())
            if lines:
                total = sum((line.vat_amount for line in lines), Decimal("0.00"))
                return total.quantize(Decimal("0.01"))
        return (self.amount_ht * self.vat_rate / Decimal("100")).quantize(Decimal("0.01"))

    @property
    def amount_ttc(self):
        return (self.amount_ht + self.vat_amount).quantize(Decimal("0.01"))

    @property
    def amount_paid(self):
        total = self.payments.aggregate(s=Sum("amount"))["s"]
        return (total or Decimal("0.00")).quantize(Decimal("0.01"))

    @property
    def amount_remaining(self):
        rem = self.amount_ttc - self.amount_paid
        if rem < 0:
            return Decimal("0.00")
        return rem.quantize(Decimal("0.01"))

    @property
    def resolved_client(self):
        """Fiche client liée, ou retrouvée par SIREN/nom pour les anciens documents."""
        if self.client_id:
            return self.client
        if hasattr(self, "_resolved_client"):
            return self._resolved_client
        client = None
        if self.company_id:
            queryset = Client.objects.filter(company_id=self.company_id)
            if self.client_siren:
                client = queryset.filter(siren=self.client_siren).first()
            if client is None and (self.client_name or "").strip():
                client = queryset.filter(name__iexact=self.client_name.strip()).first()
        self._resolved_client = client
        return client

    @property
    def display_client_address(self):
        client = self.resolved_client
        return self.client_address or (client.address if client else "")

    @property
    def display_client_address_lines(self):
        from .formatting import split_address_lines

        return split_address_lines(self.display_client_address)

    @property
    def display_client_tva_intra(self):
        client = self.resolved_client
        return self.client_tva_intra or (client.tva_intra if client else "")

    @property
    def display_client_siren(self):
        client = self.resolved_client
        return self.client_siren or (client.siren if client else "")

    @property
    def effective_due_date(self):
        """Échéance contractuelle, ou échéance usuelle à 30 jours pour l'existant."""
        if self.due_date:
            return self.due_date
        if self.created_at:
            return self.created_at.date() + timedelta(days=30)
        return None

    @property
    def is_late(self):
        """Facture ouverte dont l'échéance est dépassée.

        Le statut ``late`` reste prioritaire ; à défaut, l'échéance explicite
        (ou l'échéance usuelle à 30 jours) fait foi.
        """
        if self.status == "late":
            return True
        if self.status not in ("issued", "received"):
            return False
        due = self.effective_due_date
        if due is None:
            return False
        return timezone.localdate() > due

    def refresh_payment_status(self):
        """Met à jour le statut payé / émis selon les paiements enregistrés."""
        if self.status == "draft":
            return
        paid = self.amount_paid
        ttc = self.amount_ttc
        if paid <= 0:
            if self.status == "paid":
                self.status = "issued"
                self.save(update_fields=["status"])
            return
        if paid >= ttc:
            if self.status != "paid":
                self.status = "paid"
                self.save(update_fields=["status"])
        elif self.status == "paid":
            self.status = "issued"
            self.save(update_fields=["status"])


class InvoiceLine(models.Model):
    """Ligne de facture, éventuellement préremplie depuis le catalogue."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    invoice = models.ForeignKey(Invoice, on_delete=models.CASCADE, related_name="lines")
    product = models.ForeignKey(
        Product,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="invoice_lines",
        verbose_name="Produit / service",
    )
    description = models.CharField(max_length=255, verbose_name="Désignation")
    quantity = models.DecimalField(
        max_digits=12, decimal_places=3, default=Decimal("1.000"), verbose_name="Quantité"
    )
    unit_price = models.DecimalField(
        max_digits=12, decimal_places=2, default=Decimal("0.00"), verbose_name="Prix unitaire HT"
    )
    vat_rate = models.DecimalField(
        max_digits=4, decimal_places=2, default=Decimal("20.00"), verbose_name="TVA (%)"
    )
    position = models.PositiveSmallIntegerField(default=0)

    class Meta:
        ordering = ["position", "id"]
        verbose_name = "Ligne de facture"
        verbose_name_plural = "Lignes de facture"

    @property
    def amount_ht(self):
        return (self.quantity * self.unit_price).quantize(Decimal("0.01"))

    @property
    def vat_amount(self):
        return (self.amount_ht * self.vat_rate / Decimal("100")).quantize(Decimal("0.01"))

    @property
    def amount_ttc(self):
        return (self.amount_ht + self.vat_amount).quantize(Decimal("0.01"))


class Quote(models.Model):
    """Devis pouvant être converti en facture (numérotation séparée)."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    company = models.ForeignKey(
        "companies.Company", on_delete=models.CASCADE, related_name="quotes"
    )
    number = models.CharField(max_length=30, unique=True, editable=False)
    client = models.ForeignKey(
        Client, on_delete=models.SET_NULL, null=True, blank=True, related_name="quotes"
    )
    client_name = models.CharField(max_length=200)
    client_siren = models.CharField(max_length=9, blank=True)
    client_tva_intra = models.CharField(max_length=20, blank=True, verbose_name="TVA intracommunautaire du client")
    client_address = models.CharField(max_length=255, blank=True, verbose_name="Adresse du client")
    project = models.ForeignKey(
        Project, on_delete=models.SET_NULL, null=True, blank=True, related_name="quotes"
    )
    amount_ht = models.DecimalField(max_digits=12, decimal_places=2)
    vat_rate = models.DecimalField(max_digits=4, decimal_places=2, default=0)
    status = models.CharField(max_length=12, choices=QUOTE_STATUSES, default="draft")
    valid_until = models.DateField(null=True, blank=True, verbose_name="Valable jusqu'au")
    notes = models.TextField(blank=True)
    converted_invoice = models.OneToOneField(
        Invoice,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="source_quote",
        verbose_name="Facture convertie",
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-created_at"]
        verbose_name = "Devis"
        verbose_name_plural = "Devis"

    def __str__(self):
        return self.number

    @property
    def resolved_client(self):
        if self.client_id:
            return self.client
        if hasattr(self, "_resolved_client"):
            return self._resolved_client
        client = None
        if self.company_id:
            queryset = Client.objects.filter(company_id=self.company_id)
            if self.client_siren:
                client = queryset.filter(siren=self.client_siren).first()
            if client is None and (self.client_name or "").strip():
                client = queryset.filter(name__iexact=self.client_name.strip()).first()
        self._resolved_client = client
        return client

    @property
    def display_client_address(self):
        client = self.resolved_client
        return self.client_address or (client.address if client else "")

    @property
    def display_client_address_lines(self):
        from .formatting import split_address_lines

        return split_address_lines(self.display_client_address)

    @property
    def display_client_tva_intra(self):
        client = self.resolved_client
        return self.client_tva_intra or (client.tva_intra if client else "")

    @property
    def display_client_siren(self):
        client = self.resolved_client
        return self.client_siren or (client.siren if client else "")

    @property
    def vat_amount(self):
        # Comme une facture, un devis peut porter plusieurs taux de TVA.
        if self.pk:
            lines = list(self.lines.all())
            if lines:
                total = sum((line.vat_amount for line in lines), Decimal("0.00"))
                return total.quantize(Decimal("0.01"))
        return (self.amount_ht * self.vat_rate / Decimal("100")).quantize(Decimal("0.01"))

    @property
    def amount_ttc(self):
        return (self.amount_ht + self.vat_amount).quantize(Decimal("0.01"))


class QuoteLine(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    quote = models.ForeignKey(Quote, on_delete=models.CASCADE, related_name="lines")
    product = models.ForeignKey(
        Product, on_delete=models.SET_NULL, null=True, blank=True, related_name="quote_lines"
    )
    description = models.CharField(max_length=255)
    quantity = models.DecimalField(max_digits=12, decimal_places=3, default=Decimal("1.000"))
    unit_price = models.DecimalField(max_digits=12, decimal_places=2, default=Decimal("0.00"))
    vat_rate = models.DecimalField(max_digits=4, decimal_places=2, default=Decimal("20.00"))
    position = models.PositiveSmallIntegerField(default=0)

    class Meta:
        ordering = ["position", "id"]

    @property
    def amount_ht(self):
        return (self.quantity * self.unit_price).quantize(Decimal("0.01"))

    @property
    def vat_amount(self):
        return (self.amount_ht * self.vat_rate / Decimal("100")).quantize(Decimal("0.01"))

    @property
    def amount_ttc(self):
        return (self.amount_ht + self.vat_amount).quantize(Decimal("0.01"))


class EInvoicingSubmission(models.Model):
    """Dépôt de facture électronique (Factur-X) vers une plateforme agréée."""

    PROFILES = [
        ("BASIC", "Factur-X BASIC"),
        ("EN16931", "Factur-X EN 16931"),
        ("EXTENDED", "Factur-X EXTENDED"),
    ]
    STATUSES = [
        ("generated", "Généré"),
        ("sent", "Transmis"),
        ("accepted", "Accepté"),
        ("rejected", "Refusé"),
        ("error", "Erreur"),
    ]

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    invoice = models.ForeignKey(
        Invoice, on_delete=models.CASCADE, related_name="einvoicing_submissions"
    )
    profile = models.CharField(max_length=12, choices=PROFILES, default="EN16931")
    status = models.CharField(max_length=12, choices=STATUSES, default="generated")
    reference = models.CharField(max_length=80, unique=True)
    platform = models.CharField(max_length=80, blank=True, default="")
    xml_payload = models.TextField()
    checksum = models.CharField(max_length=64, blank=True, default="")
    remote_id = models.CharField(max_length=120, blank=True, default="")
    response_message = models.TextField(blank=True, default="")
    sent_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-created_at"]
        verbose_name = "Facture électronique"
        verbose_name_plural = "Factures électroniques"

    def __str__(self):
        return f"{self.invoice.number} — {self.get_status_display()}"


class CreditNote(models.Model):
    """Avoir lié à une facture."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    company = models.ForeignKey(
        "companies.Company", on_delete=models.CASCADE, related_name="credit_notes"
    )
    number = models.CharField(max_length=30, unique=True, editable=False)
    invoice = models.ForeignKey(
        Invoice, on_delete=models.PROTECT, related_name="credit_notes", verbose_name="Facture"
    )
    amount_ht = models.DecimalField(max_digits=12, decimal_places=2)
    vat_rate = models.DecimalField(max_digits=4, decimal_places=2, default=0)
    reason = models.CharField(max_length=255, blank=True, verbose_name="Motif")
    status = models.CharField(max_length=12, choices=CREDIT_NOTE_STATUSES, default="draft")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]
        verbose_name = "Avoir"
        verbose_name_plural = "Avoirs"

    def __str__(self):
        return self.number

    @property
    def vat_amount(self):
        return (self.amount_ht * self.vat_rate / Decimal("100")).quantize(Decimal("0.01"))

    @property
    def amount_ttc(self):
        return (self.amount_ht + self.vat_amount).quantize(Decimal("0.01"))


class Payment(models.Model):
    """Paiement (partiel ou total) lié à une facture."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    company = models.ForeignKey(
        "companies.Company", on_delete=models.CASCADE, related_name="payments"
    )
    invoice = models.ForeignKey(
        Invoice, on_delete=models.CASCADE, related_name="payments", verbose_name="Facture"
    )
    amount = models.DecimalField(max_digits=12, decimal_places=2, verbose_name="Montant")
    method = models.CharField(
        max_length=20, choices=PAYMENT_METHODS, default="transfer", verbose_name="Mode"
    )
    paid_at = models.DateField(default=timezone.localdate, verbose_name="Date")
    reference = models.CharField(max_length=100, blank=True, verbose_name="Référence")
    notes = models.CharField(max_length=255, blank=True)
    journal_entry = models.ForeignKey(
        "accounting.JournalEntry",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="customer_payments",
        verbose_name="Écriture comptable",
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-paid_at", "-created_at"]
        verbose_name = "Paiement"
        verbose_name_plural = "Paiements"

    def __str__(self):
        return f"{self.amount} € — {self.invoice.number}"


TICKET_CATEGORIES = [
    ("carburant", "Carburant"),
    ("restauration", "Restauration"),
    ("fournitures", "Fournitures"),
    ("transport", "Transport"),
    ("deplacement", "Déplacement"),
    ("autre", "Autre"),
]

TICKET_STATUSES = [
    ("brouillon", "Brouillon"),
    ("valide", "Validé"),
]


class TicketDeCaisse(models.Model):
    """Ticket de caisse (reçu) saisi ou OCR — draft jusqu'à validation humaine."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    company = models.ForeignKey(
        "companies.Company",
        on_delete=models.CASCADE,
        related_name="tickets_de_caisse",
    )
    date = models.DateField(verbose_name="Date")
    magasin = models.CharField(
        max_length=200, blank=True, verbose_name="Magasin / fournisseur"
    )
    montant_ttc = models.DecimalField(
        max_digits=12, decimal_places=2, verbose_name="Montant TTC"
    )
    montant_tva = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        default=Decimal("0.00"),
        verbose_name="Montant TVA",
    )
    taux_tva = models.DecimalField(
        max_digits=5,
        decimal_places=2,
        default=Decimal("20.00"),
        verbose_name="Taux TVA %",
    )
    categorie = models.CharField(
        max_length=20,
        choices=TICKET_CATEGORIES,
        default="autre",
        verbose_name="Catégorie",
    )
    moyen_paiement = models.CharField(
        max_length=40, blank=True, verbose_name="Moyen de paiement"
    )
    statut = models.CharField(
        max_length=12,
        choices=TICKET_STATUSES,
        default="brouillon",
        verbose_name="Statut",
    )
    image = models.FileField(
        upload_to="tickets/",
        null=True,
        blank=True,
        verbose_name="Image / scan",
    )
    image_data = models.BinaryField(
        null=True,
        blank=True,
        editable=False,
        verbose_name="Image en base",
        help_text="Repli quand le stockage fichiers est indisponible (Vercel).",
    )
    image_type = models.CharField(
        max_length=80,
        blank=True,
        verbose_name="Type MIME de l'image",
    )
    ocr_text = models.TextField(blank=True, verbose_name="Texte OCR brut")
    line_items = models.JSONField(
        default=list,
        blank=True,
        help_text="Lignes détectées [{description, montant}]",
    )
    journal_entry = models.ForeignKey(
        "accounting.JournalEntry",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="tickets_de_caisse",
        verbose_name="Écriture liée",
    )
    notes = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-date", "-created_at"]
        verbose_name = "Ticket de caisse"
        verbose_name_plural = "Tickets de caisse"

    def __str__(self):
        label = self.magasin or "Ticket"
        return f"{label} · {self.montant_ttc} € · {self.date}"

    @property
    def montant_ht(self):
        ht = self.montant_ttc - self.montant_tva
        if ht < 0:
            return Decimal("0.00")
        return ht.quantize(Decimal("0.01"))


def next_monthly_run(day: int, after: date | None = None) -> date:
    """Prochaine occurrence mensuelle, au jour demandé (borné au mois)."""
    base = after or timezone.localdate()
    year = base.year + (1 if base.month == 12 else 0)
    month = 1 if base.month == 12 else base.month + 1
    last_day = calendar.monthrange(year, month)[1]
    return date(year, month, min(max(int(day or 1), 1), last_day))


class InvoiceRecurrence(models.Model):
    """Facture mensuelle récurrente : copie les lignes d'une facture source."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    company = models.ForeignKey(
        "companies.Company", on_delete=models.CASCADE, related_name="invoice_recurrences"
    )
    source_invoice = models.ForeignKey(
        Invoice,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="recurrence_sources",
        verbose_name="Facture modèle",
    )
    client = models.ForeignKey(
        Client, on_delete=models.SET_NULL, null=True, blank=True, related_name="recurrences"
    )
    client_name = models.CharField(max_length=200)
    client_siren = models.CharField(max_length=9, blank=True)
    client_tva_intra = models.CharField(max_length=20, blank=True)
    project = models.ForeignKey(
        Project, on_delete=models.SET_NULL, null=True, blank=True, related_name="recurrences"
    )
    day_of_month = models.PositiveSmallIntegerField(default=1, verbose_name="Jour du mois")
    next_run = models.DateField(verbose_name="Prochaine génération")
    end_date = models.DateField(null=True, blank=True, verbose_name="Fin")
    active = models.BooleanField(default=True, verbose_name="Active")
    created_at = models.DateTimeField(auto_now_add=True)
    last_generated_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["next_run", "created_at"]
        verbose_name = "Facture récurrente"
        verbose_name_plural = "Factures récurrentes"

    def __str__(self):
        return f"{self.client_name} · le {self.day_of_month} de chaque mois"

    def advance(self) -> None:
        self.next_run = next_monthly_run(self.day_of_month, self.next_run)
        if self.end_date and self.next_run > self.end_date:
            self.active = False

