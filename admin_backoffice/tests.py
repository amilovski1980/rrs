from django.test import Client, TestCase, TransactionTestCase
from django.contrib.auth.models import User
from django.urls import reverse
from admin_backoffice.models import SiteConfiguration
from companies.models import Company
from billing.models import Plan, Subscription
from ai.models import AiDraftEntry
from django.contrib.auth import get_user_model

User = get_user_model()

class BackofficeAdminTests(TestCase):
    def setUp(self):
        # Création d'un utilisateur staff et d'un utilisateur normal
        # Le modèle User du projet n'a pas de champ username et n'implémente pas create_superuser.
        self.admin_user = User.objects.create_user(
            email='admin@rrs.fr', is_staff=True, is_superuser=True
        )
        self.admin_user.set_password('password123')
        self.admin_user.save()
        self.normal_user = User.objects.create_user(
            email='user@rrs.fr', is_staff=False
        )
        self.normal_user.set_password('password123')
        self.normal_user.save()
        
        # Données de test
        self.company = Company.objects.create(
            denomination="Test Corp", 
            siren="123456789", 
            owner=self.normal_user
        )
        self.plan = Plan.objects.create(name="Pro", price_eur=49)
        self.subscription = Subscription.objects.create(
            user=self.normal_user, 
            plan=self.plan, 
            status='active'
        )
        self.draft = AiDraftEntry.objects.create(
            company=self.company, 
            status='validated'
        )

    def test_dashboard_access_staff(self):
        """L'utilisateur staff doit accéder au dashboard."""
        self.client.login(email='admin@rrs.fr', password='password123')
        response = self.client.get(reverse('admin_backoffice:dashboard'))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Tableau de Bord Administrateur")

    def test_dashboard_url_alias_access(self):
        """L'alias dashboard_url doit pointer vers la même vue."""
        self.client.login(email='admin@rrs.fr', password='password123')
        response = self.client.get(reverse('admin_backoffice:dashboard_url'))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Tableau de Bord Administrateur")

    def test_dashboard_access_denied_non_staff(self):
        """L'utilisateur non-staff doit être redirigé ou bloqué."""
        self.client.login(email='user@rrs.fr', password='password123')
        response = self.client.get(reverse('admin_backoffice:dashboard'))
        # Django UserPassesTestMixin redirige vers login ou renvoie 403
        self.assertIn(response.status_code, [302, 403])

    def test_companies_list_access(self):
        """L'admin doit voir la liste des entreprises via le nom canonique."""
        self.client.login(email='admin@rrs.fr', password='password123')
        response = self.client.get(reverse('admin_backoffice:companies'))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Test Corp")

    def test_companies_list_alias_access(self):
        """L'alias companies_list doit pointer vers la même vue."""
        self.client.login(email='admin@rrs.fr', password='password123')
        response = self.client.get(reverse('admin_backoffice:companies_list'))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Test Corp")

    def test_subscriptions_list_access(self):
        """L'admin doit voir la liste des abonnements via le nom canonique."""
        self.client.login(email='admin@rrs.fr', password='password123')
        response = self.client.get(reverse('admin_backoffice:subscriptions'))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Pro")

    def test_subscriptions_list_alias_access(self):
        """L'alias subscriptions_list doit pointer vers la même vue."""
        self.client.login(email='admin@rrs.fr', password='password123')
        response = self.client.get(reverse('admin_backoffice:subscriptions_list'))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Pro")

    def test_plans_list_alias_access(self):
        """L'alias plans_list doit pointer vers la même vue."""
        self.client.login(email='admin@rrs.fr', password='password123')
        response = self.client.get(reverse('admin_backoffice:plans_list'))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Pro")

    def test_dashboard_template_resolves_all_urls(self):
        """Le dashboard ne doit lever aucune erreur de reverse (NoReverseMatch)."""
        self.client.login(email='admin@rrs.fr', password='password123')
        # Une 500 indiquerait typiquement un {% url %} cassé dans le template.
        response = self.client.get(reverse('admin_backoffice:dashboard'))
        self.assertEqual(response.status_code, 200)

    def test_dashboard_users_counter_uses_swapped_model(self):
        """Le compteur utilisateurs doit compter accounts.User, pas auth.User.

        Régression : l'ancien code importait django.contrib.auth.models.User
        (modèle swappé) — le compteur plantait en silence et affichait « ? ».
        """
        User.objects.create_user(email='extra1@rrs.fr')
        User.objects.create_user(email='extra2@rrs.fr')
        self.client.login(email='admin@rrs.fr', password='password123')
        response = self.client.get(reverse('admin_backoffice:dashboard'))
        self.assertEqual(response.status_code, 200)
        attendu = User.objects.count()
        self.assertEqual(response.context['total_users'], attendu)
        self.assertEqual(attendu, 4)  # admin + normal (setUp) + 2 extras

    def test_dashboard_real_trends(self):
        """Tendances réelles : nouveaux 30 j et série quotidienne de 14 jours."""
        self.client.login(email='admin@rrs.fr', password='password123')
        response = self.client.get(reverse('admin_backoffice:dashboard'))
        self.assertEqual(response.status_code, 200)
        self.assertGreaterEqual(response.context['users_nouveaux_30j'], 1)
        serie = response.context['users_series']
        self.assertEqual(len(serie), 14)
        self.assertGreaterEqual(serie[-1]['total'], 2)  # admin + normal créés dans setUp
        maximum = max(point['total'] for point in serie)
        for point in serie:
            attendu = round(point['total'] / maximum * 100) if maximum else 0
            self.assertEqual(point['hauteur'], attendu)

    def test_dashboard_subscription_distribution(self):
        """Répartition des abonnements par statut et MRR cohérents."""
        self.client.login(email='admin@rrs.fr', password='password123')
        response = self.client.get(reverse('admin_backoffice:dashboard'))
        self.assertEqual(response.status_code, 200)
        distribution = {
            statut['code']: statut['total']
            for statut in response.context['subs_par_statut']
        }
        self.assertEqual(distribution.get('active'), 1)
        self.assertEqual(distribution.get('past_due'), 0)
        self.assertContains(response, "Actif")

    def test_dashboard_no_fake_trends(self):
        """Les tendances codées en dur ont disparu du template."""
        self.client.login(email='admin@rrs.fr', password='password123')
        response = self.client.get(reverse('admin_backoffice:dashboard'))
        self.assertEqual(response.status_code, 200)
        self.assertNotContains(response, "▲ Stable")
        self.assertNotContains(response, "▲ Croissance")

    def test_dashboard_resilient_when_users_table_fails(self):
        """Une panne de la table utilisateurs n'empêche pas le reste du dashboard."""
        from unittest import mock

        self.client.login(email='admin@rrs.fr', password='password123')
        with mock.patch.object(User, 'objects') as faux_manager:
            faux_manager.filter.side_effect = RuntimeError("table cassée")
            response = self.client.get(reverse('admin_backoffice:dashboard'))
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.context['users_indisponible'])
        self.assertContains(response, "Indisponible")

    def test_ai_monitoring_stats(self):
        """Les statistiques de l'IA doivent être correctes."""
        self.client.login(email='admin@rrs.fr', password='password123')
        response = self.client.get(reverse('admin_backoffice:ai_monitoring'))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "1") # Total drafts

    def test_ai_prompt_access(self):
        """L'admin doit pouvoir accéder à la page du prompt."""
        self.client.login(email='admin@rrs.fr', password='password123')
        response = self.client.get(reverse('admin_backoffice:ai_prompt'))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Personnalisation de l'IA")

    def test_ai_prompt_update(self):
        """L'admin doit pouvoir mettre à jour le prompt système."""
        self.client.login(email='admin@rrs.fr', password='password123')
        new_prompt = "Tu es un expert-comptable français."
        response = self.client.post(
            reverse('admin_backoffice:ai_prompt'),
            {'prompt': new_prompt},
            follow=True,
        )
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, new_prompt)

    def test_company_edit_url_uuid(self):
        """L'URL d'édition d'une société doit accepter un UUID."""
        self.client.login(email='admin@rrs.fr', password='password123')
        response = self.client.get(
            reverse('admin_backoffice:company_edit', kwargs={'pk': self.company.pk})
        )
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Test Corp")

    def test_company_delete_url_uuid(self):
        """L'URL de suppression d'une société doit accepter un UUID."""
        self.client.login(email='admin@rrs.fr', password='password123')
        response = self.client.get(
            reverse('admin_backoffice:company_delete', kwargs={'pk': self.company.pk})
        )
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Test Corp")


class BackofficeAccessAndSectionsTests(TestCase):
    def setUp(self):
        self.admin = User.objects.create_user(email="boss@rrs.fr", is_staff=True, is_superuser=True)
        self.admin.set_password("password123")
        self.admin.save()
        self.client_user = User.objects.create_user(email="client@rrs.fr", phone="0600000000")
        self.client_user.set_password("password123")
        self.client_user.save()
        self.company = Company.objects.create(
            denomination="Atelier Client", siren="111111111", owner=self.client_user, regime="micro",
        )
        self.micro = Plan.objects.create(code="micro", name="Micro", price_eur=29)
        self.pro = Plan.objects.create(code="pro", name="Pro", price_eur=79)
        Subscription.objects.create(user=self.client_user, plan=self.micro, status="active")

    def test_client_cannot_open_admin_pages(self):
        self.client.login(email="client@rrs.fr", password="password123")
        names = [
            "dashboard", "users", "companies", "plans", "subscriptions",
            "billing", "billing_invoices",
            "settings", "logs", "ai_monitoring", "ai_prompt", "integrations", "sms", "health",
            "email_templates",
        ]
        for name in names:
            response = self.client.get(reverse(f"admin_backoffice:{name}"))
            self.assertEqual(response.status_code, 403, name)

    def test_anonymous_is_redirected(self):
        response = self.client.get(reverse("admin_backoffice:dashboard"))
        self.assertEqual(response.status_code, 302)
        self.assertIn("/compte/", response["Location"])

    def test_admin_layout_is_not_the_client_sidebar(self):
        self.client.login(email="boss@rrs.fr", password="password123")
        page = self.client.get(reverse("admin_backoffice:dashboard"))
        self.assertEqual(page.status_code, 200)
        self.assertContains(page, "Back-office")
        self.assertContains(page, "Forfaits")
        self.assertContains(page, "Consignes de l'agent")
        self.assertNotContains(page, "Ajouter une société")
        self.assertNotContains(page, "Grand livre")
        cockpit = self.client.get("/cockpit/")
        self.assertContains(cockpit, "Ajouter une société")
        self.assertContains(cockpit, "Administration")
        self.assertNotContains(cockpit, "Back-office")

    def test_client_cockpit_has_no_admin_entry(self):
        self.client.login(email="client@rrs.fr", password="password123")
        page = self.client.get("/cockpit/")
        self.assertEqual(page.status_code, 200)
        self.assertContains(page, "Ajouter une société")
        self.assertNotContains(page, "/admin-backoffice/")
        self.assertNotContains(page, "Back-office")

    def test_user_search_create_toggle_and_roles(self):
        self.client.login(email="boss@rrs.fr", password="password123")
        User.objects.create_user(email="cache@rrs.fr")
        listed = self.client.get(reverse("admin_backoffice:users"), {"q": "client@rrs.fr", "phone": "0"})
        self.assertContains(listed, "client@rrs.fr")
        self.assertNotContains(listed, "cache@rrs.fr")
        created = self.client.post(reverse("admin_backoffice:user_create"), {
            "email": "nouveau@rrs.fr",
            "phone": "0611111111",
            "phone_verified": "on",
            "is_active": "on",
        })
        self.assertEqual(created.status_code, 302)
        created_user = User.objects.get(email="nouveau@rrs.fr")
        self.assertTrue(created_user.phone_verified)
        self.assertFalse(created_user.has_usable_password())
        toggled = self.client.post(reverse("admin_backoffice:user_toggle", kwargs={"pk": created_user.pk}))
        self.assertEqual(toggled.status_code, 302)
        created_user.refresh_from_db()
        self.assertFalse(created_user.is_active)

    def test_gerant_names_are_edited_listed_and_searchable(self):
        self.client.login(email="boss@rrs.fr", password="password123")
        saved = self.client.post(reverse("admin_backoffice:user_edit", kwargs={"pk": self.client_user.pk}), {
            "first_name": "Camille",
            "last_name": "Durand",
            "job_title": "Gérante",
            "email": "client@rrs.fr",
            "phone": "0600000000",
            "is_active": "on",
        })
        self.assertEqual(saved.status_code, 302)
        self.client_user.refresh_from_db()
        self.assertEqual(self.client_user.get_full_name(), "Camille Durand")
        self.assertEqual(self.client_user.job_title, "Gérante")
        listed = self.client.get(reverse("admin_backoffice:users"), {"q": "Durand"})
        self.assertContains(listed, "Camille Durand")
        self.assertContains(listed, "client@rrs.fr")
        self.assertContains(listed, "Atelier Client")
        companies = self.client.get(reverse("admin_backoffice:companies"), {"q": "Camille"})
        self.assertContains(companies, "Camille Durand")
        self.assertContains(companies, "Atelier Client")
        dashboard = self.client.get(reverse("admin_backoffice:dashboard"))
        self.assertContains(dashboard, "Camille Durand")
        other = self.client.get(reverse("admin_backoffice:companies"), {"q": "Inconnu"})
        self.assertNotContains(other, "Atelier Client")

    def test_impersonation_is_limited_to_active_clients(self):
        self.client.login(email="boss@rrs.fr", password="password123")
        other_admin = User.objects.create_user(email="autre-admin@rrs.fr", is_staff=True)
        refused = self.client.post(reverse("admin_backoffice:impersonate_start", kwargs={"pk": other_admin.pk}))
        self.assertEqual(refused.status_code, 403)
        self.assertEqual(self.client.session["_auth_user_id"], str(self.admin.pk))
        started = self.client.post(
            reverse("admin_backoffice:impersonate_start", kwargs={"pk": self.client_user.pk}),
            follow=True,
        )
        self.assertEqual(started.status_code, 200)
        self.assertContains(started, "Revenir à l'administration")
        self.assertContains(started, "Ajouter une société")
        blocked = self.client.get(reverse("admin_backoffice:dashboard"))
        self.assertEqual(blocked.status_code, 403)
        stopped = self.client.post(reverse("admin_backoffice:impersonate_stop"), follow=True)
        self.assertEqual(stopped.status_code, 200)
        self.assertEqual(self.client.session["_auth_user_id"], str(self.admin.pk))
        self.assertContains(stopped, "Back-office")

    def test_plan_crud_limits_and_features(self):
        self.client.login(email="boss@rrs.fr", password="password123")
        response = self.client.post(reverse("admin_backoffice:plan_create"), {
            "code": "starter",
            "name": "Starter",
            "price_eur": "19",
            "trial_days": "7",
            "description": "Entrée de gamme",
            "max_companies": "1",
            "max_invoices_month": "",
            "max_ai_requests_month": "20",
            "features_text": "Grand livre\nBalance",
            "is_active": "on",
            "ai_prompt": "",
        })
        self.assertEqual(response.status_code, 302)
        plan = Plan.objects.get(code="starter")
        self.assertEqual(plan.features, ["Grand livre", "Balance"])
        self.assertEqual(plan.max_companies, 1)
        self.assertIsNone(plan.max_invoices_month)
        page = self.client.get(reverse("admin_backoffice:plans"))
        self.assertContains(page, "Starter")
        self.assertContains(page, "Grand livre")

    def test_subscription_edit_uses_uuid(self):
        self.client.login(email="boss@rrs.fr", password="password123")
        sub = Subscription.objects.get(user=self.client_user)
        page = self.client.get(reverse("admin_backoffice:subscription_edit", kwargs={"pk": sub.pk}))
        self.assertEqual(page.status_code, 200)
        self.assertContains(page, "Micro")

    def test_integrations_hide_secrets_and_report_status(self):
        from django.test import override_settings

        self.client.login(email="boss@rrs.fr", password="password123")
        secret = "insee-secret-value-9f3c"
        with override_settings(INSEE_API_KEY=secret, INPI_TOKEN="", LLM_BASE_URL=""):
            page = self.client.get(reverse("admin_backoffice:integrations"))
        self.assertEqual(page.status_code, 200)
        self.assertNotContains(page, secret)
        self.assertContains(page, "9f3c")
        self.assertContains(page, "Non configurée")
        self.assertContains(page, "Disponible sans clé")

    def test_integration_probe_does_not_echo_the_secret(self):
        from unittest import mock

        from admin_backoffice.integrations import probe_insee

        with mock.patch("integrations.insee.InseeClient.get_siren", side_effect=RuntimeError("bad insee-secret-value-9f3c")):
            with mock.patch("admin_backoffice.integrations.insee_material", return_value={
                "api_key": "insee-secret-value-9f3c",
                "token": "",
                "client_id": "",
                "client_secret": "",
                "configured": True,
            }):
                result = probe_insee()
        self.assertNotIn("insee-secret-value-9f3c", result["message"])
        self.assertFalse(result["ok"])

    def test_middleware_does_not_wipe_env_secrets(self):
        from django.conf import settings
        from django.test import override_settings

        self.client.login(email="boss@rrs.fr", password="password123")
        with override_settings(INSEE_API_KEY="clef-env-9f3c"):
            self.client.get(reverse("admin_backoffice:dashboard"))
            self.assertEqual(settings.INSEE_API_KEY, "clef-env-9f3c")

    def test_sms_providers_mask_secrets_and_drive_the_hook(self):
        from admin_backoffice.models import SmsMessage, SmsProviderConfig, SmsSettings
        from admin_backoffice.sms import dispatch_sms

        self.client.login(email="boss@rrs.fr", password="password123")
        page = self.client.get(reverse("admin_backoffice:sms"))
        self.assertContains(page, "OVH")
        self.assertContains(page, "Brevo")
        self.assertContains(page, "Twilio")
        secret = "xkeysib-live-SECRET-77aa"
        saved = self.client.post(reverse("admin_backoffice:sms"), {
            "action": "config",
            "active_provider": "brevo",
            "enabled__brevo": "1",
            "sender__brevo": "RRS",
            "brevo__api_key": secret,
        })
        self.assertEqual(saved.status_code, 302)
        stored = SmsProviderConfig.objects.get(code="brevo")
        self.assertEqual(stored.credentials["api_key"], secret)
        self.assertTrue(stored.enabled)
        self.assertEqual(SmsSettings.objects.get(pk=1).active_provider, "brevo")
        again = self.client.get(reverse("admin_backoffice:sms"))
        self.assertNotContains(again, secret)
        self.assertContains(again, "77aa")
        kept = self.client.post(reverse("admin_backoffice:sms"), {
            "action": "config",
            "active_provider": "brevo",
            "enabled__brevo": "1",
            "sender__brevo": "RRS",
            "brevo__api_key": "",
        })
        self.assertEqual(kept.status_code, 302)
        stored.refresh_from_db()
        self.assertEqual(stored.credentials["api_key"], secret)
        from unittest import mock

        with mock.patch("admin_backoffice.sms.httpx.post") as posted:
            posted.return_value.status_code = 201
            tested = self.client.post(
                reverse("admin_backoffice:sms_test", kwargs={"code": "brevo"}),
                {"recipient": "+33601020304"},
                follow=True,
            )
        self.assertContains(tested, "SMS envoyé")
        self.assertNotContains(tested, secret)
        _, kwargs = posted.call_args
        self.assertEqual(kwargs["headers"]["api-key"], secret)
        self.assertEqual(kwargs["json"]["recipient"], "+33601020304")

        with mock.patch("admin_backoffice.sms.httpx.post") as sent:
            sent.return_value.status_code = 201
            entry = dispatch_sms(recipient="+33601020304", body="Bonjour", actor=self.admin)
        self.assertEqual(entry.status, "sent")
        self.assertIn("Brevo", entry.detail)
        self.assertTrue(SmsMessage.objects.filter(pk=entry.pk).exists())

    def test_twilio_test_button_sends_a_real_request(self):
        from unittest import mock

        from admin_backoffice.models import SmsMessage, SmsProviderConfig

        self.client.login(email="boss@rrs.fr", password="password123")
        SmsProviderConfig.objects.update_or_create(
            code="twilio",
            defaults={
                "enabled": True,
                "sender_name": "RRS",
                "credentials": {
                    "account_sid": "AC123",
                    "auth_token": "token-secret-123",
                    "from_number": "+33600000000",
                },
            },
        )
        with mock.patch("admin_backoffice.sms.httpx.post") as posted:
            posted.return_value.status_code = 201
            response = self.client.post(reverse("admin_backoffice:settings_test"), {
                "action": "sms",
                "provider": "twilio",
                "recipient": "+33612345678",
            })
        self.assertEqual(response.status_code, 302)
        self.assertIn("#sms", response["Location"])
        args, kwargs = posted.call_args
        self.assertIn("/Accounts/AC123/Messages.json", args[0])
        self.assertEqual(kwargs["auth"], ("AC123", "token-secret-123"))
        self.assertEqual(kwargs["data"]["To"], "+33612345678")
        self.assertEqual(kwargs["data"]["From"], "+33600000000")
        message = SmsMessage.objects.latest("created_at")
        self.assertEqual(message.status, "sent")
        self.assertEqual(message.provider, "twilio")

    def test_settings_test_route_covers_smtp_stripe_and_einvoicing(self):
        from unittest import mock

        self.client.login(email="boss@rrs.fr", password="password123")
        with mock.patch(
            "admin_backoffice.views.probe_smtp",
            return_value={"ok": True, "message": "SMTP : email de test envoyé."},
        ) as smtp:
            response = self.client.post(reverse("admin_backoffice:settings_test"), {
                "action": "smtp",
                "recipient": "test@example.fr",
            })
        self.assertEqual(response.status_code, 302)
        self.assertIn("#email", response["Location"])
        smtp.assert_called_once_with("test@example.fr")

        with mock.patch(
            "admin_backoffice.views.probe",
            return_value={"ok": True, "message": "Stripe : connexion établie."},
        ):
            stripe = self.client.post(
                reverse("admin_backoffice:settings_test"),
                {"action": "stripe"},
                follow=True,
            )
        self.assertContains(stripe, "Stripe : connexion établie.")

        with mock.patch(
            "admin_backoffice.views.send_test_sms",
            return_value={"ok": True, "message": "SMS envoyé."},
        ) as sms:
            self.client.post(reverse("admin_backoffice:settings_test"), {
                "action": "sms",
                "provider": "twilio",
                "recipient": "+33612345678",
            })
        sms.assert_called_once()
        self.assertEqual(sms.call_args.args[:2], ("twilio", "+33612345678"))

    def test_settings_page_shows_configuration_center_and_einvoicing(self):
        self.client.login(email="boss@rrs.fr", password="password123")
        page = self.client.get(reverse("admin_backoffice:settings"))
        self.assertEqual(page.status_code, 200)
        self.assertContains(page, "Centre de configuration")
        self.assertContains(page, "Facturation électronique")
        self.assertContains(page, "Factur-X")
        self.assertContains(page, "Tester l'envoi")
        self.assertContains(page, "Tester Stripe")
        self.assertContains(page, "Tester Twilio")

    def test_probe_smtp_uses_the_saved_configuration(self):
        from unittest import mock

        from admin_backoffice.integrations import probe_smtp
        from admin_backoffice.models import SiteConfiguration

        config, _ = SiteConfiguration.objects.get_or_create(pk=1)
        config.smtp_host = "smtp.example.fr"
        config.smtp_port = 587
        config.smtp_user = "mailer@example.fr"
        config.smtp_password = "smtp-secret-123"
        config.email_from = "no-reply@example.fr"
        config.save()
        with mock.patch("admin_backoffice.integrations.get_connection") as get_connection:
            connection = mock.Mock()
            get_connection.return_value = connection
            result = probe_smtp("test@example.fr")
        self.assertTrue(result["ok"])
        self.assertEqual(result["message"], "SMTP : email de test envoyé à test@example.fr.")
        _, kwargs = get_connection.call_args
        self.assertEqual(kwargs["host"], "smtp.example.fr")
        self.assertEqual(kwargs["port"], 587)
        self.assertEqual(kwargs["username"], "mailer@example.fr")
        self.assertEqual(kwargs["password"], "smtp-secret-123")
        self.assertTrue(kwargs["use_tls"])
        self.assertTrue(connection.send_messages.called)
        self.assertNotIn("smtp-secret-123", result["message"])

    def test_signup_and_password_emails_use_saved_smtp_outside_tests(self):
        """Hors bac à sable, bienvenue et mot de passe partent par le SMTP enregistré."""
        from unittest import mock

        from django.core import mail
        from django.test import override_settings

        from admin_backoffice.email_templates import send_template_email
        from admin_backoffice.models import SiteConfiguration

        config, _ = SiteConfiguration.objects.get_or_create(pk=1)
        config.smtp_host = "smtp.example.fr"
        config.smtp_port = 587
        config.smtp_user = "mailer@example.fr"
        config.smtp_password = "smtp-secret-123"
        config.email_from = "no-reply@example.fr"
        config.save()

        send_template_email("welcome", "ada@example.fr", {
            "name": "Ada",
            "company_name": "Atelier Ada",
        })
        self.assertEqual(len(mail.outbox), 1)
        self.assertIn("Atelier Ada", mail.outbox[0].body)

        with override_settings(EMAIL_BACKEND="django.core.mail.backends.smtp.EmailBackend"):
            with mock.patch("admin_backoffice.integrations.get_connection") as get_connection:
                connection = mock.Mock()
                connection.send_messages.return_value = 1
                get_connection.return_value = connection
                send_template_email("password_reset", "ada@example.fr", {
                    "name": "Ada",
                    "email": "ada@example.fr",
                    "reset_url": "https://rrs.example/compte/reset/abc/",
                })
                send_template_email("signup_confirmation", "ada@example.fr", {
                    "name": "Ada",
                    "email": "ada@example.fr",
                    "signup_url": "https://rrs.example/inscription/verifier/abc/",
                })
        self.assertEqual(get_connection.call_count, 2)
        kwargs = get_connection.call_args.kwargs
        self.assertEqual(kwargs["host"], "smtp.example.fr")
        self.assertEqual(kwargs["port"], 587)
        self.assertEqual(kwargs["username"], "mailer@example.fr")
        self.assertEqual(kwargs["password"], "smtp-secret-123")
        self.assertTrue(kwargs["use_tls"])
        self.assertFalse(kwargs["use_ssl"])
        self.assertEqual(len(mail.outbox), 1)

    def test_gmail_smtp_sends_from_the_authenticated_mailbox(self):
        from unittest import mock

        from django.test import override_settings

        from admin_backoffice.email_templates import send_template_email
        from admin_backoffice.models import SiteConfiguration

        config, _ = SiteConfiguration.objects.get_or_create(pk=1)
        config.smtp_host = "smtp.gmail.com"
        config.smtp_port = 587
        config.smtp_user = "boite@gmail.com"
        config.smtp_password = "app-password"
        config.email_from = "no-reply@roadrunner-solutions.fr"
        config.save()
        with override_settings(EMAIL_BACKEND="django.core.mail.backends.smtp.EmailBackend"):
            with mock.patch("admin_backoffice.integrations.get_connection") as get_connection:
                connection = mock.Mock()
                connection.send_messages.return_value = 1
                get_connection.return_value = connection
                send_template_email("welcome", "ada@example.fr", {
                    "name": "Ada",
                    "company_name": "Atelier Ada",
                })
        sent = connection.send_messages.call_args.args[0][0]
        self.assertEqual(sent.from_email, "boite@gmail.com")
        self.assertEqual(sent.to, ["ada@example.fr"])

    def test_saved_smtp_is_applied_on_the_request_without_replacing_locmem(self):
        from django.conf import settings
        from django.test import override_settings

        from admin_backoffice.models import SiteConfiguration

        config, _ = SiteConfiguration.objects.get_or_create(pk=1)
        config.smtp_host = "smtp.example.fr"
        config.smtp_port = 465
        config.smtp_user = "mailer@example.fr"
        config.smtp_password = "smtp-secret-123"
        config.email_from = "no-reply@example.fr"
        config.save()
        with override_settings(
            EMAIL_HOST="localhost",
            EMAIL_PORT=25,
            EMAIL_USE_TLS=False,
            EMAIL_USE_SSL=False,
        ):
            self.client.get("/compte/")
            self.assertIn("locmem", settings.EMAIL_BACKEND)
            self.assertEqual(settings.EMAIL_HOST, "smtp.example.fr")
            self.assertEqual(settings.EMAIL_PORT, 465)
            self.assertFalse(settings.EMAIL_USE_TLS)
            self.assertTrue(settings.EMAIL_USE_SSL)

    def test_prompt_editor_saves_global_and_plan_layers(self):
        from admin_backoffice.agent_prompts import layers_for_user

        self.client.login(email="boss@rrs.fr", password="password123")
        page = self.client.get(reverse("admin_backoffice:ai_prompt"))
        self.assertContains(page, "Personnalisation de l'IA")
        self.assertContains(page, "Agent administrateur")
        self.assertContains(page, "volontairement limité")
        self.assertContains(page, "le plus complet")
        custom_global = "Consigne générale de test unique."
        custom_micro = "Micro test : ne parle que du grand livre."
        custom_admin = "Agent admin test : corrige le site et vérifie /dark."
        posted = self.client.post(reverse("admin_backoffice:ai_prompt"), {
            "admin_prompt": custom_admin,
            "prompt": custom_global,
            f"plan_prompt_{self.micro.pk}": custom_micro,
            f"plan_prompt_{self.pro.pk}": "",
        }, follow=True)
        self.assertContains(posted, custom_global)
        self.assertContains(posted, custom_micro)
        self.assertContains(posted, custom_admin)
        layers = layers_for_user(self.client_user)
        self.assertEqual(layers[0], custom_global)
        self.assertEqual(layers[1], custom_micro)
        admin_layers = layers_for_user(self.admin)
        self.assertEqual(admin_layers[0], custom_admin)
        self.assertEqual(admin_layers[1], custom_global)
        self.micro.refresh_from_db()
        self.assertEqual(self.micro.ai_prompt, custom_micro)
        from admin_backoffice.models import SiteConfiguration
        self.assertEqual(SiteConfiguration.objects.get(pk=1).admin_ai_prompt, custom_admin)


def _staff(email):
    user = User.objects.create_user(email=email, is_staff=True, is_superuser=True)
    user.set_password("password123")
    user.save()
    return user


class EveryAdminPageTests(TestCase):
    """Un compte staff qui ouvre chaque écran du back-office doit recevoir 200.

    Régression des HTTP 500 signalés sur Forfaits, Abonnements, Intégrations,
    Consignes et Paramètres (et sur les autres routes du même module).
    """

    def setUp(self):
        self.admin = _staff("pages-admin@rrs.fr")
        self.client_user = User.objects.create_user(email="pages-client@rrs.fr", phone="0601020304")
        self.company = Company.objects.create(
            denomination="Atelier Pages", siren="222222222", owner=self.client_user, regime="micro",
        )
        self.plan = Plan.objects.create(
            code="pro", name="Pro", price_eur=79, features=["Export FEC", 12],
        )
        self.subscription = Subscription.objects.create(
            user=self.client_user, plan=self.plan, status="active",
        )
        from django.utils import timezone
        from decimal import Decimal
        from billing.models import SubscriptionInvoice

        self.receipt = SubscriptionInvoice.objects.create(
            user=self.client_user,
            subscription=self.subscription,
            external_id="in_pages_test",
            amount_eur=Decimal("79.00"),
            status="paid",
            issued_at=timezone.now(),
            description="Abonnement Pro",
        )
        from admin_backoffice.models import BannedIP, SmsTemplate

        self.sms_template = SmsTemplate.objects.create(
            code="bienvenue", name="Bienvenue", body="Bonjour {prenom}",
        )
        self.banned_ip = BannedIP.objects.create(ip="198.51.100.9", reason="test")
        self.client.login(email="pages-admin@rrs.fr", password="password123")

    def test_every_named_route_is_covered(self):
        from admin_backoffice.urls import urlpatterns

        covered = set(self._get_pages()) | {name for name, _kwargs, _payload in self._post_pages()}
        names = {pattern.name for pattern in urlpatterns if pattern.name not in (
            "settings_ai_models",
            "settings_ai_connection",
            "settings_ai_voice_sync",
            "public_site_logo",
            "public_site_wordmark",
        )}
        self.assertEqual(covered, names, sorted(names - covered))

    def test_staff_get_returns_200_on_every_page(self):
        markers = {
            "dashboard": "Tableau de Bord Administrateur",
            "settings": "Paramètres",
            "plans": "Forfaits",
            "subscriptions": "Abonnements",
            "billing": "Facturation",
            "billing_invoices": "Factures d'abonnement",
            "billing_subscriber": "Abonnement",
            "billing_invoice": "Facture d'abonnement",
            "user_billing": "Abonnement, encaissements",
            "company_billing": "compte propriétaire",
            "integrations": "Intégrations",
            "ai_prompt": "Personnalisation de l'IA",
            "users": "Utilisateurs",
            "companies": "Sociétés",
            "sms": "SMS",
            "logs": "Log serveur",
            "analytics": "Analytique",
            "ai_monitoring": "Suivi de l'agent",
        }
        for name, kwargs in self._get_pages().items():
            response = self.client.get(reverse(f"admin_backoffice:{name}", kwargs=kwargs))
            self.assertEqual(response.status_code, 200, name)
            self.assertNotContains(response, "Mise à jour de la base")
            if name in markers:
                self.assertContains(response, markers[name])

    def test_filters_and_odd_plan_features_do_not_500(self):
        queries = {
            "users": {"q": "pages", "role": "client", "active": "1", "phone": "0"},
            "companies": {"q": "Atelier"},
            "subscriptions": {"q": "Pro", "status": "active"},
            "logs": {"q": "rien", "level": "INFO"},
            "plans": {},
        }
        for name, query in queries.items():
            response = self.client.get(reverse(f"admin_backoffice:{name}"), query)
            self.assertEqual(response.status_code, 200, name)
        edited = self.client.get(reverse("admin_backoffice:plan_edit", kwargs={"pk": self.plan.pk}))
        self.assertEqual(edited.status_code, 200)
        self.assertContains(edited, "Export FEC")

    def test_post_actions_do_not_500(self):
        for name, kwargs, payload in self._post_pages():
            other = self.client if name != "impersonate_start" else Client()
            if name == "impersonate_start":
                other.login(email="pages-admin@rrs.fr", password="password123")
            response = other.post(reverse(f"admin_backoffice:{name}", kwargs=kwargs), payload)
            self.assertNotEqual(response.status_code, 500, name)
            self.assertIn(response.status_code, (200, 302, 403), name)

    def _get_pages(self):
        return {
            "health": {},
            "maintenance_purge": {},
            "seo": {},
            "site_appearance": {},
            "dashboard": {},
            "dashboard_url": {},
            "settings": {},
            "logs": {},
            "analytics": {},
            "companies": {},
            "companies_list": {},
            "company_create": {},
            "company_edit": {"pk": self.company.pk},
            "company_delete": {"pk": self.company.pk},
            "plans": {},
            "plans_list": {},
            "plan_create": {},
            "plan_edit": {"pk": self.plan.pk},
            "plan_delete": {"pk": self.plan.pk},
            "subscriptions": {},
            "subscriptions_list": {},
            "subscription_create": {},
            "subscription_edit": {"pk": self.subscription.pk},
            "subscription_delete": {"pk": self.subscription.pk},
            "billing": {},
            "billing_subscriber": {"pk": self.subscription.pk},
            "billing_invoices": {},
            "billing_invoice": {"pk": self.receipt.pk},
            "user_billing": {"pk": self.client_user.pk},
            "company_billing": {"pk": self.company.pk},
            "users": {},
            "user_create": {},
            "user_edit": {"pk": self.client_user.pk},
            "user_delete": {"pk": self.client_user.pk},
            "ai_monitoring": {},
            "ai_prompt": {},
            "integrations": {},
            "sms": {},
            "sms_template_edit": {"pk": self.sms_template.pk},
            "sms_template_delete": {"pk": self.sms_template.pk},
            "email_templates": {},
            "email_template_edit": {"code": "welcome"},
        }

    def _post_pages(self):
        return [
            ("user_toggle", {"pk": self.client_user.pk}, {}),
            ("user_send_reset", {"pk": self.client_user.pk}, {}),
            ("impersonate_start", {"pk": self.client_user.pk}, {}),
            ("impersonate_stop", {}, {}),
            ("integrations_test", {"code": "insee"}, {}),
            ("sms_test", {"code": "ovh"}, {}),
            ("settings_test", {}, {"action": "einvoicing"}),
            ("ban_ip", {}, {"ip": "198.51.100.10", "reason": "test"}),
            ("unban_ip", {"pk": self.banned_ip.pk}, {}),
        ]


class AdminPagesWithoutBusinessDataTests(TestCase):
    """Listes vides, intégrations sans clé : 200, pas un 500."""

    def setUp(self):
        _staff("empty-admin@rrs.fr")
        self.client.login(email="empty-admin@rrs.fr", password="password123")

    def test_empty_admin_pages(self):
        names = [
            "dashboard", "dashboard_url", "settings", "logs", "analytics", "companies",
            "plans", "subscriptions", "billing", "billing_invoices",
            "users", "ai_monitoring", "ai_prompt",
            "integrations", "sms", "health", "company_create", "plan_create",
            "subscription_create", "user_create", "email_templates",
        ]
        for name in names:
            response = self.client.get(reverse(f"admin_backoffice:{name}"))
            self.assertEqual(response.status_code, 200, name)
            self.assertNotContains(response, "Mise à jour de la base")
        integrations = self.client.get(reverse("admin_backoffice:integrations"))
        self.assertContains(integrations, "Non configurée")
        self.assertContains(integrations, "Disponible sans clé")


class SchemaRepairTests(TransactionTestCase):
    """Colonnes du back-office absentes : la page se répare au lieu de répondre 500."""

    def setUp(self):
        from core import deploy

        deploy._state["ok"] = False
        self.admin = _staff("schema-admin@rrs.fr")
        self.plan = Plan.objects.create(code="pro", name="Pro", price_eur=49)
        self.client.login(email="schema-admin@rrs.fr", password="password123")

    def tearDown(self):
        from core import deploy

        deploy._state["ok"] = False
        deploy.assurer_migrations(force=True)

    def _exec(self, statements):
        from django.db import connection, connections

        with connection.cursor() as cursor:
            for statement in statements:
                try:
                    cursor.execute(statement)
                except Exception as exc:
                    message = str(exc).lower()
                    if "no such column" in message or "no such table" in message:
                        continue
                    raise
        connections.close_all()

    def _drop_backoffice_columns(self):
        self._exec([
            "ALTER TABLE billing_plan DROP COLUMN ai_prompt",
            "ALTER TABLE billing_plan DROP COLUMN description",
            "ALTER TABLE billing_plan DROP COLUMN features",
            "ALTER TABLE billing_plan DROP COLUMN is_active",
            "ALTER TABLE billing_plan DROP COLUMN max_companies",
            "ALTER TABLE billing_plan DROP COLUMN max_invoices_month",
            "ALTER TABLE billing_plan DROP COLUMN max_ai_requests_month",
            "ALTER TABLE admin_backoffice_siteconfiguration DROP COLUMN ai_system_prompt",
        ])

    def _drop_extension_tables(self):
        self._exec([
            "DROP TABLE admin_backoffice_smsmessage",
            "DROP TABLE admin_backoffice_smstemplate",
            "DROP TABLE admin_backoffice_smsproviderconfig",
            "DROP TABLE admin_backoffice_smssettings",
        ])

    def test_pages_recover_when_migrations_are_marked_applied_but_columns_are_missing(self):
        self._drop_backoffice_columns()
        plans = self.client.get(reverse("admin_backoffice:plans"))
        self.assertEqual(plans.status_code, 200)
        self.assertContains(plans, "Forfaits")
        self.assertContains(plans, "Pro")
        for name, marker in (
            ("subscriptions", "Abonnements"),
            ("settings", "Paramètres"),
            ("integrations", "Intégrations"),
            ("ai_prompt", "Personnalisation de l'IA"),
            ("sms", "SMS"),
        ):
            page = self.client.get(reverse(f"admin_backoffice:{name}"))
            self.assertEqual(page.status_code, 200, name)
            self.assertContains(page, marker)

    def test_pages_recover_when_migrations_were_never_recorded(self):
        from django.db.migrations.recorder import MigrationRecorder

        self._drop_backoffice_columns()
        self._drop_extension_tables()
        MigrationRecorder.Migration.objects.filter(
            app__in=["billing", "admin_backoffice"],
            name="0002_backoffice_extensions",
        ).delete()
        page = self.client.get(reverse("admin_backoffice:plans"))
        self.assertEqual(page.status_code, 200)
        self.assertContains(page, "Pro")
        settings_page = self.client.get(reverse("admin_backoffice:settings"))
        self.assertEqual(settings_page.status_code, 200)
        self.assertContains(settings_page, "Paramètres")

    def test_banking_rule_auto_post_column_is_healed(self):
        """Migration 0007 notée appliquée mais colonne absente (prod Neon)."""
        from django.db import connection

        from core import deploy

        self._exec(["ALTER TABLE banking_bankrule DROP COLUMN auto_post"])
        self.assertFalse(deploy.schema_ready())
        self.assertTrue(deploy.assurer_migrations(force=True))
        with connection.cursor() as cursor:
            columns = {
                column.name
                for column in connection.introspection.get_table_description(
                    cursor, "banking_bankrule"
                )
            }
        self.assertIn("auto_post", columns)


class EmailTemplateAdminTests(TestCase):
    """Les modèles d'email sont éditables et réellement utilisés."""

    def setUp(self):
        self.staff = _staff("emails-admin@rrs.fr")
        self.client_user = User.objects.create_user(email="emails-client@rrs.fr")
        self.client.login(email="emails-admin@rrs.fr", password="password123")

    def test_staff_can_list_and_open_defaults(self):
        listing = self.client.get(reverse("admin_backoffice:email_templates"))
        self.assertEqual(listing.status_code, 200)
        self.assertContains(listing, "Bienvenue")
        self.assertContains(listing, "Confirmation d")
        self.assertContains(listing, "Mot de passe oublié")
        edit = self.client.get(
            reverse("admin_backoffice:email_template_edit", kwargs={"code": "welcome"})
        )
        self.assertEqual(edit.status_code, 200)
        self.assertContains(edit, "Bienvenue sur")
        self.assertContains(edit, "Texte par défaut")

    def test_saved_customization_is_used_for_real_sends(self):
        from django.core import mail

        from admin_backoffice.email_templates import render_email, send_template_email
        from admin_backoffice.models import EmailTemplate

        response = self.client.post(
            reverse("admin_backoffice:email_template_edit", kwargs={"code": "welcome"}),
            {
                "subject": "Bienvenue chez {app_name}",
                "body": "Bonjour {name}, votre société {company_name} est prête.\n\n{contact_block}",
            },
        )
        self.assertEqual(response.status_code, 302)
        saved = EmailTemplate.objects.get(code="welcome")
        self.assertEqual(saved.updated_by, self.staff)
        subject, body = render_email("welcome", {
            "name": "Camille",
            "company_name": "Atelier Camille",
        })
        self.assertEqual(subject, "Bienvenue chez Road Runner Solutions")
        self.assertIn("Atelier Camille", body)
        send_template_email("welcome", "camille@example.fr", {
            "name": "Camille",
            "company_name": "Atelier Camille",
        })
        self.assertEqual(len(mail.outbox), 1)
        self.assertIn("Atelier Camille", mail.outbox[0].body)

    def test_reset_restores_the_default_text(self):
        from admin_backoffice.email_templates import render_email, template_values
        from admin_backoffice.models import EmailTemplate

        EmailTemplate.objects.create(code="welcome", subject="Perso", body="Corps perso")
        response = self.client.post(
            reverse("admin_backoffice:email_template_edit", kwargs={"code": "welcome"}),
            {"action": "reset"},
        )
        self.assertEqual(response.status_code, 302)
        self.assertFalse(EmailTemplate.objects.filter(code="welcome").exists())
        self.assertFalse(template_values("welcome")[2])
        subject, body = render_email("welcome", {"name": "Camille"})
        self.assertIn("Road Runner Solutions", subject)
        self.assertNotEqual(body, "Corps perso")

    def test_client_is_rejected_on_light_and_dark_routes(self):
        self.client.logout()
        self.client.force_login(self.client_user)
        for url in (
            "/admin-backoffice/emails/",
            "/dark/admin-backoffice/emails/",
            "/admin-backoffice/emails/welcome/",
            "/dark/admin-backoffice/emails/welcome/",
        ):
            self.assertEqual(self.client.get(url).status_code, 403, url)

    def test_contact_settings_are_saved_and_used_on_legal_notice(self):
        from admin_backoffice.models import SiteConfiguration

        payload = {
            "site_name": "Road Runner Solutions",
            "contact_address": "12 rue des Artisans, 69000 Lyon",
            "contact_phone": "04 72 00 00 00",
            "contact_email": "bonjour@roadrunner.fr",
            "smtp_host": "smtp.gmail.com",
            "smtp_port": "587",
            "smtp_user": "mailer@roadrunner.fr",
            "smtp_password": "",
            "email_from": "no-reply@roadrunner.fr",
            "stripe_secret_key": "",
            "stripe_publishable_key": "",
            "stripe_webhook_secret": "",
            "llm_base_url": "",
            "llm_model": "",
            "llm_api_key": "",
            "xai_api_key": "",
            "xai_text_model": "",
            "xai_voice_model": "",
            "xai_voice": "",
            "ai_text_provider": "qwen",
            "insee_api_key": "",
        }
        response = self.client.post(reverse("admin_backoffice:settings"), payload)
        self.assertEqual(response.status_code, 302)
        config = SiteConfiguration.objects.get(pk=1)
        self.assertEqual(config.contact_phone, "04 72 00 00 00")
        page = self.client.get(reverse("legal_notice"))
        self.assertContains(page, "12 rue des Artisans")
        self.assertContains(page, "bonjour@roadrunner.fr")

class SettingsAiModelsEndpointTests(TestCase):
    """Le back-office liste les modèles réels de l'API choisie."""

    def setUp(self):
        self.admin = User.objects.create_user(
            email="models-admin@rrs.fr", is_staff=True, is_superuser=True
        )
        self.user = User.objects.create_user(email="models-user@rrs.fr")

    def test_requires_staff(self):
        self.client.force_login(self.user)
        response = self.client.post(reverse("admin_backoffice:settings_ai_models"), {"provider": "ollama"})
        self.assertIn(response.status_code, (302, 403))

    def test_lists_models(self):
        from unittest.mock import patch

        self.client.force_login(self.admin)
        with patch(
            "admin_backoffice.views.list_ai_models",
            return_value={"models": ["llama3.1:8b", "qwen2.5:7b"], "source": "ollama", "base": "http://localhost:11434/v1"},
        ) as fake:
            response = self.client.post(
                reverse("admin_backoffice:settings_ai_models"),
                {"provider": "ollama", "base": "http://localhost:11434/v1"},
            )
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertTrue(data["ok"])
        self.assertEqual(data["provider"], "ollama")
        self.assertEqual(data["models"], ["llama3.1:8b", "qwen2.5:7b"])
        self.assertEqual(data["source"], "ollama")
        fake.assert_called_once()

    def test_providers_error_message(self):
        from unittest.mock import patch

        self.client.force_login(self.admin)
        with patch(
            "admin_backoffice.views.list_ai_models",
            side_effect=ValueError("http://localhost:11434/v1/models : connection refused"),
        ):
            response = self.client.post(
                reverse("admin_backoffice:settings_ai_models"),
                {"provider": "ollama", "base": "http://localhost:11434/v1"},
            )
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertFalse(data["ok"])
        self.assertIn("connection refused", data["message"])

    def test_settings_page_lists_ollama(self):
        self.client.force_login(self.admin)
        response = self.client.get(reverse("admin_backoffice:settings"))
        self.assertEqual(response.status_code, 200)
        content = response.content.decode()
        self.assertIn("Ollama (local)", content)
        self.assertIn("ai-models-button", content)
        self.assertIn("settings/ai/modeles", content)


class ElevenLabsVoiceSyncTests(TestCase):
    """L'agent ElevenLabs porte l'appel vocal et embarque les outils RRS."""

    def setUp(self):
        self.admin = User.objects.create_user(
            email="eleven-admin@rrs.fr", is_staff=True, is_superuser=True
        )
        self.client.force_login(self.admin)

    def test_sync_requires_key(self):
        response = self.client.post(reverse("admin_backoffice:settings_ai_voice_sync"), {})
        self.assertEqual(response.status_code, 200)
        self.assertFalse(response.json()["ok"])
        self.assertIn("clé API ElevenLabs", response.json()["message"])

    def test_sync_creates_and_attaches_tools(self):
        from unittest.mock import patch

        SiteConfiguration.objects.update_or_create(
            id=1, defaults={"elevenlabs_api_key": "key-el", "voice_call_provider": "elevenlabs"}
        )
        with patch(
            "ai.providers.elevenlabs_sync_tools",
            return_value={"agent_id": "agent_123", "created": ["get_balance"], "attached": 4},
        ) as fake:
            response = self.client.post(reverse("admin_backoffice:settings_ai_voice_sync"), {})
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertTrue(data["ok"])
        self.assertEqual(data["agent_id"], "agent_123")
        self.assertEqual(data["tools_created"], 1)
        config = SiteConfiguration.objects.get(pk=1)
        self.assertEqual(config.elevenlabs_agent_id, "agent_123")
        fake.assert_called_once()

    def test_session_falls_back_to_xai_when_elevenlabs_unconfigured(self):
        from unittest.mock import patch
        from django.test import override_settings

        SiteConfiguration.objects.update_or_create(
            id=1,
            defaults={
                "voice_call_provider": "elevenlabs",
                "xai_api_key": "xai",
                "llm_api_key": "",
                "llm_base_url": "",
            },
        )
        with override_settings(ELEVENLABS_API_KEY=""):
            with patch("ai.views._mint_secret") as mint:
                mint.return_value = ({"token": "tok", "expires_at": None}, None)
                response = self.client.post(reverse("voice_session"), {})
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertEqual(data["provider"], "xai")
        self.assertIn("ElevenLabs", data.get("notice", ""))

    def test_session_503_when_nothing_configured(self):
        from django.test import override_settings

        SiteConfiguration.objects.update_or_create(
            id=1, defaults={"voice_call_provider": "elevenlabs"}
        )
        with override_settings(XAI_API_KEY="", ELEVENLABS_API_KEY=""):
            response = self.client.post(reverse("voice_session"), {})
        self.assertEqual(response.status_code, 503)
        self.assertIn("ElevenLabs non configuré", response.json()["message"])
