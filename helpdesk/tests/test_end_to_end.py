from django.test import TestCase
from django.urls import reverse

from helpdesk.models import ROLE_CUSTOMER, ROLE_TECHNICIAN, STATUS_CLOSED, STATUS_IN_PROGRESS, STATUS_RESOLVED, Ticket, User
from helpdesk.tests.helpers import CUSTOMER_PASSWORD, TECH_PASSWORD, category_named, login_through_form, ticket_update_payload


class FullSupportWorkflowTests(TestCase):
    def test_customer_opens_a_ticket_and_technician_resolves_it(self):
        hardware = category_named("Hardware", "Devices")

        register_customer = self.client.post(
            reverse("register"),
            {
                "username": "student",
                "email": "student@example.com",
                "password": CUSTOMER_PASSWORD,
                "role": ROLE_CUSTOMER,
            },
        )
        self.assertRedirects(register_customer, reverse("login"))

        register_tech = self.client.post(
            reverse("register"),
            {
                "username": "helpdesk",
                "email": "helpdesk@example.com",
                "password": TECH_PASSWORD,
                "role": ROLE_TECHNICIAN,
            },
        )
        self.assertRedirects(register_tech, reverse("login"))

        login_through_form(self.client, "student", CUSTOMER_PASSWORD)
        created = self.client.post(
            reverse("ticket_create"),
            {
                "title": "Classroom projector has no image",
                "description": "The HDMI light is on, but the screen stays blue.",
                "category": hardware.pk,
                "priority": "High",
            },
        )
        ticket = Ticket.objects.get(title="Classroom projector has no image")
        self.assertRedirects(created, ticket.get_absolute_url())

        customer_comment = self.client.post(
            ticket.get_absolute_url(),
            {"add_comment": "1", "body": "This is needed before the 2pm lecture."},
        )
        self.assertRedirects(customer_comment, ticket.get_absolute_url())
        self.client.post(reverse("logout"))

        login_through_form(self.client, "helpdesk", TECH_PASSWORD)
        queue = self.client.get(reverse("ticket_list"))
        self.assertContains(queue, "Classroom projector has no image")
        self.assertContains(queue, "student")

        technician = User.objects.get(username="helpdesk")
        assigned = self.client.post(
            ticket.get_absolute_url(),
            ticket_update_payload(
                ticket,
                status=STATUS_IN_PROGRESS,
                assigned_technician=technician.pk,
                note="Checking the HDMI cable and input source.",
            ),
        )
        self.assertRedirects(assigned, ticket.get_absolute_url())

        tech_comment = self.client.post(
            ticket.get_absolute_url(),
            {"add_comment": "1", "body": "Please leave the projector powered on."},
        )
        self.assertRedirects(tech_comment, ticket.get_absolute_url())

        resolved = self.client.post(
            ticket.get_absolute_url(),
            ticket_update_payload(
                ticket,
                status=STATUS_RESOLVED,
                assigned_technician=technician.pk,
                note="Reseated the HDMI cable.",
            ),
        )
        self.assertRedirects(resolved, ticket.get_absolute_url())
        ticket.refresh_from_db()
        self.assertEqual(ticket.status, STATUS_RESOLVED)
        self.assertEqual(ticket.assigned_technician, technician)
        self.assertIsNotNone(ticket.resolved_at)

        reports = self.client.get(reverse("reports"))
        self.assertEqual(reports.context["kpis"]["resolved"], 1)
        self.assertIsNotNone(reports.context["kpis"]["average_hours"])
        self.client.post(reverse("logout"))

        login_through_form(self.client, "student", CUSTOMER_PASSWORD)
        detail = self.client.get(ticket.get_absolute_url())
        self.assertContains(detail, "Resolved")
        self.assertContains(detail, "helpdesk")
        self.assertContains(detail, "This is needed before the 2pm lecture.")
        self.assertContains(detail, "Please leave the projector powered on.")
        self.assertContains(detail, "Reseated the HDMI cable.")
        self.assertNotContains(detail, "Update ticket")

        follow_up = self.client.post(
            ticket.get_absolute_url(),
            {"add_comment": "1", "body": "Image is back. Thank you."},
        )
        self.assertRedirects(follow_up, ticket.get_absolute_url())
        self.client.post(reverse("logout"))

        login_through_form(self.client, "helpdesk", TECH_PASSWORD)
        closed = self.client.post(
            ticket.get_absolute_url(),
            ticket_update_payload(
                ticket,
                status=STATUS_CLOSED,
                assigned_technician=technician.pk,
                note="Customer confirmed the projector works.",
            ),
        )
        self.assertRedirects(closed, ticket.get_absolute_url())
        ticket.refresh_from_db()
        self.assertEqual(ticket.status, STATUS_CLOSED)
        self.assertEqual(ticket.comments.count(), 3)
        self.assertEqual(
            list(ticket.status_history.values_list("new_status", flat=True)),
            ["Open", STATUS_IN_PROGRESS, STATUS_RESOLVED, STATUS_CLOSED],
        )

        listing = self.client.get(reverse("ticket_list"), {"status": STATUS_CLOSED})
        self.assertContains(listing, "Classroom projector has no image")
        reports = self.client.get(reverse("reports"))
        self.assertEqual(reports.context["kpis"]["closed"], 1)
        self.assertEqual(reports.context["kpis"]["open"], 0)
