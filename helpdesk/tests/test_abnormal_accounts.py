from django.core.exceptions import PermissionDenied
from django.test import Client, TestCase
from django.urls import reverse

from helpdesk.models import ROLE_CUSTOMER, ROLE_TECHNICIAN, User
from helpdesk.services import add_comment, ticket_kpis, update_ticket
from helpdesk.tests.helpers import (
    CUSTOMER_PASSWORD,
    TECH_PASSWORD,
    category_named,
    login_through_form,
    make_customer,
    make_technician,
    open_sample_ticket,
    ticket_update_payload,
)


class InactiveAccountTests(TestCase):
    def setUp(self):
        self.customer = make_customer()
        self.technician = make_technician()
        self.ticket = open_sample_ticket(self.customer)

    def test_inactive_technician_cannot_log_in(self):
        self.technician.is_active = False
        self.technician.save(update_fields=["is_active"])
        response = login_through_form(self.client, "linus", TECH_PASSWORD)
        self.assertEqual(response.status_code, 200)
        self.assertFalse(self.client.session.get("_auth_user_id"))

    def test_inactive_customer_session_cannot_open_the_dashboard(self):
        self.client.force_login(self.customer)
        self.customer.is_active = False
        self.customer.save(update_fields=["is_active"])
        response = self.client.get(reverse("dashboard"))
        self.assertEqual(response.status_code, 302)
        self.assertIn(reverse("login"), response["Location"])

    def test_inactive_technician_session_cannot_open_reports(self):
        self.client.force_login(self.technician)
        self.technician.is_active = False
        self.technician.save(update_fields=["is_active"])
        response = self.client.get(reverse("reports"))
        self.assertEqual(response.status_code, 302)
        self.assertIn(reverse("login"), response["Location"])

    def test_inactive_technician_cannot_open_admin(self):
        self.technician.is_active = False
        self.technician.save(update_fields=["is_active"])
        self.client.force_login(self.technician)
        response = self.client.get("/admin/")
        self.assertEqual(response.status_code, 302)
        self.assertIn("/admin/login/", response["Location"])

    def test_inactive_technician_has_no_permissions(self):
        self.technician.is_active = False
        self.technician.save(update_fields=["is_active"])
        self.assertFalse(self.technician.has_perm("helpdesk.change_ticket"))
        self.assertFalse(self.technician.has_module_perms("helpdesk"))

    def test_deactivated_customer_tickets_stay_visible_to_technicians(self):
        self.customer.is_active = False
        self.customer.save(update_fields=["is_active"])
        self.client.force_login(self.technician)
        listing = self.client.get(reverse("ticket_list"))
        self.assertContains(listing, self.ticket.title)
        detail = self.client.get(self.ticket.get_absolute_url())
        self.assertEqual(detail.status_code, 200)
        self.assertContains(detail, self.customer.username)

    def test_inactive_assigned_technician_still_appears_on_the_ticket(self):
        self.ticket.assigned_technician = self.technician
        self.ticket.save(update_fields=["assigned_technician"])
        self.technician.is_active = False
        self.technician.save(update_fields=["is_active"])
        other = make_technician(username="margaret")
        self.client.force_login(other)
        detail = self.client.get(self.ticket.get_absolute_url())
        self.assertContains(detail, "linus")
        choices = detail.context["update_form"].fields["assigned_technician"].queryset
        self.assertNotIn(self.technician, choices)

    def test_inactive_technician_is_omitted_from_report_rows(self):
        self.ticket.assigned_technician = self.technician
        self.ticket.save(update_fields=["assigned_technician"])
        self.technician.is_active = False
        self.technician.save(update_fields=["is_active"])
        labels = [row["label"] for row in ticket_kpis()["technician_rows"]]
        self.assertNotIn("linus", labels)


class SuperuserAccountTests(TestCase):
    def test_superuser_is_an_active_technician(self):
        admin = User.objects.create_superuser(
            username="root",
            email="root@example.com",
            password=TECH_PASSWORD,
        )
        self.assertEqual(admin.role, ROLE_TECHNICIAN)
        self.assertTrue(admin.is_active)
        self.assertTrue(admin.is_staff)
        self.assertTrue(admin.is_technician)

    def test_superuser_can_use_technician_pages(self):
        admin = User.objects.create_superuser(
            username="root",
            email="root@example.com",
            password=TECH_PASSWORD,
        )
        customer = make_customer()
        ticket = open_sample_ticket(customer)
        self.assertTrue(self.client.login(username="root", password=TECH_PASSWORD))
        self.assertEqual(self.client.get(reverse("reports")).status_code, 200)
        self.assertEqual(self.client.get("/admin/").status_code, 200)
        listing = self.client.get(reverse("ticket_list"))
        self.assertContains(listing, ticket.title)
        response = self.client.post(
            ticket.get_absolute_url(),
            ticket_update_payload(
                ticket,
                assigned_technician=admin.pk,
                status="In Progress",
                note="Superuser took the ticket.",
            ),
        )
        self.assertRedirects(response, ticket.get_absolute_url())
        ticket.refresh_from_db()
        self.assertEqual(ticket.assigned_technician, admin)

    def test_superuser_cannot_be_created_with_the_customer_role(self):
        with self.assertRaises(ValueError):
            User.objects.create_superuser(
                username="badroot",
                email="badroot@example.com",
                password=TECH_PASSWORD,
                role=ROLE_CUSTOMER,
            )
        self.assertFalse(User.objects.filter(username="badroot").exists())

    def test_superuser_cannot_be_created_inactive(self):
        with self.assertRaises(ValueError):
            User.objects.create_superuser(
                username="sleeproot",
                email="sleeproot@example.com",
                password=TECH_PASSWORD,
                is_active=False,
            )
        self.assertFalse(User.objects.filter(username="sleeproot").exists())


class UnusualRegistrationAndLoginTests(TestCase):
    def test_register_rejects_an_unknown_role(self):
        response = self.client.post(
            reverse("register"),
            {
                "username": "manager",
                "email": "manager@example.com",
                "password": CUSTOMER_PASSWORD,
                "role": "Manager",
            },
        )
        self.assertEqual(response.status_code, 200)
        self.assertFalse(User.objects.filter(username="manager").exists())

    def test_register_rejects_a_missing_role(self):
        response = self.client.post(
            reverse("register"),
            {
                "username": "norole",
                "email": "norole@example.com",
                "password": CUSTOMER_PASSWORD,
            },
        )
        self.assertEqual(response.status_code, 200)
        self.assertFalse(User.objects.filter(username="norole").exists())

    def test_register_rejects_an_invalid_email(self):
        response = self.client.post(
            reverse("register"),
            {
                "username": "bademail",
                "email": "not-an-email",
                "password": CUSTOMER_PASSWORD,
                "role": ROLE_CUSTOMER,
            },
        )
        self.assertEqual(response.status_code, 200)
        self.assertFalse(User.objects.filter(username="bademail").exists())

    def test_register_rejects_a_username_longer_than_150_characters(self):
        response = self.client.post(
            reverse("register"),
            {
                "username": "u" * 151,
                "email": "longname@example.com",
                "password": CUSTOMER_PASSWORD,
                "role": ROLE_CUSTOMER,
            },
        )
        self.assertEqual(response.status_code, 200)
        self.assertFalse(User.objects.filter(email="longname@example.com").exists())

    def test_register_accepts_a_username_of_150_characters(self):
        username = "u" * 150
        response = self.client.post(
            reverse("register"),
            {
                "username": username,
                "email": "maxname@example.com",
                "password": CUSTOMER_PASSWORD,
                "role": ROLE_CUSTOMER,
            },
        )
        self.assertRedirects(response, reverse("login"))
        self.assertTrue(User.objects.filter(username=username).exists())

    def test_register_rejects_a_blank_username(self):
        response = self.client.post(
            reverse("register"),
            {
                "username": "   ",
                "email": "blankname@example.com",
                "password": CUSTOMER_PASSWORD,
                "role": ROLE_CUSTOMER,
            },
        )
        self.assertEqual(response.status_code, 200)
        self.assertFalse(User.objects.filter(email="blankname@example.com").exists())

    def test_register_accepts_a_short_password(self):
        response = self.client.post(
            reverse("register"),
            {
                "username": "shortpw",
                "email": "shortpw@example.com",
                "password": "Ab1!",
                "role": ROLE_CUSTOMER,
            },
        )
        self.assertRedirects(response, reverse("login"))
        self.assertTrue(User.objects.get(username="shortpw").check_password("Ab1!"))

    def test_register_accepts_a_numeric_password(self):
        response = self.client.post(
            reverse("register"),
            {
                "username": "numpw",
                "email": "numpw@example.com",
                "password": "12345678",
                "role": ROLE_CUSTOMER,
            },
        )
        self.assertRedirects(response, reverse("login"))
        self.assertTrue(User.objects.get(username="numpw").check_password("12345678"))

    def test_register_accepts_a_password_that_matches_the_username(self):
        response = self.client.post(
            reverse("register"),
            {
                "username": "HelpDeskUser",
                "email": "similar@example.com",
                "password": "HelpDeskUser",
                "role": ROLE_CUSTOMER,
            },
        )
        self.assertRedirects(response, reverse("login"))
        self.assertTrue(User.objects.filter(username="HelpDeskUser").exists())

    def test_customer_cannot_take_a_technicians_username_or_email(self):
        make_technician(username="linus", email="linus@example.com")
        username_clash = self.client.post(
            reverse("register"),
            {
                "username": "linus",
                "email": "other@example.com",
                "password": CUSTOMER_PASSWORD,
                "role": ROLE_CUSTOMER,
            },
        )
        email_clash = self.client.post(
            reverse("register"),
            {
                "username": "other",
                "email": "linus@example.com",
                "password": CUSTOMER_PASSWORD,
                "role": ROLE_CUSTOMER,
            },
        )
        self.assertEqual(username_clash.status_code, 200)
        self.assertEqual(email_clash.status_code, 200)
        self.assertFalse(User.objects.filter(username="other").exists())
        self.assertEqual(User.objects.filter(username="linus").count(), 1)

    def test_login_rejects_an_unknown_username(self):
        response = login_through_form(self.client, "nobody", CUSTOMER_PASSWORD)
        self.assertEqual(response.status_code, 200)
        self.assertFalse(self.client.session.get("_auth_user_id"))

    def test_login_rejects_empty_credentials(self):
        response = login_through_form(self.client, "", "")
        self.assertEqual(response.status_code, 200)
        self.assertFalse(self.client.session.get("_auth_user_id"))

    def test_login_username_is_case_sensitive(self):
        make_customer(username="ada")
        response = login_through_form(self.client, "ADA", CUSTOMER_PASSWORD)
        self.assertEqual(response.status_code, 200)
        self.assertFalse(self.client.session.get("_auth_user_id"))

    def test_login_strips_spaces_around_the_username(self):
        make_customer(username="ada")
        response = login_through_form(self.client, "  ada  ", CUSTOMER_PASSWORD)
        self.assertRedirects(response, reverse("dashboard"))

    def test_get_logout_is_not_allowed(self):
        customer = make_customer()
        self.client.force_login(customer)
        response = self.client.get(reverse("logout"))
        self.assertEqual(response.status_code, 405)
        dashboard = self.client.get(reverse("dashboard"))
        self.assertEqual(dashboard.status_code, 200)

    def test_login_without_csrf_token_is_rejected(self):
        make_customer(username="ada")
        client = Client(enforce_csrf_checks=True)
        response = client.post(
            reverse("login"),
            {"username": "ada", "password": CUSTOMER_PASSWORD},
        )
        self.assertEqual(response.status_code, 403)

    def test_login_next_sends_a_customer_to_reports_and_then_denies_access(self):
        make_customer(username="ada")
        response = self.client.post(
            reverse("login") + "?next=/reports/",
            {"username": "ada", "password": CUSTOMER_PASSWORD},
        )
        self.assertRedirects(response, "/reports/", fetch_redirect_response=False)
        denied = self.client.get("/reports/")
        self.assertEqual(denied.status_code, 403)

    def test_login_next_sends_a_technician_to_reports(self):
        make_technician()
        response = self.client.post(
            reverse("login") + "?next=/reports/",
            {"username": "linus", "password": TECH_PASSWORD},
        )
        self.assertRedirects(response, "/reports/")

    def test_anonymous_post_cannot_create_a_ticket(self):
        category = category_named("Hardware")
        response = self.client.post(
            reverse("ticket_create"),
            {
                "title": "Anonymous ticket",
                "description": "Should not be saved.",
                "category": category.pk,
                "priority": "Low",
            },
        )
        self.assertEqual(response.status_code, 302)
        self.assertIn(reverse("login"), response["Location"])
        self.assertFalse(self.client.session.get("_auth_user_id"))
        from helpdesk.models import Ticket

        self.assertFalse(Ticket.objects.filter(title="Anonymous ticket").exists())

    def test_create_user_requires_username_and_email(self):
        with self.assertRaises(ValueError):
            User.objects.create_user(
                username="",
                email="nouser@example.com",
                password=CUSTOMER_PASSWORD,
                role=ROLE_CUSTOMER,
            )
        with self.assertRaises(ValueError):
            User.objects.create_user(
                username="noemail",
                email="",
                password=CUSTOMER_PASSWORD,
                role=ROLE_CUSTOMER,
            )

    def test_create_user_strips_username_and_normalizes_email(self):
        user = User.objects.create_user(
            username="  pat  ",
            email="Pat.Lee@Example.COM",
            password=CUSTOMER_PASSWORD,
            role=ROLE_CUSTOMER,
        )
        self.assertEqual(user.username, "pat")
        self.assertEqual(user.email, "Pat.Lee@example.com")

    def test_customer_account_has_no_staff_permissions(self):
        customer = make_customer()
        self.assertFalse(customer.is_staff)
        self.assertFalse(customer.has_perm("helpdesk.view_ticket"))
        self.assertFalse(customer.has_module_perms("helpdesk"))

    def test_service_layer_blocks_a_customer_from_updating_or_commenting_on_another_ticket(self):
        owner = make_customer(username="ada")
        stranger = make_customer(username="grace")
        ticket = open_sample_ticket(owner)
        with self.assertRaises(PermissionDenied):
            update_ticket(
                ticket=ticket,
                editor=owner,
                title=ticket.title,
                description=ticket.description,
                category=ticket.category,
                priority=ticket.priority,
                status=ticket.status,
                assigned_technician=None,
                note="",
            )
        with self.assertRaises(PermissionDenied):
            add_comment(ticket=ticket, author=stranger, body="Let me in.")
        self.assertEqual(ticket.comments.count(), 0)
