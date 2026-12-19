from django.core.management import call_command
from django.test import TestCase
from django.urls import reverse

from helpdesk.models import ROLE_CUSTOMER, ROLE_TECHNICIAN, User
from helpdesk.tests.helpers import (
    CUSTOMER_PASSWORD,
    TECH_PASSWORD,
    login_through_form,
    make_customer,
    make_technician,
    open_sample_ticket,
)


class PublicPageTests(TestCase):
    def test_home_page_is_visible_when_logged_out(self):
        response = self.client.get(reverse("home"))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Help-Desk Hub")
        self.assertContains(response, "Help Desk Customer")
        self.assertContains(response, "Technician")

    def test_login_page_shows_demo_accounts(self):
        response = self.client.get(reverse("login"))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "technician1")
        self.assertContains(response, "customer1")

    def test_protected_pages_redirect_anonymous_users_to_login(self):
        protected = [
            "dashboard",
            "ticket_list",
            "ticket_create",
            "category_list",
            "reports",
        ]
        for name in protected:
            with self.subTest(page=name):
                response = self.client.get(reverse(name))
                self.assertEqual(response.status_code, 302)
                self.assertIn(reverse("login"), response["Location"])

    def test_anonymous_ticket_detail_redirects_to_login(self):
        customer = make_customer()
        ticket = open_sample_ticket(customer)
        response = self.client.get(reverse("ticket_detail", args=[ticket.pk]))
        self.assertEqual(response.status_code, 302)
        self.assertIn(reverse("login"), response["Location"])


class RegistrationTests(TestCase):
    def test_customer_can_register_then_log_in(self):
        response = self.client.post(
            reverse("register"),
            {
                "username": "newcustomer",
                "email": "newcustomer@example.com",
                "password": CUSTOMER_PASSWORD,
                "role": ROLE_CUSTOMER,
            },
        )
        self.assertRedirects(response, reverse("login"))
        user = User.objects.get(username="newcustomer")
        self.assertEqual(user.role, ROLE_CUSTOMER)
        self.assertTrue(user.check_password(CUSTOMER_PASSWORD))
        self.assertNotEqual(user.password, CUSTOMER_PASSWORD)

        login = login_through_form(self.client, "newcustomer", CUSTOMER_PASSWORD)
        self.assertRedirects(login, reverse("dashboard"))
        dashboard = self.client.get(reverse("dashboard"))
        self.assertContains(dashboard, "Your tickets")

    def test_technician_can_register(self):
        response = self.client.post(
            reverse("register"),
            {
                "username": "newtech",
                "email": "newtech@example.com",
                "password": TECH_PASSWORD,
                "role": ROLE_TECHNICIAN,
            },
        )
        self.assertRedirects(response, reverse("login"))
        user = User.objects.get(username="newtech")
        self.assertEqual(user.role, ROLE_TECHNICIAN)
        login_through_form(self.client, "newtech", TECH_PASSWORD)
        dashboard = self.client.get(reverse("dashboard"))
        self.assertContains(dashboard, "Queue")

    def test_register_strips_username_and_normalizes_email(self):
        self.client.post(
            reverse("register"),
            {
                "username": "  spaced  ",
                "email": "Spaced.User@Example.COM",
                "password": CUSTOMER_PASSWORD,
                "role": ROLE_CUSTOMER,
            },
        )
        user = User.objects.get(username="spaced")
        self.assertEqual(user.email, "Spaced.User@example.com")

    def test_duplicate_username_is_rejected(self):
        make_customer(username="ada")
        response = self.client.post(
            reverse("register"),
            {
                "username": "ADA",
                "email": "other@example.com",
                "password": CUSTOMER_PASSWORD,
                "role": ROLE_CUSTOMER,
            },
        )
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "That username is already taken.")
        self.assertFalse(User.objects.filter(email="other@example.com").exists())

    def test_duplicate_email_is_rejected(self):
        make_customer(username="ada", email="ada@example.com")
        response = self.client.post(
            reverse("register"),
            {
                "username": "other",
                "email": "ADA@example.com",
                "password": CUSTOMER_PASSWORD,
                "role": ROLE_CUSTOMER,
            },
        )
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "That email is already registered.")
        self.assertFalse(User.objects.filter(username="other").exists())

    def test_short_common_password_is_accepted(self):
        response = self.client.post(
            reverse("register"),
            {
                "username": "weak",
                "email": "weak@example.com",
                "password": "password",
                "role": ROLE_CUSTOMER,
            },
        )
        self.assertRedirects(response, reverse("login"))
        user = User.objects.get(username="weak")
        self.assertTrue(user.check_password("password"))

    def test_logged_in_user_is_sent_away_from_register(self):
        customer = make_customer()
        self.client.force_login(customer)
        response = self.client.get(reverse("register"))
        self.assertRedirects(response, reverse("dashboard"))


class LoginLogoutTests(TestCase):
    def setUp(self):
        self.customer = make_customer()
        self.technician = make_technician()

    def test_customer_login_lands_on_dashboard(self):
        response = login_through_form(self.client, "ada", CUSTOMER_PASSWORD)
        self.assertRedirects(response, reverse("dashboard"))
        dashboard = self.client.get(reverse("dashboard"))
        self.assertContains(dashboard, "ada")
        self.assertContains(dashboard, ROLE_CUSTOMER)

    def test_technician_login_lands_on_queue_dashboard(self):
        response = login_through_form(self.client, "linus", TECH_PASSWORD)
        self.assertRedirects(response, reverse("dashboard"))
        dashboard = self.client.get(reverse("dashboard"))
        self.assertContains(dashboard, "Queue")
        self.assertContains(dashboard, "Reports")

    def test_wrong_password_stays_on_login_page(self):
        response = login_through_form(self.client, "ada", "WrongPass!1")
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Log in")
        dashboard = self.client.get(reverse("dashboard"))
        self.assertEqual(dashboard.status_code, 302)

    def test_inactive_user_cannot_log_in(self):
        self.customer.is_active = False
        self.customer.save(update_fields=["is_active"])
        response = login_through_form(self.client, "ada", CUSTOMER_PASSWORD)
        self.assertEqual(response.status_code, 200)
        dashboard = self.client.get(reverse("dashboard"))
        self.assertEqual(dashboard.status_code, 302)

    def test_logged_in_user_visiting_home_or_login_goes_to_dashboard(self):
        self.client.force_login(self.customer)
        self.assertRedirects(self.client.get(reverse("home")), reverse("dashboard"))
        self.assertRedirects(self.client.get(reverse("login")), reverse("dashboard"))

    def test_logout_ends_the_session(self):
        self.client.force_login(self.customer)
        response = self.client.post(reverse("logout"))
        self.assertRedirects(response, reverse("home"))
        dashboard = self.client.get(reverse("dashboard"))
        self.assertEqual(dashboard.status_code, 302)
        self.assertIn(reverse("login"), dashboard["Location"])


class SeedCommandTests(TestCase):
    def test_seed_creates_demo_logins_and_is_safe_to_rerun(self):
        call_command("seed_helpdesk")
        self.assertTrue(User.objects.filter(username="technician1", role=ROLE_TECHNICIAN).exists())
        self.assertTrue(User.objects.filter(username="customer1", role=ROLE_CUSTOMER).exists())
        self.assertTrue(self.client.login(username="technician1", password=TECH_PASSWORD))
        self.client.logout()
        self.assertTrue(self.client.login(username="customer1", password=CUSTOMER_PASSWORD))
        call_command("seed_helpdesk")
        self.assertEqual(User.objects.filter(username="technician1").count(), 1)
        self.assertEqual(User.objects.filter(username="customer1").count(), 1)
