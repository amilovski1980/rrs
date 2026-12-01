from django.core.management.base import BaseCommand

from documents.recurrence import run_due_recurrences


class Command(BaseCommand):
    help = "Génère les brouillons de factures mensuelles récurrentes arrivées à échéance."

    def handle(self, *args, **options):
        invoices = run_due_recurrences()
        self.stdout.write(f"{len(invoices)} facture(s) récurrente(s) générée(s).")
