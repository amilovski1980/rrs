from datetime import date

from django.contrib.auth import get_user_model
from django.test import TestCase

from .models import Company


class CompanySettingsTests(TestCase):
    def setUp(self):
        user = get_user_model().objects.create_user("atelier@exemple.fr")
        self.user = user
        self.company = Company.objects.create(
            owner=user,
            siren="812345679",
            denomination="Atelier Test",
            forme="SARL",
            regime="reel_simple",
            tva="reel",
            exercice_debut=date(2026, 1, 1),
            address="1 rue du Bois 75011 Paris",
        )
        self.client.force_login(user)

    def test_settings_save_phone_and_theme(self):
        page = self.client.get("/societe/")
        self.assertEqual(page.status_code, 200)
        self.assertContains(page, "1 rue du Bois")
        saved = self.client.post("/societe/", {
            "denomination": "Atelier Test",
            "forme": "SARL",
            "address": "12 rue des Artisans 75011 Paris",
            "phone": "06 12 34 56 78",
            "email": "compta@atelier.fr",
            "invoice_theme": "carmin",
            "regime": "reel_simple",
            "tva": "reel",
        })
        self.assertEqual(saved.status_code, 302)
        self.company.refresh_from_db()
        self.assertEqual(self.company.phone, "06 12 34 56 78")
        self.assertEqual(self.company.invoice_theme, "carmin")
        self.assertIn("Artisans", self.company.address)

    def test_settings_save_slogan(self):
        response = self.client.post("/societe/", {
            "denomination": "Atelier Test",
            "forme": "SARL",
            "address": "1 rue du Bois 75011 Paris",
            "phone": "",
            "email": "",
            "slogan": "L'artisan qui avance.",
            "invoice_theme": "azur",
            "regime": "reel_simple",
            "tva": "reel",
        })
        self.assertEqual(response.status_code, 302)
        self.company.refresh_from_db()
        self.assertEqual(self.company.slogan, "L'artisan qui avance.")

    def test_settings_expose_delete_action(self):
        page = self.client.get("/societe/")
        self.assertContains(page, "Supprimer cette société")
        self.assertContains(page, "/societe/supprimer/")

    def test_theme_switch_from_invoice_page(self):
        response = self.client.post("/societe/", {
            "theme": "encre",
            "next": "/cockpit/",
        })
        self.assertRedirects(response, "/cockpit/", fetch_redirect_response=False)
        self.company.refresh_from_db()
        self.assertEqual(self.company.invoice_theme, "encre")


    def test_new_invoice_themes_listed(self):
        page = self.client.get("/societe/")
        self.assertEqual(page.status_code, 200)
        for label in ("Graphite", "Indigo", "Terra"):
            self.assertContains(page, label)

    def test_invoice_layout_ajax_switch_returns_json(self):
        response = self.client.post(
            "/societe/",
            {"layout": "sapphire"},
            HTTP_X_REQUESTED_WITH="XMLHttpRequest",
        )
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.json()["ok"])
        self.assertEqual(response.json()["layout"], "sapphire")
        self.company.refresh_from_db()
        self.assertEqual(self.company.invoice_layout, "sapphire")

    def test_invoice_layout_switch(self):
        response = self.client.post("/societe/", {
            "layout": "emerald",
            "next": "/cockpit/",
        })
        self.assertRedirects(response, "/cockpit/", fetch_redirect_response=False)
        self.company.refresh_from_db()
        self.assertEqual(self.company.invoice_layout, "emerald")
        # Le modèle applique sa palette signature : la facture téléchargée
        # doit ressembler à la vignette choisie.
        self.assertEqual(self.company.invoice_theme, "sauge")

    def test_mobile_header_lists_companies(self):
        Company.objects.create(
            owner=self.user,
            siren="812345680",
            denomination="Atelier Secondaire",
            forme="EURL",
            regime="reel_simple",
            tva="reel",
            exercice_debut=date(2026, 1, 1),
        )
        page = self.client.get("/cockpit/")
        self.assertEqual(page.status_code, 200)
        self.assertContains(page, "m-company-menu")
        self.assertContains(page, 'role="menuitem"', count=2)
        self.assertContains(page, "Atelier Secondaire")

    def test_accepts_graphite_theme(self):
        response = self.client.post("/societe/", {
            "theme": "graphite",
            "next": "/cockpit/",
        })
        self.assertEqual(response.status_code, 302)
        self.company.refresh_from_db()
        self.assertEqual(self.company.invoice_theme, "graphite")

    def test_theme_choice_keeps_layout_with_new_color(self):
        """Modèle et couleur sont indépendants : changer de couleur conserve
        la mise en page figée (le PDF compose design + palette)."""
        self.company.invoice_theme = "indigo"
        self.company.invoice_layout = "sapphire"
        self.company.save(update_fields=["invoice_theme", "invoice_layout"])
        response = self.client.post("/societe/", {
            "theme": "carmin",
            "next": "/cockpit/",
        })
        self.assertEqual(response.status_code, 302)
        self.company.refresh_from_db()
        self.assertEqual(self.company.invoice_theme, "carmin")
        self.assertEqual(self.company.invoice_layout, "sapphire")

    def test_theme_choice_keeps_matching_layout(self):
        """Choisir la couleur du modèle courant conserve cette mise en page."""
        self.company.invoice_theme = "sauge"
        self.company.invoice_layout = "emerald"
        self.company.save(update_fields=["invoice_theme", "invoice_layout"])
        response = self.client.post("/societe/", {
            "theme": "sauge",
            "next": "/cockpit/",
        })
        self.assertEqual(response.status_code, 302)
        self.company.refresh_from_db()
        self.assertEqual(self.company.invoice_layout, "emerald")



class CompanyDeleteTests(TestCase):
    def setUp(self):
        user = get_user_model().objects.create_user("supprimer@exemple.fr")
        self.user = user
        self.company = Company.objects.create(
            owner=user,
            siren="833333333",
            denomination="À supprimer",
            forme="SARL",
            regime="reel_simple",
            tva="reel",
            exercice_debut=date(2026, 1, 1),
        )
        self.client.force_login(user)

    def test_delete_requires_post(self):
        """GET montre l'écran de confirmation ; rien n'est supprimé."""
        response = self.client.get(f"/societe/supprimer/?societe={self.company.id}")
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Cette suppression est")

    def test_delete_requires_confirmation(self):
        response = self.client.post(f"/societe/supprimer/?societe={self.company.id}")
        self.assertRedirects(
            response,
            f"/societe/?societe={self.company.id}",
            fetch_redirect_response=False,
        )
        self.assertTrue(Company.objects.filter(pk=self.company.pk).exists())

    def test_delete_removes_company(self):
        response = self.client.post(
            f"/societe/supprimer/?societe={self.company.id}",
            {"confirm": "supprimer"},
        )
        self.assertRedirects(response, "/cockpit/", fetch_redirect_response=False)
        self.assertFalse(Company.objects.filter(pk=self.company.pk).exists())

    def test_cannot_delete_another_users_company(self):
        other_user = get_user_model().objects.create_user("autre-suppr@exemple.fr")
        other = Company.objects.create(
            owner=other_user,
            siren="844444444",
            denomination="Autre société",
            forme="SARL",
            regime="reel_simple",
            tva="reel",
            exercice_debut=date(2026, 1, 1),
        )
        response = self.client.post(
            f"/societe/supprimer/?societe={other.id}",
            {"confirm": "supprimer"},
        )
        self.assertEqual(response.status_code, 404)
        self.assertTrue(Company.objects.filter(pk=other.pk).exists())


class LandingPageTests(TestCase):
    def test_home_renders_without_utility_bar(self):
        response = self.client.get("/")
        self.assertEqual(response.status_code, 200)
        self.assertNotContains(response, 'class="utility"')
        self.assertNotContains(response, "utility-in")
        self.assertContains(response, 'class="nav"')

    def test_home_uses_the_light_public_landing(self):
        response = self.client.get("/")
        body = response.content.decode()
        self.assertContains(response, "css/landing-2026.css")
        self.assertNotContains(response, "css/dark.css")
        self.assertIn('href="/compte/"', body)
        self.assertIn("img/mark-light.png", body)
        self.assertIn("img/wordmark-light.png", body)
        self.assertIn("Toutes vos sociétés", body)

    def test_light_theme_is_token_inversion(self):
        from django.contrib.staticfiles import finders

        css = open(finders.find("css/dark.css"), encoding="utf-8").read()
        self.assertIn('html[data-theme="light"]', css)
        self.assertIn("--bg: #f8f5f0;", css)
        self.assertIn("--ink: #17120e;", css)

    def test_legal_pages_use_public_dark_theme(self):
        response = self.client.get("/mentions-legales/")
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "css/dark.css")
        self.assertContains(response, "legal-doc")




class LogoBrandTests(TestCase):
    """Le logo produit Road Runner est le PNG (plus de logo.svg)."""

    def setUp(self):
        user = get_user_model().objects.create_user("logo@exemple.fr")
        self.user = user
        self.company = Company.objects.create(
            owner=user,
            siren="866666666",
            denomination="Logo SARL",
            forme="SARL",
            regime="reel_simple",
            tva="reel",
            exercice_debut=date(2026, 1, 1),
        )
        self.client.force_login(user)

    def _assert_png_logo(self, response):
        self.assertEqual(response.status_code, 200)
        body = response.content.decode()
        # Chrome UI utilise logo-96 / logo-48 ; landing peut garder logo.png / logo-192
        self.assertTrue(
            ("img/logo" in body and ".png" in body),
            msg="logo PNG produit attendu dans la page",
        )
        self.assertRegex(body, r"img/logo(?:-\d+)?\.png")
        self.assertNotIn("logo.svg", body)
        self.assertNotIn("img/logo.svg", body)

    def test_landing_uses_png_logo(self):
        """La vitrine claire utilise les PNG produit ; /dark garde le logo sombre."""
        home = self.client.get("/")
        self.assertEqual(home.status_code, 200)
        body = home.content.decode()
        self.assertIn("img/mark-light.png", body)
        self.assertIn("img/wordmark-light.png", body)
        self.assertNotIn("logo.svg", body)
        dark = self.client.get("/dark/")
        self.assertEqual(dark.status_code, 200)
        self.assertTrue(
            "img/dark/" in dark.content.decode() and ".png" in dark.content.decode(),
            msg="PNG sombre attendu sur l'alias /dark/",
        )
        legacy = self.client.get("/clair/")
        self.assertIn(legacy.status_code, (301, 302))
        self.assertEqual(legacy["Location"], "/")

    def test_cockpit_uses_dark_logo(self):
        response = self.client.get(f"/cockpit/?societe={self.company.id}")
        self.assertEqual(response.status_code, 200)
        body = response.content.decode()
        self.assertIn("img/dark/mark.png", body)
        self.assertNotIn("img/logo-96.png", body)

    def test_login_uses_png_logo(self):
        self.client.logout()
        response = self.client.get("/compte/")
        self.assertEqual(response.status_code, 200)
        body = response.content.decode()
        self.assertTrue("img/dark/" in body and ".png" in body, msg="logo PNG attendu sur la connexion")
        self.assertNotIn("logo.svg", body)

    def test_static_logo_png_is_served(self):
        from django.contrib.staticfiles.finders import find
        path = find("img/logo.png")
        self.assertIsNotNone(path)
        self.assertTrue(path.endswith("logo.png"))
        self.assertIsNotNone(find("img/logo-96.png"))
        self.assertIsNotNone(find("img/logo-48.png"))
        self.assertIsNone(find("img/logo.svg"))


class CompanyColorTagTests(TestCase):
    def setUp(self):
        user = get_user_model().objects.create_user("couleurs@exemple.fr")
        self.user = user
        self.companies = []
        for i, name in enumerate(["Alpha SARL", "Beta SAS", "Gamma EURL"]):
            self.companies.append(
                Company.objects.create(
                    owner=user,
                    siren=f"81234568{i}",
                    denomination=name,
                    forme="SARL",
                    regime="reel_simple",
                    tva="reel",
                    exercice_debut=date(2026, 1, 1),
                    address="1 rue Test 75011 Paris",
                )
            )
        self.client.force_login(user)

    def test_cockpit_company_cards_have_distinct_color_classes(self):
        page = self.client.get(f"/cockpit/?societe={self.companies[0].id}")
        self.assertEqual(page.status_code, 200)
        body = page.content.decode()
        found = []
        for i in range(10):
            if f"company co-c{i}" in body or f"company co-c{i} " in body:
                found.append(i)
        # Au moins 3 pastilles distinctes pour 3 sociétés
        classes = []
        for c in self.companies:
            # classe attribuée par index dans la liste
            from companies.templatetags.company_colors import company_color_class
            classes.append(company_color_class(c, self.companies))
        self.assertEqual(len(set(classes)), 3)
        for cls in classes:
            self.assertIn(cls, body)
        self.assertIn("co-avatar", body)

    def test_color_class_stable_by_id(self):
        from companies.templatetags.company_colors import company_color_class
        a = company_color_class(self.companies[0])
        b = company_color_class(self.companies[0])
        self.assertEqual(a, b)
        self.assertRegex(a, r"^co-c[0-9]$")


class MobileNavChromeTests(TestCase):
    def setUp(self):
        user = get_user_model().objects.create_user("mobnav@exemple.fr")
        self.user = user
        self.company = Company.objects.create(
            owner=user,
            siren="877777777",
            denomination="Nav Mobile SARL",
            forme="SARL",
            regime="reel_simple",
            tva="reel",
            exercice_debut=date(2026, 1, 1),
            address="1 rue Mobile 75011 Paris",
        )
        self.client.force_login(user)

    def test_voice_shell_assets_and_sameorigin_frame_policy(self):
        page = self.client.get(f"/cockpit/?societe={self.company.id}")
        self.assertEqual(page.status_code, 200)
        self.assertContains(page, "voice-shell.js")
        self.assertContains(page, "voice-ring")
        self.assertContains(page, "agent-close-x")
        self.assertEqual(page["X-Frame-Options"], "SAMEORIGIN")

    def test_cockpit_has_mobile_header_drawer_footer(self):
        page = self.client.get(f"/cockpit/?societe={self.company.id}")
        self.assertEqual(page.status_code, 200)
        body = page.content.decode()
        self.assertIn('data-m-header', body)
        self.assertIn('data-nav-toggle', body)
        self.assertIn('aria-controls="app-drawer"', body)
        self.assertIn('aria-expanded="false"', body)
        self.assertIn('id="app-drawer"', body)
        self.assertIn('data-app-drawer', body)
        self.assertIn('data-nav-backdrop', body)
        self.assertIn('data-nav-close', body)
        self.assertIn('data-m-footer', body)
        # Liens principaux du drawer
        for label in (
            "Cockpit",
            "Factures",
            "Clients",
            "Devis",
            "Avoirs",
            "Paiements",
            "Projets",
            "Catalogue",
            "Tickets de caisse",
            "Grand livre",
            "Balance",
        ):
            self.assertIn(label, body)
        # Footer mobile : gestes quotidiens (accueil, factures, trésorerie, plus)
        for label in ("Accueil", "Factures", "Trésorerie", "Aminia", "Plus"):
            self.assertIn(label, body)
        for href in ("/cockpit/", "/factures/liste/", "/tresorerie/"):
            self.assertIn(href, body)
        # Compte, paramètres, aide et mentions restent accessibles dans le drawer
        self.assertIn("Mon profil", body)
        self.assertIn("Configuration", body)
        self.assertIn("Aide", body)
        self.assertIn("Mentions légales", body)
        self.assertIn("/compte/profil/", body)
        self.assertIn("/societe/", body)
        self.assertIn("/aide/", body)
        self.assertIn("/mentions-legales/", body)
        self.assertIn("mobile-tables.js", body)

        from pathlib import Path

        css = (
            Path(__file__).resolve().parents[1] / "static" / "css" / "app.css"
        ).read_text(encoding="utf-8")
        self.assertIn(".card-tight.mobile-cards", css)
        self.assertIn(".page-head div.page-actions", css)
        # Page courante mise en avant
        self.assertIn('side-link active', body)

    def test_help_requires_login_and_renders(self):
        anon = self.client
        anon.logout()
        denied = anon.get("/aide/")
        self.assertEqual(denied.status_code, 302)
        self.assertIn("/compte/", denied["Location"])
        self.client.force_login(self.user)
        ok = self.client.get("/aide/")
        self.assertEqual(ok.status_code, 200)
        self.assertContains(ok, "Aide")
        self.assertContains(ok, "Tickets de caisse")

    def test_legal_pages_are_public_and_carry_the_publisher_identity(self):
        anon = self.client
        anon.logout()
        notice = anon.get("/mentions-legales/")
        self.assertEqual(notice.status_code, 200)
        self.assertContains(notice, "Mentions légales")
        self.assertContains(notice, "ROAD RUNNER ONE")
        self.assertContains(notice, "951 386 127")
        self.assertNotContains(notice, "À compléter")

        cgu = anon.get("/conditions-generales/")
        self.assertEqual(cgu.status_code, 200)
        self.assertContains(cgu, "Conditions générales d'utilisation")
        self.assertContains(cgu, "1 000,00 €")
        self.assertContains(cgu, "page d'offres")

        cgv = anon.get("/conditions-generales-de-vente/")
        self.assertEqual(cgv.status_code, 200)
        self.assertContains(cgv, "Conditions générales de vente")
        self.assertContains(cgv, "Stripe")
        self.assertContains(cgv, "autoliquidation")
        self.assertContains(cgv, "951 386 127")

        privacy = anon.get("/confidentialite/")
        self.assertEqual(privacy.status_code, 200)
        self.assertContains(privacy, "Politique de confidentialité")
        self.assertContains(privacy, "RGPD")
        self.assertContains(privacy, "admin@road-runner-solutions.com")

    def test_home_page_links_all_legal_documents(self):
        response = self.client.get("/")
        self.assertContains(response, "/conditions-generales-de-vente/")
        self.assertContains(response, "/conditions-generales/")
        self.assertContains(response, "/mentions-legales/")
        self.assertContains(response, "/confidentialite/")

    def test_legal_pages_cross_link_each_other(self):
        page = self.client.get("/mentions-legales/")
        self.assertContains(page, "/conditions-generales/")
        self.assertContains(page, "/conditions-generales-de-vente/")
        self.assertContains(page, "/confidentialite/")
        self.assertContains(page, 'aria-current="page"')

    def test_invoices_page_keeps_mobile_chrome(self):
        page = self.client.get(f"/factures/?societe={self.company.id}")
        self.assertEqual(page.status_code, 200)
        self.assertContains(page, 'data-nav-toggle')
        self.assertContains(page, 'data-m-footer')
        self.assertContains(page, "Factures")
