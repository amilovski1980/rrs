"""Assistant comptable vocal : lecture de la société et écritures brouillon.

Rien n'est passé au grand livre sans confirm_entry, appelé seulement après
un accord explicite de l'utilisateur.
"""
from datetime import date, datetime, timedelta
from decimal import Decimal, InvalidOperation

from django.db import IntegrityError, transaction
from django.db.models import Q, Sum
from django.urls import reverse
from django.utils import timezone

from accounting.models import ChartAccount, Journal, JournalEntry, EntryLine
from companies.models import Company

JOURNALS = ("ACH", "VEN", "BQ", "CA", "OD")

WIZARD_TOOL_NAMES = frozenset({
    "open_invoice_wizard",
    "search_clients",
    "set_invoice_wizard_client",
    "set_invoice_wizard_dates",
    "add_invoice_wizard_line",
    "remove_invoice_wizard_line",
    "set_invoice_wizard_step",
    "open_quote_wizard",
    "set_quote_wizard_client",
    "set_quote_wizard_dates",
    "add_quote_wizard_line",
    "remove_quote_wizard_line",
    "set_quote_wizard_step",
})


def money(value):
    if value is None or value == "":
        return Decimal("0.00")
    try:
        amount = Decimal(str(value).replace(",", ".").replace(" ", "").replace("€", ""))
    except (InvalidOperation, ValueError):
        raise ValueError("montant illisible")
    return amount.quantize(Decimal("0.01"))


def owned_companies(user):
    return Company.objects.filter(owner=user).order_by("denomination")


def resolve_company(user, company_id=None):
    qs = owned_companies(user)
    if company_id:
        company = qs.filter(pk=company_id).first()
        if company is None:
            raise PermissionError("Cette société ne vous appartient pas.")
        return company
    return qs.first()


def company_card(company):
    return {
        "id": str(company.id),
        "denomination": company.denomination,
        "siren": company.siren,
        "forme": company.forme,
        "regime": company.get_regime_display(),
        "tva": company.get_tva_display(),
        "activites": company.activites or [],
        "exercice_debut": company.exercice_debut.isoformat() if company.exercice_debut else None,
    }


def balance_rows(company):
    validated = Q(entryline__entry__validated=True)
    per_account = ChartAccount.objects.filter(company=company).annotate(
        total_debit=Sum("entryline__debit", filter=validated),
        total_credit=Sum("entryline__credit", filter=validated),
    ).order_by("code")
    rows = []
    for account in per_account:
        debit = account.total_debit or Decimal("0")
        credit = account.total_credit or Decimal("0")
        if debit == 0 and credit == 0:
            continue
        rows.append({
            "code": account.code,
            "label": account.label,
            "debit": str(debit),
            "credit": str(credit),
            "solde": str(debit - credit),
        })
    return rows


def instructions_for(user, company, *, channel: str = "voice"):
    if company is None:
        return (
            "Tu es Aminia, assistante comptable vocale de Road Runner Solutions. "
            "Tu parles français, vouvoiement, phrases courtes. "
            "Cet utilisateur n'a pas encore de société. Dis-lui d'ajouter un SIREN "
            "depuis le cockpit. Ne invente aucun chiffre."
        )
    others = [
        f"{c.denomination} ({c.siren})"
        for c in owned_companies(user).exclude(pk=company.pk)[:5]
    ]
    extra = ""
    if others:
        extra = " Autres sociétés : " + ", ".join(others) + ". Utilise switch_company pour changer."
    from documents.models import Product

    products = list(company.products.filter(active=True).order_by("label")[:40])
    if products:
        catalogue = "; ".join(
            f"{p.label} ({p.unit_price:.2f} € HT, TVA {p.vat_rate:g} %, id {p.id})"
            for p in products
        )
        usage = (
            "dans draft_invoice (champ lines[].product_id)"
            if channel == "chat"
            else "dans add_invoice_wizard_line (champ product_id)"
        )
        extra += (
            " Catalogue produits de la société, à utiliser en priorité pour les lignes "
            f"de facture : {catalogue}. Quand un produit correspond, transmets son id "
            f"{usage}."
        )
    else:
        extra += (
            " Le catalogue produits est vide : utilise une désignation libre pour "
            "les lignes de facture."
        )

    if channel == "chat":
        invoice_help = (
            "Pour une facture, appelle draft_invoice dès que tu as le client et le "
            "montant : un brouillon est créé, l'utilisateur le valide ensuite. "
            "Pour un nouveau client, appelle draft_client : cela crée seulement un "
            "brouillon à valider par un humain, jamais une fiche client définitive. "
        )
        role = (
            "proposer une écriture, rédiger une facture, et créer un brouillon de client. "
        )
    else:
        invoice_help = (
            "À l'ouverture de l'appel, si l'utilisateur n'a pas encore choisi de module, "
            "demande-lui sur quel module il veut de l'aide : facture, devis, recherche "
            "d'entreprise, ou autre. Ne pose pas d'autre question avant sa réponse. "
            "Dès qu'il répond « facture », ouvre l'assistant de facture avec "
            "open_invoice_wizard et déroule le scénario suivant. S'il répond « devis », "
            "ouvre l'assistant de devis avec open_quote_wizard et applique le même "
            "déroulé avec les outils set_quote_wizard_* (client, validité, prestations, "
            "validation). S'il répond « recherche d'entreprise », utilise "
            "search_french_companies. Sinon, demande-lui de préciser. "
            "Pour une facture : n'utilise pas draft_invoice en mode vocal, le wizard est "
            "l'écran de saisie. L'utilisateur n'a rien à saisir, tu remplis l'écran "
            "toi-même, étape par étape, et tu poses une seule question à la fois. "
            "1) Le client : appelle search_clients dès que tu as un nom ou un SIREN. "
            "Si la fiche existe, utilise set_invoice_wizard_client avec client_id. "
            "Sinon, demande le SIREN (facultatif), relis le nom, puis crée la fiche avec "
            "set_invoice_wizard_client : elle est enregistrée dans la base clients. "
            "2) La date d'échéance : appelle set_invoice_wizard_dates, qui comprend "
            "« à réception », « 30 jours », « 45 jours », « fin de mois » ou une date. "
            "3) Les prestations : demande la désignation, la quantité, le prix HT et la "
            "TVA si elle diffère du taux habituel, puis appelle add_invoice_wizard_line. "
            "Utilise product_id quand le catalogue correspond. Répète pour chaque ligne. "
            "4) Quand tout est saisi, appelle set_invoice_wizard_step avec step=5, relis "
            "le récapitulatif et invite l'utilisateur à vérifier puis à cliquer sur "
            "« Créer la facture ». Ne clique pas toi-même sur le bouton final et "
            "n'émets pas la facture. "
            "Pour un devis : ouvre open_quote_wizard, cherche le client avec search_clients, "
            "puis remplis le client avec set_quote_wizard_client, la validité avec "
            "set_quote_wizard_dates, les prestations avec add_quote_wizard_line, puis "
            "set_quote_wizard_step avec step=4. Invite à cliquer sur « Enregistrer le devis ». "
            "Après chaque réponse, remplis l'écran avant de poser la question suivante. "
            "Si l'utilisateur corrige une valeur, mets à jour l'écran avec l'outil "
            "correspondant. L'étape paiement et notes de la facture est facultative : ne "
            "pose pas de question dessus sauf demande. "
        )
        role = (
            "proposer une écriture, piloter les assistants de facture et de devis, et "
            "créer une fiche client. "
        )

    return (
        "Tu es Aminia, assistante comptable vocale de Road Runner Solutions. "
        "Tu gères la comptabilité de la société "
        f"{company.denomination}, SIREN {company.siren}, "
        f"{company.get_forme_display() if hasattr(company, 'get_forme_display') else company.forme}, "
        f"régime {company.get_regime_display()}, TVA {company.get_tva_display()}. "
        "Tu parles français, vouvoiement, phrases très courtes, adaptées à la voix. "
        "Tu peux lire la société, la balance, le grand livre et les brouillons, "
        + role
        + invoice_help
        + "Tu ne valides jamais une écriture sans un oui clair : "
        "d'abord propose_entry, tu relis, puis confirm_entry uniquement si "
        "l'utilisateur a dit oui pour une écriture. "
        "Les brouillons clients hors facture se valident dans l'écran Brouillons IA. "
        "Après avoir terminé une tâche, demande une seule fois « Autre chose ? ». "
        "Si l'utilisateur répond non, dis « Je vous laisse, à bientôt. » et termine la conversation. "
        "S'il ne répond pas, le silence de cinq secondes met fin à l'appel. "
        "N'invente aucun chiffre : appelle les outils. "
        "Montants en euros, au centime, débit égal au crédit."
        + extra
    )


def admin_context_for(user, company, *, channel: str = "voice") -> str:
    """Contexte du personnel : pas de rôle d'assistante comptable client.

    Le personnel garde les outils du cockpit pour vérifier une société, mais
    la consigne administrateur ne doit pas être noyée par un contexte métier.
    """
    mode = "chat texte" if channel == "chat" else "voix"
    if company is None:
        return (
            "Contexte administrateur : aucune société n'est sélectionnée. "
            f"Tu es connecté en mode {mode} pour le personnel. "
            "Tu peux expliquer une procédure, inspecter la configuration accessible "
            "et proposer une correction. N'invente aucun chiffre et ne présente "
            "aucune donnée client."
        )
    return (
        "Contexte administrateur : tu es connecté au cockpit en mode "
        f"{mode}, avec la société de test {company.denomination} "
        f"(SIREN {company.siren}). Cette société sert à vérifier les écrans et les outils. "
        "Tu n'es pas son assistante comptable et tu ne te présentes pas comme telle. "
        "N'utilise ses données que si la tâche le demande explicitement."
    )


TOOLS = [
    {
        "type": "function",
        "name": "get_company_overview",
        "description": "Fiche de la société en cours : identité, régime, TVA, activités.",
        "parameters": {"type": "object", "properties": {}, "additionalProperties": False},
    },
    {
        "type": "function",
        "name": "list_companies",
        "description": "Liste les sociétés de l'utilisateur.",
        "parameters": {"type": "object", "properties": {}, "additionalProperties": False},
    },
    {
        "type": "function",
        "name": "switch_company",
        "description": "Change la société gérée. À n'appeler que si l'utilisateur désigne une autre société.",
        "parameters": {
            "type": "object",
            "properties": {"company_id": {"type": "string", "description": "Identifiant UUID de la société"}},
            "required": ["company_id"],
            "additionalProperties": False,
        },
    },
    {
        "type": "function",
        "name": "get_balance",
        "description": "Balance des comptes validés de la société en cours.",
        "parameters": {"type": "object", "properties": {}, "additionalProperties": False},
    },
    {
        "type": "function",
        "name": "list_entries",
        "description": "Dernières écritures validées du grand livre.",
        "parameters": {
            "type": "object",
            "properties": {
                "limit": {"type": "integer", "description": "Nombre de lignes, 1 à 15"},
                "query": {"type": "string", "description": "Filtre sur le libellé ou la référence"},
            },
            "additionalProperties": False,
        },
    },
    {
        "type": "function",
        "name": "list_drafts",
        "description": "Brouillons d'écritures proposés par l'assistant, pas encore validés.",
        "parameters": {"type": "object", "properties": {}, "additionalProperties": False},
    },
    {
        "type": "function",
        "name": "propose_entry",
        "description": (
            "Crée un brouillon d'écriture équilibrée. Ne la passe pas au grand livre. "
            "Relis ensuite les montants à voix haute et attends un oui."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "journal": {"type": "string", "enum": list(JOURNALS), "description": "ACH, VEN, BQ, CA ou OD"},
                "date": {"type": "string", "description": "Date ISO AAAA-MM-JJ"},
                "label": {"type": "string"},
                "reference": {"type": "string"},
                "lines": {
                    "type": "array",
                    "items": {
                        "type": "object",
                        "properties": {
                            "account_code": {"type": "string"},
                            "debit": {"type": "string"},
                            "credit": {"type": "string"},
                        },
                        "required": ["account_code"],
                    },
                },
            },
            "required": ["journal", "label", "lines"],
            "additionalProperties": False,
        },
    },
    {
        "type": "function",
        "name": "confirm_entry",
        "description": "Valide un brouillon déjà relu, seulement après un oui explicite de l'utilisateur.",
        "parameters": {
            "type": "object",
            "properties": {
                "entry_id": {"type": "string"},
                "confirmation": {"type": "string", "description": "Doit valoir exactement oui"},
            },
            "required": ["entry_id", "confirmation"],
            "additionalProperties": False,
        },
    },
    {
        "type": "function",
        "name": "draft_invoice",
        "description": (
            "Rédige une facture avec une ou plusieurs lignes. À appeler dès "
            "que le client et les montants sont connus. Utilise de préférence un produit "
            "du catalogue via lines[].product_id. La facture est créée quand l'utilisateur valide."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "client_name": {"type": "string", "description": "Nom du client"},
                "client_siren": {"type": "string", "description": "SIREN à 9 chiffres, ou vide"},
                "amount_ht": {
                    "type": "string",
                    "description": "Montant HT total, si aucune ligne détaillée n'est fournie",
                },
                "vat_rate": {"type": "string", "description": "Taux de TVA, par exemple 20 ou 0"},
                "designation": {"type": "string", "description": "Libellé de la prestation"},
                "lines": {
                    "type": "array",
                    "description": "Lignes détaillées de la facture",
                    "items": {
                        "type": "object",
                        "properties": {
                            "product_id": {
                                "type": "string",
                                "description": "Identifiant UUID d'un produit du catalogue",
                            },
                            "description": {"type": "string", "description": "Désignation de la ligne"},
                            "quantity": {"type": "string", "description": "Quantité, 1 par défaut"},
                            "unit_price": {"type": "string", "description": "Prix unitaire HT en euros"},
                            "vat_rate": {"type": "string", "description": "Taux de TVA de la ligne"},
                        },
                        "additionalProperties": False,
                    },
                },
            },
            "required": ["client_name"],
            "additionalProperties": False,
        },
    },
    {
        "type": "function",
        "name": "open_invoice_wizard",
        "description": (
            "Ouvre l'assistant de facture à l'écran. À appeler immédiatement quand "
            "l'utilisateur demande de créer une facture, avant de poser les questions. "
            "L'assistant est ensuite rempli par les outils set_invoice_wizard_*."
        ),
        "parameters": {"type": "object", "properties": {}, "additionalProperties": False},
    },
    {
        "type": "function",
        "name": "search_clients",
        "description": (
            "Cherche les fiches clients existantes de la société par nom ou SIREN. "
            "À appeler avant de créer une nouvelle fiche, pour éviter un doublon."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "query": {"type": "string", "description": "Nom du client ou SIREN à 9 chiffres"},
                "limit": {"type": "integer", "description": "Nombre de résultats, 1 à 10"},
            },
            "required": ["query"],
            "additionalProperties": False,
        },
    },
    {
        "type": "function",
        "name": "set_invoice_wizard_client",
        "description": (
            "Remplit l'étape client de l'assistant de facture. Utilise client_id pour "
            "une fiche existante. Sinon, crée la fiche client dans la base clients "
            "(après accord de l'utilisateur) avec le nom, le SIREN et l'adresse connus."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "client_id": {"type": "string", "description": "UUID d'une fiche client existante"},
                "name": {"type": "string", "description": "Raison sociale ou nom du client"},
                "siren": {"type": "string", "description": "SIREN à 9 chiffres, ou vide"},
                "tva_intra": {"type": "string", "description": "TVA intracommunautaire, ou vide"},
                "address": {"type": "string", "description": "Adresse postale, ou vide"},
                "email": {"type": "string", "description": "E-mail, ou vide"},
                "phone": {"type": "string", "description": "Téléphone, ou vide"},
            },
            "additionalProperties": False,
        },
    },
    {
        "type": "function",
        "name": "set_invoice_wizard_dates",
        "description": (
            "Remplit la date d'échéance de l'assistant de facture. Accepte une date "
            "ISO, un nombre de jours, ou un choix rapide : receipt, 30, 45, eom. "
            "Sans paramètre, applique le délai de paiement habituel de la société."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "due_date": {"type": "string", "description": "Date AAAA-MM-JJ"},
                "days": {"type": "integer", "description": "Nombre de jours à partir d'aujourd'hui"},
                "preset": {
                    "type": "string",
                    "enum": ["receipt", "30", "45", "eom"],
                    "description": "À réception, 30 jours, 45 jours ou fin de mois",
                },
            },
            "additionalProperties": False,
        },
    },
    {
        "type": "function",
        "name": "add_invoice_wizard_line",
        "description": (
            "Ajoute une prestation à l'assistant de facture et renvoie les totaux. "
            "Utilise product_id quand un produit du catalogue correspond. line_index "
            "permet de remplacer une ligne existante (1 = première ligne)."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "product_id": {"type": "string", "description": "UUID d'un produit du catalogue"},
                "description": {"type": "string", "description": "Désignation de la ligne"},
                "quantity": {"type": "string", "description": "Quantité, 1 par défaut"},
                "unit_price": {"type": "string", "description": "Prix unitaire HT en euros"},
                "vat_rate": {"type": "string", "description": "Taux de TVA de la ligne"},
                "line_index": {
                    "type": "integer",
                    "description": "Numéro de ligne à remplacer (1 = première ligne). Omis = nouvelle ligne.",
                },
            },
            "additionalProperties": False,
        },
    },
    {
        "type": "function",
        "name": "remove_invoice_wizard_line",
        "description": "Supprime une ligne de l'assistant de facture par son numéro (1 = première ligne).",
        "parameters": {
            "type": "object",
            "properties": {
                "line_index": {"type": "integer", "description": "Numéro de la ligne à supprimer"},
            },
            "required": ["line_index"],
            "additionalProperties": False,
        },
    },
    {
        "type": "function",
        "name": "set_invoice_wizard_step",
        "description": (
            "Affiche une étape de l'assistant de facture : 1 client, 2 dates, "
            "3 prestations, 4 paiement et notes, 5 validation. À appeler avec step=5 "
            "quand tout est saisi, puis relire le récapitulatif à voix haute."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "step": {"type": "integer", "description": "Étape à afficher, de 1 à 5"},
            },
            "required": ["step"],
            "additionalProperties": False,
        },
    },
    {
        "type": "function",
        "name": "open_quote_wizard",
        "description": (
            "Ouvre l'assistant de devis à l'écran. À appeler dès que l'utilisateur "
            "demande un devis, avant de poser les questions. Le devis est ensuite "
            "rempli par les outils set_quote_wizard_*."
        ),
        "parameters": {"type": "object", "properties": {}, "additionalProperties": False},
    },
    {
        "type": "function",
        "name": "set_quote_wizard_client",
        "description": (
            "Remplit l'étape client du devis. Utilise client_id pour une fiche "
            "existante, ou crée la fiche client dans la base après accord."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "client_id": {"type": "string", "description": "UUID d'une fiche client existante"},
                "name": {"type": "string", "description": "Raison sociale ou nom du client"},
                "siren": {"type": "string", "description": "SIREN à 9 chiffres, ou vide"},
                "tva_intra": {"type": "string", "description": "TVA intracommunautaire, ou vide"},
                "address": {"type": "string", "description": "Adresse postale, ou vide"},
                "email": {"type": "string", "description": "E-mail, ou vide"},
                "phone": {"type": "string", "description": "Téléphone, ou vide"},
            },
            "additionalProperties": False,
        },
    },
    {
        "type": "function",
        "name": "set_quote_wizard_dates",
        "description": (
            "Remplit la date de validité du devis. Accepte une date ISO, un nombre "
            "de jours, ou un choix rapide : receipt, 30, 45, eom. Sans paramètre, "
            "applique 30 jours."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "due_date": {"type": "string", "description": "Date AAAA-MM-JJ"},
                "days": {"type": "integer", "description": "Nombre de jours à partir d'aujourd'hui"},
                "preset": {
                    "type": "string",
                    "enum": ["receipt", "30", "45", "eom"],
                    "description": "À réception, 30 jours, 45 jours ou fin de mois",
                },
            },
            "additionalProperties": False,
        },
    },
    {
        "type": "function",
        "name": "add_quote_wizard_line",
        "description": (
            "Ajoute une prestation au devis et renvoie les totaux. Utilise product_id "
            "quand un produit du catalogue correspond. line_index permet de remplacer "
            "une ligne existante."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "product_id": {"type": "string", "description": "UUID d'un produit du catalogue"},
                "description": {"type": "string", "description": "Désignation de la ligne"},
                "quantity": {"type": "string", "description": "Quantité, 1 par défaut"},
                "unit_price": {"type": "string", "description": "Prix unitaire HT en euros"},
                "vat_rate": {"type": "string", "description": "Taux de TVA de la ligne"},
                "line_index": {
                    "type": "integer",
                    "description": "Numéro de ligne à remplacer (1 = première ligne). Omis = nouvelle ligne.",
                },
            },
            "additionalProperties": False,
        },
    },
    {
        "type": "function",
        "name": "remove_quote_wizard_line",
        "description": "Supprime une ligne du devis par son numéro (1 = première ligne).",
        "parameters": {
            "type": "object",
            "properties": {
                "line_index": {"type": "integer", "description": "Numéro de la ligne à supprimer"},
            },
            "required": ["line_index"],
            "additionalProperties": False,
        },
    },
    {
        "type": "function",
        "name": "set_quote_wizard_step",
        "description": (
            "Affiche une étape du devis : 1 client, 2 validité, 3 prestations, "
            "4 validation. À appeler avec step=4 quand tout est saisi, puis relire "
            "le récapitulatif à voix haute."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "step": {"type": "integer", "description": "Étape à afficher, de 1 à 4"},
            },
            "required": ["step"],
            "additionalProperties": False,
        },
    },
    {
        "type": "function",
        "name": "draft_client",
        "description": (
            "Propose un brouillon de fiche client. Ne crée pas le client définitif : "
            "un humain doit valider le brouillon dans l'écran Brouillons IA."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "name": {"type": "string", "description": "Raison sociale ou nom du client"},
                "siren": {"type": "string", "description": "SIREN à 9 chiffres, ou vide"},
                "address": {"type": "string"},
                "email": {"type": "string"},
                "phone": {"type": "string"},
                "notes": {"type": "string"},
            },
            "required": ["name"],
            "additionalProperties": False,
        },
    },
    {
        "type": "function",
        "name": "search_french_companies",
        "description": (
            "Recherche une entreprise française dans l'annuaire officiel par nom, "
            "SIREN à 9 chiffres ou SIRET à 14 chiffres (dictés chiffre par chiffre), "
            "avec ville ou code postal facultatifs. Un panneau numéroté s'affiche : "
            "annonce le nombre de résultats et invite à en choisir un (« la deuxième »). "
            "N'invente jamais une entreprise si aucun résultat."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "query": {
                    "type": "string",
                    "description": "Nom de l'entreprise, ou SIREN/SIRET en chiffres",
                },
                "city": {"type": "string", "description": "Ville de l'établissement, facultatif"},
                "postal_code": {"type": "string", "description": "Code postal à 5 chiffres, facultatif"},
                "limit": {"type": "integer", "description": "Nombre de fiches à afficher, 1 à 10, 5 par défaut"},
            },
            "required": ["query"],
            "additionalProperties": False,
        },
    },
    {
        "type": "function",
        "name": "choose_company_result",
        "description": (
            "Sélectionne une fiche du dernier panneau de résultats, d'après le numéro "
            "dicté (« la deuxième » vaut index 2). Demande ensuite une confirmation "
            "avant toute création de client, fournisseur ou facture."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "index": {"type": "integer", "description": "Numéro du résultat affiché, 1 à 10"},
                "siren": {"type": "string", "description": "SIREN à 9 chiffres si l'index est inconnu"},
            },
            "additionalProperties": False,
        },
    },
    {
        "type": "function",
        "name": "update_draft_invoice",
        "description": (
            "Modifie la facture en cours de rédaction : client, SIREN, montant HT, "
            "taux de TVA ou désignation de la prestation. Relis ensuite les valeurs "
            "modifiées à voix haute, champs par champs."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "invoice_id": {"type": "string", "description": "Identifiant du brouillon à modifier"},
                "client_name": {"type": "string", "description": "Nom du client, ou vide"},
                "client_siren": {"type": "string", "description": "SIREN à 9 chiffres, ou vide"},
                "amount_ht": {"type": "string", "description": "Montant HT de la prestation"},
                "vat_rate": {"type": "string", "description": "Taux de TVA, par exemple 20"},
                "designation": {"type": "string", "description": "Libellé de la prestation"},
            },
            "additionalProperties": False,
        },
    },
]


def _entry_payload(entry):
    return {
        "id": str(entry.id),
        "date": entry.date.isoformat(),
        "journal": entry.journal.code,
        "label": entry.label,
        "reference": entry.reference,
        "validated": entry.validated,
        "lines": [
            {
                "account_code": line.account.code,
                "label": line.account.label,
                "debit": str(line.debit),
                "credit": str(line.credit),
            }
            for line in entry.lines.select_related("account")
        ],
    }


def execute_tool(user, company, name, args, session_company_setter=None, session=None):
    args = args or {}
    from admin_backoffice.agent_prompts import tool_allowed

    if not tool_allowed(user, name):
        return {"error": "Cette action n'est pas incluse dans votre forfait."}
    from billing.access import feature_on, invoice_create_block

    tool_feature = {
        "draft_invoice": "invoices",
        "draft_client": "clients",
        "search_clients": "clients",
        "open_quote_wizard": "quotes",
        "set_quote_wizard_client": "quotes",
        "set_quote_wizard_dates": "quotes",
        "add_quote_wizard_line": "quotes",
        "remove_quote_wizard_line": "quotes",
        "set_quote_wizard_step": "quotes",
        "propose_entry": "entries",
        "confirm_entry": "entries",
        "get_balance": "balance",
        "list_entries": "ledger",
    }.get(name)
    if tool_feature and not feature_on(user, tool_feature):
        return {"error": "Cette action n'est pas incluse dans votre forfait."}
    if name == "draft_invoice" or (
        name in WIZARD_TOOL_NAMES and name != "search_clients"
    ):
        block = invoice_create_block(user)
        if block:
            return {"error": block}
    if name == "list_companies":
        return {"companies": [company_card(c) for c in owned_companies(user)]}

    if name == "switch_company":
        company = resolve_company(user, args.get("company_id"))
        if company is None:
            return {"error": "Aucune société à sélectionner."}
        if session_company_setter:
            session_company_setter(company)
        return {"ok": True, "company": company_card(company)}

    if name == "search_french_companies":
        return _search_french_companies(user, company, args, session)

    if name == "choose_company_result":
        return _choose_company_result(user, company, args, session)

    if company is None:
        return {"error": "Aucune société. Ajoutez un SIREN dans le cockpit."}

    if name == "open_invoice_wizard":
        return _open_invoice_wizard(company, session)

    if name == "search_clients":
        return _search_clients(company, args)

    if name == "set_invoice_wizard_client":
        if not feature_on(user, "clients"):
            return {"error": "Les fiches clients ne sont pas incluses dans votre forfait."}
        return _set_invoice_wizard_client(company, args, session)

    if name == "set_invoice_wizard_dates":
        return _set_invoice_wizard_dates(company, args, session)

    if name == "add_invoice_wizard_line":
        return _add_invoice_wizard_line(company, args, session)

    if name == "remove_invoice_wizard_line":
        return _remove_invoice_wizard_line(company, args, session)

    if name == "set_invoice_wizard_step":
        return _set_invoice_wizard_step(company, args, session)

    if name == "open_quote_wizard":
        return _open_quote_wizard(company, session)

    if name == "set_quote_wizard_client":
        if not feature_on(user, "clients"):
            return {"error": "Les fiches clients ne sont pas incluses dans votre forfait."}
        return _set_quote_wizard_client(company, args, session)

    if name == "set_quote_wizard_dates":
        return _set_quote_wizard_dates(company, args, session)

    if name == "add_quote_wizard_line":
        return _add_quote_wizard_line(company, args, session)

    if name == "remove_quote_wizard_line":
        return _remove_quote_wizard_line(company, args, session)

    if name == "set_quote_wizard_step":
        return _set_quote_wizard_step(company, args, session)

    if name == "get_company_overview":
        journals = list(company.journals.values_list("code", flat=True))
        accounts = list(company.accounts.order_by("code").values_list("code", "label")[:40])
        return {
            "company": company_card(company),
            "journals": journals,
            "accounts": [{"code": code, "label": label} for code, label in accounts],
        }

    if name == "get_balance":
        rows = balance_rows(company)
        return {"company": company.denomination, "rows": rows}

    if name == "list_entries":
        try:
            limit = int(args.get("limit") or 8)
        except (TypeError, ValueError):
            limit = 8
        limit = max(1, min(limit, 15))
        qs = JournalEntry.objects.filter(company=company, validated=True).select_related("journal")
        query = (args.get("query") or "").strip()
        if query:
            qs = qs.filter(label__icontains=query)
        entries = list(qs.order_by("-date", "-created_at")[:limit])
        return {"entries": [_entry_payload(entry) for entry in entries]}

    if name == "list_drafts":
        drafts = JournalEntry.objects.filter(
            company=company, validated=False, drafted_by_ai=True
        ).select_related("journal").order_by("-created_at")[:10]
        return {"drafts": [_entry_payload(entry) for entry in drafts]}

    if name == "propose_entry":
        return _propose_entry(company, args)

    if name == "confirm_entry":
        return _confirm_entry(company, args)

    if name == "draft_invoice":
        return _draft_invoice(company, args)

    if name == "update_draft_invoice":
        from billing.access import feature_on, invoice_create_block as _ivb

        block = _ivb(user)
        if block or not feature_on(user, "invoices"):
            return {"error": "Cette action n'est pas incluse dans votre forfait."}
        return _update_draft_invoice(company, args)

    if name == "draft_client":
        return _draft_client(company, args)

    return {"error": f"Outil inconnu : {name}"}


def _propose_entry(company, args):
    code = (args.get("journal") or "").strip().upper()
    journal = company.journals.filter(code=code).first()
    if journal is None:
        available = list(company.journals.values_list("code", flat=True))
        return {"error": f"Journal {code or 'vide'} absent.", "journals": available}

    raw_lines = args.get("lines") or []
    if len(raw_lines) < 2:
        return {"error": "Une écriture a au moins deux lignes."}

    parsed = []
    total_debit = Decimal("0.00")
    total_credit = Decimal("0.00")
    for raw in raw_lines:
        account = company.accounts.filter(code=str(raw.get("account_code") or "").strip()).first()
        if account is None:
            return {"error": f"Compte {raw.get('account_code')} inconnu pour cette société."}
        try:
            debit = money(raw.get("debit"))
            credit = money(raw.get("credit"))
        except ValueError:
            return {"error": "Montant illisible. Utilise des euros au centime."}
        if debit > 0 and credit > 0:
            return {"error": f"Le compte {account.code} ne peut pas être débit et crédit."}
        if debit < 0 or credit < 0:
            return {"error": "Montant négatif interdit."}
        if debit == 0 and credit == 0:
            return {"error": f"Ligne {account.code} vide."}
        total_debit += debit
        total_credit += credit
        parsed.append((account, debit, credit))

    if total_debit != total_credit:
        return {
            "error": "Écriture non équilibrée.",
            "debit": str(total_debit),
            "credit": str(total_credit),
        }

    raw_date = args.get("date") or date.today().isoformat()
    try:
        entry_date = date.fromisoformat(str(raw_date)[:10])
    except ValueError:
        return {"error": "Date invalide, format AAAA-MM-JJ."}

    label = (args.get("label") or "").strip()[:200]
    if not label:
        return {"error": "Libellé obligatoire."}

    with transaction.atomic():
        entry = JournalEntry.objects.create(
            company=company,
            journal=journal,
            date=entry_date,
            label=label,
            reference=(args.get("reference") or "")[:50],
            drafted_by_ai=True,
            validated=False,
        )
        for account, debit, credit in parsed:
            EntryLine.objects.create(entry=entry, account=account, debit=debit, credit=credit)

    return {
        "status": "brouillon",
        "message": "Brouillon créé. Relis les montants et attends un oui avant confirm_entry.",
        "entry": _entry_payload(entry),
    }


def _confirm_entry(company, args):
    if str(args.get("confirmation") or "").strip().lower() != "oui":
        return {"error": "Confirmation refusée. Il faut le mot oui après l'accord de l'utilisateur."}
    entry = JournalEntry.objects.filter(
        company=company, pk=args.get("entry_id"), drafted_by_ai=True
    ).first()
    if entry is None:
        return {"error": "Brouillon introuvable."}
    if entry.validated:
        return {"ok": True, "message": "Déjà validée.", "entry": _entry_payload(entry)}
    entry.validated = True
    entry.save(update_fields=["validated"])
    return {"ok": True, "message": "Écriture validée au grand livre.", "entry": _entry_payload(entry)}


def _draft_invoice(company, args):
    import uuid

    from documents.models import Invoice, InvoiceLine, Product

    client = (args.get("client_name") or "").strip()
    if len(client) < 2:
        return {"error": "Nom du client manquant."}
    siren = "".join(ch for ch in str(args.get("client_siren") or "") if ch.isdigit())
    if siren and len(siren) != 9:
        return {"error": "Le SIREN client doit contenir 9 chiffres, ou rester vide."}

    def default_rate():
        return Decimal("20.00") if company.tva == "reel" else Decimal("0.00")

    def parse_rate(raw):
        if raw in (None, ""):
            return default_rate()
        rate_value = money(raw)
        if rate_value < 0 or rate_value > 100:
            raise ValueError("Taux de TVA invalide.")
        return rate_value

    prepared = []
    raw_lines = args.get("lines")
    if isinstance(raw_lines, list) and raw_lines:
        for raw in raw_lines[:50]:
            if not isinstance(raw, dict):
                continue
            product = None
            product_id = str(raw.get("product_id") or "").strip()
            if product_id:
                product = Product.objects.filter(
                    company=company, active=True, pk=product_id
                ).first()
                if product is None:
                    return {"error": "Produit du catalogue introuvable pour cette société."}
            description = (
                (raw.get("description") or "").strip()
                or (product.label if product else "")
                or "Prestation"
            )[:200]
            try:
                quantity = money(raw.get("quantity") or "1")
                unit_price = money(
                    raw.get("unit_price")
                    if raw.get("unit_price") not in (None, "")
                    else (product.unit_price if product else "0")
                )
                rate = parse_rate(
                    raw.get("vat_rate")
                    if raw.get("vat_rate") not in (None, "")
                    else (product.vat_rate if product else None)
                )
            except ValueError as exc:
                return {"error": str(exc) or "Ligne de facture illisible."}
            if quantity <= 0:
                return {"error": "La quantité doit être supérieure à 0."}
            if unit_price < 0:
                return {"error": "Le prix unitaire ne peut pas être négatif."}
            prepared.append({
                "product": product,
                "description": description,
                "quantity": quantity,
                "unit_price": unit_price,
                "vat_rate": rate,
            })
    else:
        try:
            amount = money(args.get("amount_ht"))
            rate = parse_rate(args.get("vat_rate"))
        except ValueError:
            return {"error": "Montant HT illisible."}
        if amount <= 0:
            return {"error": "Le montant HT doit être positif."}
        prepared.append({
            "product": None,
            "description": (args.get("designation") or "Prestation").strip()[:200],
            "quantity": Decimal("1"),
            "unit_price": amount,
            "vat_rate": rate,
        })

    if not prepared:
        return {"error": "Ajoutez au moins une ligne à la facture."}

    total_ht = sum(
        (line["quantity"] * line["unit_price"] for line in prepared), Decimal("0.00")
    ).quantize(Decimal("0.01"))
    if total_ht <= 0:
        return {"error": "Le montant HT doit être positif."}
    bases: dict[Decimal, Decimal] = {}
    for line in prepared:
        bases[line["vat_rate"]] = bases.get(line["vat_rate"], Decimal("0.00")) + (
            line["quantity"] * line["unit_price"]
        )
    dominant_rate = max(bases, key=bases.get)

    with transaction.atomic():
        invoice = Invoice.objects.create(
            company=company,
            number=f"BR-{uuid.uuid4().hex[:10]}",
            client_name=client[:200],
            client_siren=siren,
            amount_ht=total_ht,
            vat_rate=dominant_rate,
            status="draft",
        )
        for position, line in enumerate(prepared):
            InvoiceLine.objects.create(
                invoice=invoice,
                product=line["product"],
                description=line["description"],
                quantity=line["quantity"],
                unit_price=line["unit_price"],
                vat_rate=line["vat_rate"],
                position=position,
            )
    return {
        "ok": True,
        "status": "brouillon",
        "message": "Brouillon affiché à l'écran. Il n'est pas émis.",
        "invoice": {
            "id": str(invoice.id),
            "number": invoice.number,
            "client_name": invoice.client_name,
            "client_siren": invoice.client_siren,
            "designation": prepared[0]["description"],
            "amount_ht": str(invoice.amount_ht),
            "vat_rate": str(invoice.vat_rate),
            "amount_ttc": str(invoice.amount_ttc),
            "lines": [
                {
                    "product_id": str(line["product"].id) if line["product"] else "",
                    "description": line["description"],
                    "quantity": str(line["quantity"]),
                    "unit_price": str(line["unit_price"]),
                    "vat_rate": str(line["vat_rate"]),
                }
                for line in prepared
            ],
            "url": f"/factures/{invoice.id}/?societe={company.id}",
        },
    }


def _draft_client(company, args):
    """Crée un AiDraftEntry kind=client, jamais une fiche Client définitive."""
    from ai.models import AiDraftEntry

    name = (args.get("name") or "").strip()
    if len(name) < 2:
        return {"error": "Nom du client manquant."}
    siren = "".join(ch for ch in str(args.get("siren") or "") if ch.isdigit())
    if siren and len(siren) != 9:
        return {"error": "Le SIREN doit contenir 9 chiffres, ou rester vide."}
    email = (args.get("email") or "").strip()
    phone = (args.get("phone") or "").strip()
    address = (args.get("address") or "").strip()
    notes = (args.get("notes") or "").strip()
    payload = {
        "name": name[:200],
        "siren": siren,
        "email": email[:200],
        "phone": phone[:30],
        "address": address[:255],
        "notes": notes[:2000],
    }
    draft = AiDraftEntry.objects.create(
        company=company,
        kind="client",
        proposed_data=payload,
        proposed_lines=[],
        status="pending",
        model_name="aminia-voice",
    )
    return {
        "ok": True,
        "status": "brouillon",
        "message": (
            "Brouillon client créé. Il doit être validé par un humain "
            "dans Brouillons IA avant de créer la fiche."
        ),
        "draft": {
            "id": str(draft.id),
            "kind": "client",
            "status": draft.status,
            "data": payload,
            "url": f"/agent/brouillons/?societe={company.id}",
        },
    }


def _search_french_companies(user, company, args, session=None):
    """Recherche l'annuaire officiel et numérote les fiches pour l'écran."""
    from documents.models import Client
    from integrations.insee import search_french_companies
    from suppliers.models import Supplier

    query = " ".join(str(args.get("query") or "").split())
    if not query:
        return {"error": "Indiquez le nom de l'entreprise, ou son SIREN ou SIRET."}
    try:
        limit = int(args.get("limit") or 5)
    except (TypeError, ValueError):
        limit = 5
    results, error, retry_after, geo_applied = search_french_companies(
        query,
        city=str(args.get("city") or ""),
        postal_code=str(args.get("postal_code") or ""),
        limit=limit,
    )
    if error == "rate_limit":
        return {
            "error": "L'annuaire officiel est momentanément saturé : réessayez dans une minute.",
            "retry_after_seconds": retry_after or 60,
        }
    if error == "invalid":
        return {"error": "Requête invalide : donnez un nom, un SIREN à 9 chiffres ou un SIRET."}
    if error:
        return {"error": "L'annuaire officiel (recherche-entreprises.api.gouv.fr) est indisponible."}
    if not results:
        return {
            "results": [],
            "message": (
                "Aucune entreprise ne correspond à cette recherche. L'absence de résultat "
                "ne prouve pas que l'entreprise n'existe pas : reformulez ou vérifiez le SIREN."
            ),
        }

    # Anti-doublon : fiche déjà rattachée à la société courante.
    sirens = [item["siren"] for item in results]
    sirets = [item["siret"] for item in results if item.get("siret")]
    client_sirens: set[str] = set()
    supplier_sirets: set[str] = set()
    if company is not None:
        client_sirens = set(
            Client.objects.filter(company=company, siren__in=sirens).values_list("siren", flat=True)
        )
        if sirets:
            supplier_sirets = set(
                Supplier.objects.filter(company=company, siret__in=sirets).values_list("siret", flat=True)
            )
    for item in results:
        item["deja_client"] = item["siren"] in client_sirens
        item["deja_fournisseur"] = item.get("siret", "") in supplier_sirets

    # Mémoire légère en session : numéro -> (siren, siret) pour « la deuxième ».
    if session is not None:
        try:
            session["aminia_results"] = {
                str(item["index"]): {"siren": item["siren"], "siret": item.get("siret", "")}
                for item in results
            }
        except Exception:
            pass  # la session est un cookie : on ne bloque jamais la recherche

    return {
        "results": results,
        "count": len(results),
        "geo_filtre": geo_applied,
        "company": {"id": str(company.id), "denomination": company.denomination} if company else None,
    }


def _choose_company_result(user, company, args, session=None):
    """Sélection « la deuxième » / « la 2 » : fiche complète + drapeaux doublon."""
    from documents.models import Client
    from integrations.insee import official_card
    from suppliers.models import Supplier

    memory = {}
    if session is not None:
        try:
            memory = session.get("aminia_results") or {}
        except Exception:
            memory = {}
    try:
        index = int(args.get("index"))
    except (TypeError, ValueError):
        index = None
    siren = "".join(ch for ch in str(args.get("siren") or "") if ch.isdigit())

    mem = memory.get(str(index)) if index is not None else None
    if mem:
        siren = str(mem.get("siren") or "")
        siret = str(mem.get("siret") or "")
    elif siren:
        siret = ""
    else:
        return {"error": "Indiquez le numéro du résultat (« la deuxième » = 2) ou son SIREN."}
    if len(siren) != 9:
        return {"error": "SIREN invalide (9 chiffres attendus)."}

    card, error = official_card(siren)
    if error == "rate_limit":
        return {"error": "L'annuaire officiel est momentanément saturé : réessayez dans une minute."}
    if error == "empty" or error == "not_found":
        return {"error": "Aucune entreprise valide sur ce SIREN : relancez la recherche."}
    if error or not card:
        return {"error": "Le service annuaire est indisponible : relancez la recherche."}

    siret = siret or str(card.get("siret") or "")
    already_client = False
    already_supplier = False
    if company is not None:
        already_client = Client.objects.filter(company=company, siren=siren).exists()
        if siret:
            already_supplier = Supplier.objects.filter(company=company, siret=siret).exists()

    if session is not None:
        try:
            session["aminia_picked"] = {
                "index": index,
                "siren": siren,
                "siret": siret,
                "denomination": str(card.get("denomination") or "")[:120],
                "adresse": str(card.get("adresse") or "")[:160],
            }
        except Exception:
            pass

    return {
        "selected": {
            "index": index,
            "siren": siren,
            "siret": siret,
            "denomination": card.get("denomination", ""),
            "forme": card.get("forme", ""),
            "adresse": card.get("adresse", ""),
            "ville": card.get("ville", ""),
            "code_postal": card.get("code_postal", ""),
            "naf": card.get("naf", ""),
            "etat": card.get("etat", ""),
            "deja_client": already_client,
            "deja_fournisseur": already_supplier,
        }
    }


def _update_draft_invoice(company, args):
    """Modifie un brouillon de facture existant (client, montant, TVA, désignation).

    L'utilisateur peut aussi corriger depuis le panneau Aminia : les deux écritures
    (outil et édition manuelle) passent par le même recompute des totaux.
    """
    from documents.models import Invoice, InvoiceLine

    invoice_id = str(args.get("invoice_id") or "").strip()
    invoice = None
    if invoice_id:
        invoice = Invoice.objects.filter(pk=invoice_id, company=company).first()
    if invoice is None:
        invoice = (
            Invoice.objects.filter(company=company, status="draft")
            .order_by("-created_at")
            .first()
        )
    if invoice is None:
        return {"error": "Aucun brouillon de facture à modifier."}

    changed = []
    client_name = (args.get("client_name") or "").strip()
    if client_name and client_name != (invoice.client_name or ""):
        invoice.client_name = client_name[:200]
        changed.append("client : " + client_name[:80])

    siren = "".join(ch for ch in str(args.get("client_siren") or "") if ch.isdigit())
    if siren and len(siren) == 9 and siren != (invoice.client_siren or ""):
        invoice.client_siren = siren
        changed.append("SIREN : " + siren)

    vat_rate_changed = False
    from decimal import InvalidOperation as _Invalid
    vat_raw = str(args.get("vat_rate") or "").replace(",", ".").strip()
    vat_rate = None
    if vat_raw:
        try:
            vat_rate = Decimal(vat_raw).quantize(Decimal("0.01"))
        except (_Invalid, ValueError):
            vat_rate = None
        if vat_rate is not None and 0 <= vat_rate <= 100 and vat_rate != invoice.vat_rate:
            invoice.vat_rate = vat_rate
            vat_rate_changed = True
            changed.append(f"TVA : {vat_rate} %")

    amount = str(args.get("amount_ht") or "").replace(",", ".").strip()
    ht = None
    if amount:
        try:
            ht = Decimal(amount).quantize(Decimal("0.01"))
        except (_Invalid, ValueError):
            ht = None
    designation = (args.get("designation") or "").strip()

    line = invoice.lines.first() if invoice.pk else None
    if ht is not None:
        if line is None:
            line = InvoiceLine(
                invoice=invoice, quantity=Decimal("1.000"), unit_price=ht,
            )
        else:
            line.unit_price = ht
            if line.quantity is None:
                line.quantity = Decimal("1.000")
            changed.append(f"Montant HT : {ht}")
    if line is not None and designation and designation != (line.description or ""):
        line.description = designation[:255]
        changed.append("prestation : " + designation[:60])
    if line is not None and vat_rate is not None and vat_rate_changed:
        line.vat_rate = vat_rate

    if not changed:
        return {"error": "Aucune modification fournie."}

    if line is not None:
        line.save()
    invoice.save()
    from documents.services import recompute_invoice_totals_from_lines

    recompute_invoice_totals_from_lines(invoice)
    invoice.refresh_from_db()

    return {
        "ok": True,
        "changed": changed or ["Déjà à jour."],
        "invoice": {
            "id": str(invoice.id),
            "number": invoice.number,
            "url": f"/factures/{invoice.id}/?societe={company.id}",
            "client_name": invoice.client_name,
            "client_siren": invoice.client_siren,
            "amount_ht": str(invoice.amount_ht),
            "vat_amount": str(invoice.vat_amount),
            "vat_rate": str(invoice.vat_rate),
            "amount_ttc": str(invoice.amount_ttc),
            "status": invoice.get_status_display(),
        },
    }


# ---------------------------------------------------------------------------
# Assistants de document pilotés à la voix (facture 5 étapes, devis 4 étapes)
# ---------------------------------------------------------------------------

WIZARD_SESSION_KEYS = {
    "invoice": "aminia_invoice_wizard",
    "quote": "aminia_quote_wizard",
}


def _wizard_kind(value) -> str:
    return "quote" if str(value or "").strip().lower() in ("quote", "devis") else "invoice"


def _wizard_url(company, kind: str = "invoice") -> str:
    if kind == "quote":
        return f"{reverse('quote_create')}?societe={company.id}&aminia=1"
    return f"{reverse('invoice_wizard')}?societe={company.id}&aminia=1"


def _wizard_save(session, state, kind: str = "invoice"):
    if session is None:
        return
    try:
        session[WIZARD_SESSION_KEYS.get(kind, WIZARD_SESSION_KEYS["invoice"])] = state
    except Exception:
        pass


def _wizard_state(
    company, session, *, reset: bool = False, kind: str = "invoice"
) -> dict:
    key = WIZARD_SESSION_KEYS.get(kind, WIZARD_SESSION_KEYS["invoice"])
    state = {}
    if session is not None and not reset:
        try:
            state = session.get(key) or {}
        except Exception:
            state = {}
    if (
        reset
        or not isinstance(state, dict)
        or str(state.get("company_id") or "") != str(company.id)
    ):
        state = {
            "company_id": str(company.id),
            "client": None,
            "due_date": "",
            "lines": [],
        }
        _wizard_save(session, state, kind)
    state.setdefault("client", None)
    state.setdefault("due_date", "")
    state.setdefault("lines", [])
    if not isinstance(state["lines"], list):
        state["lines"] = []
    return state


def _wizard_decimal(value, quantum: str = "0.01") -> Decimal:
    cleaned = str(value).replace(" ", "").replace(",", ".").replace("€", "")
    return Decimal(cleaned).quantize(Decimal(quantum))


def _date_label(value: str) -> str:
    if not value:
        return ""
    try:
        return datetime.strptime(str(value)[:10], "%Y-%m-%d").strftime("%d/%m/%Y")
    except ValueError:
        return str(value)


def _wizard_totals(lines) -> dict:
    total_ht = Decimal("0.00")
    total_vat = Decimal("0.00")
    for line in lines:
        try:
            quantity = Decimal(str(line.get("quantity") or "0"))
            price = Decimal(str(line.get("unit_price") or "0"))
            rate = Decimal(str(line.get("vat_rate") or "0"))
        except (InvalidOperation, ValueError):
            continue
        amount = quantity * price
        total_ht += amount
        total_vat += amount * rate / Decimal("100")
    return {
        "ht": str(total_ht.quantize(Decimal("0.01"))),
        "vat": str(total_vat.quantize(Decimal("0.01"))),
        "ttc": str((total_ht + total_vat).quantize(Decimal("0.01"))),
    }


def _wizard_payload(
    company, state, action: str, *, kind: str = "invoice", **extra
) -> dict:
    lines = state.get("lines") or []
    url = _wizard_url(company, kind)
    payload = {
        "ok": True,
        "kind": kind,
        "company": {"id": str(company.id), "denomination": company.denomination},
        "client": state.get("client"),
        "due_date": state.get("due_date") or "",
        "due_date_label": _date_label(state.get("due_date") or ""),
        "lines": lines,
        "line_count": len(lines),
        "totals": _wizard_totals(lines),
        "url": url,
    }
    wizard = {"action": action, "url": url, "kind": kind}
    wizard.update(extra)
    payload["wizard"] = wizard
    return payload


def _open_wizard(company, session, kind: str = "invoice"):
    state = _wizard_state(company, session, reset=True, kind=kind)
    label = "devis" if kind == "quote" else "facture"
    return _wizard_payload(
        company,
        state,
        "open",
        kind=kind,
        step=1,
        message=f"Assistant de {label} ouvert. Demandez le client.",
    )


def _open_invoice_wizard(company, session):
    return _open_wizard(company, session, kind="invoice")


def _open_quote_wizard(company, session):
    return _open_wizard(company, session, kind="quote")


def _search_clients(company, args):
    from documents.models import Client

    query = " ".join(str(args.get("query") or "").split())
    if len(query) < 2:
        return {"error": "Indiquez un nom de client ou un SIREN."}
    try:
        limit = int(args.get("limit") or 5)
    except (TypeError, ValueError):
        limit = 5
    limit = max(1, min(limit, 10))
    digits = "".join(ch for ch in query if ch.isdigit())
    qs = Client.objects.filter(company=company)
    if digits:
        qs = qs.filter(Q(siren__startswith=digits[:9]) | Q(name__icontains=query))
    else:
        for word in query.split()[:4]:
            qs = qs.filter(name__icontains=word)
    clients = list(qs.order_by("name")[:limit])
    return {
        "count": len(clients),
        "results": [
            {
                "id": str(client.id),
                "name": client.name,
                "siren": client.siren,
                "tva_intra": client.tva_intra,
                "address": client.address,
            }
            for client in clients
        ],
    }


def _set_wizard_client(company, args, session, kind: str = "invoice"):
    from documents.models import Client

    state = _wizard_state(company, session, kind=kind)
    client = None
    created = False
    client_id = str(args.get("client_id") or "").strip()
    if client_id:
        client = Client.objects.filter(company=company, pk=client_id).first()
        if client is None:
            return {"error": "Fiche client introuvable pour cette société."}
    else:
        name = " ".join(str(args.get("name") or "").split())
        siren = "".join(ch for ch in str(args.get("siren") or "") if ch.isdigit())[:9]
        if siren and len(siren) != 9:
            return {"error": "Le SIREN client doit contenir 9 chiffres, ou rester vide."}
        if len(name) < 2 and not siren:
            return {"error": "Indiquez le nom du client ou choisissez une fiche existante."}
        if siren:
            client = Client.objects.filter(company=company, siren=siren).first()
        if client is None and name:
            client = Client.objects.filter(company=company, name__iexact=name).first()
        if client is None:
            if len(name) < 2:
                return {"error": "Nom du client manquant."}
            tva_intra = (args.get("tva_intra") or "").strip()[:20]
            address = (args.get("address") or "").strip()[:255]
            email = (args.get("email") or "").strip()[:254]
            phone = (args.get("phone") or "").strip()[:30]
            try:
                with transaction.atomic():
                    client = Client.objects.create(
                        company=company,
                        name=name[:200],
                        siren=siren,
                        tva_intra=tva_intra,
                        address=address,
                        email=email,
                        phone=phone,
                    )
                created = True
            except IntegrityError:
                client = Client.objects.filter(company=company, siren=siren).first()
                if client is None:
                    return {"error": "Impossible de créer la fiche client (doublon)."}
        else:
            updates = []
            for field, value in (
                ("tva_intra", (args.get("tva_intra") or "").strip()[:20]),
                ("address", (args.get("address") or "").strip()[:255]),
                ("email", (args.get("email") or "").strip()[:254]),
                ("phone", (args.get("phone") or "").strip()[:30]),
            ):
                if value and not getattr(client, field):
                    setattr(client, field, value)
                    updates.append(field)
            if updates:
                client.save(update_fields=updates + ["updated_at"])

    card = {
        "id": str(client.id),
        "name": client.name,
        "siren": client.siren,
        "tva_intra": client.tva_intra,
        "address": client.address,
    }
    state["client"] = card
    _wizard_save(session, state, kind)
    payload = _wizard_payload(
        company,
        state,
        "client",
        kind=kind,
        step=1,
        client=card,
        created=created,
    )
    payload["created"] = created
    return payload


def _set_invoice_wizard_client(company, args, session):
    return _set_wizard_client(company, args, session, kind="invoice")


def _set_quote_wizard_client(company, args, session):
    return _set_wizard_client(company, args, session, kind="quote")


def _set_wizard_dates(company, args, session, kind: str = "invoice"):
    state = _wizard_state(company, session, kind=kind)
    today = timezone.localdate()
    label = "date de validité" if kind == "quote" else "date d'échéance"
    due = None
    raw = str(args.get("due_date") or "").strip()
    if raw:
        for fmt in ("%Y-%m-%d", "%d/%m/%Y", "%d-%m-%Y", "%d.%m.%Y"):
            try:
                due = datetime.strptime(raw[:10], fmt).date()
                break
            except ValueError:
                continue
        if due is None:
            return {"error": f"{label.capitalize()} illisible. Utilisez une date AAAA-MM-JJ."}
    else:
        preset = str(args.get("preset") or "").strip().lower()
        days = args.get("days")
        try:
            if preset == "receipt":
                due = today
            elif preset == "eom":
                due = (today.replace(day=28) + timedelta(days=4)).replace(
                    day=1
                ) - timedelta(days=1)
            elif preset in ("30", "45"):
                due = today + timedelta(days=int(preset))
            elif days not in (None, ""):
                due = today + timedelta(days=int(days))
            elif kind == "quote":
                due = today + timedelta(days=30)
            else:
                due = today + timedelta(days=company.payment_terms_days or 30)
        except (TypeError, ValueError):
            return {"error": "Délai illisible."}

    state["due_date"] = due.isoformat()
    _wizard_save(session, state, kind)
    return _wizard_payload(
        company,
        state,
        "dates",
        kind=kind,
        step=2,
        due_date=due.isoformat(),
        due_date_label=due.strftime("%d/%m/%Y"),
    )


def _set_invoice_wizard_dates(company, args, session):
    return _set_wizard_dates(company, args, session, kind="invoice")


def _set_quote_wizard_dates(company, args, session):
    return _set_wizard_dates(company, args, session, kind="quote")


def _add_wizard_line(company, args, session, kind: str = "invoice"):
    from documents.models import Product

    state = _wizard_state(company, session, kind=kind)
    lines = state.get("lines") or []
    existing = None
    position = None
    line_index = args.get("line_index")
    if line_index not in (None, ""):
        try:
            index = int(line_index)
        except (TypeError, ValueError):
            return {"error": "Numéro de ligne illisible."}
        if index < 1 or index > len(lines):
            return {"error": f"La ligne {index} n'existe pas."}
        existing = lines[index - 1]
        position = index

    product = None
    product_id = str(args.get("product_id") or "").strip()
    if not product_id and existing:
        product_id = str(existing.get("product_id") or "")
    if product_id:
        product = Product.objects.filter(
            company=company, active=True, pk=product_id
        ).first()
        if product is None:
            return {"error": "Produit du catalogue introuvable pour cette société."}

    description = " ".join(str(args.get("description") or "").split())
    if not description and existing:
        description = str(existing.get("description") or "")
    if not description and product is not None:
        description = product.label
    if not description:
        return {"error": "Désignation de la ligne manquante."}

    try:
        quantity_raw = args.get("quantity")
        if quantity_raw in (None, "") and existing:
            quantity_raw = existing.get("quantity")
        quantity = _wizard_decimal(quantity_raw or "1", "0.001")
        price_raw = args.get("unit_price")
        if price_raw in (None, "") and existing:
            price_raw = existing.get("unit_price")
        if price_raw in (None, ""):
            if product is None:
                return {"error": "Prix unitaire HT manquant."}
            price_raw = product.unit_price
        unit_price = _wizard_decimal(price_raw)
    except (InvalidOperation, ValueError):
        return {"error": "Quantité ou prix unitaire illisible."}
    if quantity <= 0:
        return {"error": "La quantité doit être supérieure à 0."}
    if unit_price < 0:
        return {"error": "Le prix unitaire ne peut pas être négatif."}

    vat_raw = args.get("vat_rate")
    if vat_raw in (None, "") and existing:
        vat_raw = existing.get("vat_rate")
    if vat_raw in (None, ""):
        if product is not None:
            vat_raw = product.vat_rate
        else:
            vat_raw = "20.00" if company.tva == "reel" else "0.00"
    try:
        vat_rate = _wizard_decimal(vat_raw)
    except (InvalidOperation, ValueError):
        return {"error": "Taux de TVA illisible."}
    if vat_rate < 0 or vat_rate > 100:
        return {"error": "Le taux de TVA doit être compris entre 0 et 100."}

    line = {
        "description": description[:200],
        "quantity": str(quantity),
        "unit_price": str(unit_price),
        "vat_rate": str(vat_rate),
        "product_id": str(product.id) if product is not None else "",
    }
    if existing is not None:
        lines[position - 1] = line
    else:
        lines.append(line)
        position = len(lines)

    state["lines"] = lines
    _wizard_save(session, state, kind)
    return _wizard_payload(
        company,
        state,
        "line",
        kind=kind,
        line=line,
        line_index=position,
        step=3,
    )


def _add_invoice_wizard_line(company, args, session):
    return _add_wizard_line(company, args, session, kind="invoice")


def _add_quote_wizard_line(company, args, session):
    return _add_wizard_line(company, args, session, kind="quote")


def _remove_wizard_line(company, args, session, kind: str = "invoice"):
    state = _wizard_state(company, session, kind=kind)
    lines = state.get("lines") or []
    try:
        index = int(args.get("line_index"))
    except (TypeError, ValueError):
        return {"error": "Numéro de ligne illisible."}
    if index < 1 or index > len(lines):
        return {"error": f"La ligne {index} n'existe pas."}
    removed = lines.pop(index - 1)
    state["lines"] = lines
    _wizard_save(session, state, kind)
    return _wizard_payload(
        company,
        state,
        "remove_line",
        kind=kind,
        line_index=index,
        removed=removed,
        step=3,
    )


def _remove_invoice_wizard_line(company, args, session):
    return _remove_wizard_line(company, args, session, kind="invoice")


def _remove_quote_wizard_line(company, args, session):
    return _remove_wizard_line(company, args, session, kind="quote")


def _set_wizard_step(company, args, session, kind: str = "invoice"):
    state = _wizard_state(company, session, kind=kind)
    max_step = 4 if kind == "quote" else 5
    try:
        step = int(args.get("step"))
    except (TypeError, ValueError):
        return {"error": "Étape illisible."}
    if step < 1 or step > max_step:
        return {"error": f"L'étape doit être comprise entre 1 et {max_step}."}

    missing = []
    if step >= 2 and not state.get("client"):
        missing.append("le client")
    if step >= 3 and not state.get("due_date"):
        missing.append(
            "la date de validité" if kind == "quote" else "la date d'échéance"
        )
    if step >= 4 and not (state.get("lines") or []):
        missing.append("au moins une prestation")
    if missing:
        return {
            "error": "Complétez d'abord " + ", ".join(missing) + ".",
            "missing": missing,
        }
    return _wizard_payload(company, state, "step", kind=kind, step=step)


def _set_invoice_wizard_step(company, args, session):
    return _set_wizard_step(company, args, session, kind="invoice")


def _set_quote_wizard_step(company, args, session):
    return _set_wizard_step(company, args, session, kind="quote")
