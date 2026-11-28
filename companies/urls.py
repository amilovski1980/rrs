from django.urls import path
from django.views.generic import RedirectView

from . import signup, views

urlpatterns = [
    path("", views.landing, name="landing"),
    # Ancienne vitrine claire : archivée (backups/vitrine-claire-20261128.zip),
    # redirigée vers le site officiel sombre pour les liens indexés.
    path("clair/", RedirectView.as_view(pattern_name="landing", permanent=True), name="landing_light"),
    path("recherche/", signup.company_search, name="company_search"),
    path("inscription/", signup.signup_wizard, name="signup_wizard"),
    path("inscription/choisir/", signup.signup_start, name="signup_start"),
    path("inscription/verifier/", signup.signup_pending, name="signup_pending"),
    path("inscription/verifier/<str:token>/", signup.signup_verify, name="signup_verify"),
    path("inscription/telephone/", signup.signup_phone_check, name="signup_phone_check"),
    path("cockpit/", views.cockpit, name="cockpit"),
    path("cockpit/global/", views.cockpit_global, name="cockpit_global"),
    path("ajouter/", views.onboarding, name="onboarding"),
    path("ajouter/confirmer/", views.onboarding_confirm, name="onboarding_confirm"),
    path("societe/", views.company_settings, name="company_settings"),
    path("societe/supprimer/", views.company_delete, name="company_delete"),
    path("societe/logo/", views.company_logo, name="company_logo"),
    path("aide/", views.help_page, name="help"),
    path("comment-ca-marche/", views.comment_ca_marche, name="how_it_works"),
    path("mentions-legales/", views.legal_notice, name="legal_notice"),
    path("conditions-generales/", views.terms_of_use, name="terms_of_use"),
    path("conditions-generales-de-vente/", views.terms_of_sale, name="terms_of_sale"),
    path("confidentialite/", views.privacy_policy, name="privacy_policy"),
]
