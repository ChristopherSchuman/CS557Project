from django.test import TestCase
from django.urls import reverse

from helpdesk.models import STATUS_OPEN, Ticket
from helpdesk.tests.helpers import (
    category_named,
    make_customer,
    make_technician,
    open_sample_ticket,
)


class CustomerTicketWorkflowTests(TestCase):
    def setUp(self):
        self.customer = make_customer()
        self.other = make_customer(username="grace")
        self.technician = make_technician()
        self.hardware = category_named("Hardware", "Devices")
        self.software = category_named("Software", "Applications")
        self.client.force_login(self.customer)

    def test_customer_can_open_the_new_ticket_form(self):
        response = self.client.get(reverse("ticket_create"))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Open a ticket")
        self.assertContains(response, "Hardware")

    def test_customer_submits_a_ticket_and_lands_on_the_detail_page(self):
        response = self.client.post(
            reverse("ticket_create"),
            {
                "title": "VPN drops every hour",
                "description": "The campus VPN disconnects during class.",
                "category": self.software.pk,
                "priority": "High",
            },
        )
        ticket = Ticket.objects.get(title="VPN drops every hour")
        self.assertRedirects(response, ticket.get_absolute_url())
        self.assertEqual(ticket.requester, self.customer)
        self.assertEqual(ticket.status, STATUS_OPEN)
        self.assertIsNone(ticket.assigned_technician)
        self.assertIsNone(ticket.resolved_at)
        self.assertEqual(ticket.status_history.get().note, "Ticket opened.")

        detail = self.client.get(ticket.get_absolute_url())
        self.assertContains(detail, ticket.reference)
        self.assertContains(detail, "VPN drops every hour")
        self.assertContains(detail, "Ticket opened.")
        self.assertNotContains(detail, "Update ticket")

        dashboard = self.client.get(reverse("dashboard"))
        self.assertContains(dashboard, "VPN drops every hour")
        listing = self.client.get(reverse("ticket_list"))
        self.assertContains(listing, "Tickets you opened")
        self.assertContains(listing, "VPN drops every hour")

    def test_incomplete_ticket_form_is_rejected(self):
        response = self.client.post(
            reverse("ticket_create"),
            {
                "title": "",
                "description": "",
                "category": "",
                "priority": "High",
            },
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(Ticket.objects.count(), 0)

    def test_customer_dashboard_counts_only_their_tickets(self):
        open_sample_ticket(self.customer, title="Mine")
        open_sample_ticket(self.other, title="Theirs")
        response = self.client.get(reverse("dashboard"))
        self.assertContains(response, "Mine")
        self.assertNotContains(response, "Theirs")
        self.assertContains(response, "Yours")
        self.assertEqual(response.context["mine_count"], 1)
        self.assertEqual(response.context["open_count"], 1)

    def test_customer_can_comment_on_their_own_ticket(self):
        ticket = open_sample_ticket(self.customer)
        response = self.client.post(
            reverse("ticket_detail", args=[ticket.pk]),
            {"add_comment": "1", "body": "Still black after a restart."},
        )
        self.assertRedirects(response, ticket.get_absolute_url())
        comment = ticket.comments.get()
        self.assertEqual(comment.author, self.customer)
        self.assertEqual(comment.body, "Still black after a restart.")
        page = self.client.get(ticket.get_absolute_url())
        self.assertContains(page, "Still black after a restart.")
        self.assertContains(page, "Help Desk Customer")

    def test_empty_comment_is_rejected(self):
        ticket = open_sample_ticket(self.customer)
        response = self.client.post(
            reverse("ticket_detail", args=[ticket.pk]),
            {"add_comment": "1", "body": ""},
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(ticket.comments.count(), 0)

    def test_customer_cannot_open_another_customers_ticket(self):
        hidden = open_sample_ticket(self.other, title="Hidden printer jam")
        listing = self.client.get(reverse("ticket_list"))
        self.assertNotContains(listing, "Hidden printer jam")
        detail = self.client.get(reverse("ticket_detail", args=[hidden.pk]))
        self.assertEqual(detail.status_code, 404)
        comment = self.client.post(
            reverse("ticket_detail", args=[hidden.pk]),
            {"add_comment": "1", "body": "Can I see this?"},
        )
        self.assertEqual(comment.status_code, 404)
        self.assertEqual(hidden.comments.count(), 0)

    def test_customer_category_counts_only_their_tickets(self):
        open_sample_ticket(self.customer, category=self.hardware)
        open_sample_ticket(self.other, category=self.hardware, title="Other hardware")
        response = self.client.get(reverse("category_list"))
        self.assertEqual(response.status_code, 200)
        hardware = next(item for item in response.context["categories"] if item.name == "Hardware")
        self.assertEqual(hardware.ticket_count, 1)

    def test_customer_nav_hides_reports(self):
        response = self.client.get(reverse("dashboard"))
        self.assertNotContains(response, 'href="/reports/"')
        reports = self.client.get(reverse("reports"))
        self.assertEqual(reports.status_code, 403)
        self.assertContains(reports, "That page is limited to technicians.", status_code=403)
