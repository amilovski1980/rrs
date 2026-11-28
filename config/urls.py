from django.contrib import admin
from django.urls import include, path
from django.views.generic import RedirectView

from accounts.voice_signup import voice_signup
from core import demo
from core.pwa import serve_manifest, serve_service_worker
from core.seo_public import robots_txt, sitemap_xml
from documents.views import invoice_verify

urlpatterns = [
    path("api/v1/voice-signups/", voice_signup, name="vocalia_voice_signup"),
    # Vérification publique des factures (QR code) : URL courte à la racine.
    path("v/<uuid:pk>/", invoice_verify, name="invoice_verify_root"),
    path("sw.js", serve_service_worker, name="service_worker"),
    path("robots.txt", robots_txt, name="robots_txt"),
    path("sitemap.xml", sitemap_xml, name="sitemap_xml"),
    path("pwa/manifest.webmanifest", serve_manifest, name="pwa_manifest"),
    path("admin-backoffice/", include("admin_backoffice.urls", namespace="admin_backoffice")),
    path("admin/", admin.site.urls),
    path("", include("companies.urls")),      # cockpit + onboarding
    path("compte/", include("accounts.urls")),  # magic link, logout, profil
    path("compta/", include("accounting.urls")),
    path("factures/", include("documents.urls")),
    path("contacts/", include("contacts.urls")),
    path("mail/", include("mailsync.urls")),
    path("immobilisations/", include("assets.urls")),
    path("comptes-annuels/", include("accounting.annual_reports.urls")),
    path("aminia/", RedirectView.as_view(url="/", permanent=False)),
    path("fournisseurs/", include("suppliers.urls")),
    path("achats/", include("purchases.urls")),
    path("tresorerie/", include("treasury.urls")),
    path("banque/", include("banking.urls")),
    path("migration/", include("history_import.urls")),
    path("agent/", include("ai.urls")),
    path("", include("billing.urls")),
    path("agent-config", demo.agent_config, name="agent_config"),
    path("dev/", include("devspace.urls")),
]
