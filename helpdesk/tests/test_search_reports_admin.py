from django.test import TestCase
from django.urls import reverse

from helpdesk.models import STATUS_IN_PROGRESS, STATUS_RESOLVED
from helpdesk.services import ticket_kpis
from helpdesk.tests.helpers import (
    category_named,
    make_customer,
    make_technician,
    open_sample_ticket,
    ticket_update_payload,
)


class TicketSearchAndFilterTests(TestCase):
    def setUp(self):
        self.customer = make_customer()
        self.technician = make_technician()
        self.hardware = category_named("Hardware", "Devices")
        self.printer = category_named("Printer", "Print queues")
        self.boot = open_sample_ticket(
            self.customer,
            title="Laptop will not boot",
            description="The fan spins, then the screen stays black.",
            category=self.hardware,
            priority="High",
        )
        self.jam = open_sample_ticket(
            self.customer,
            title="Printer jam",
            description="Tray 2 is stuck.",
            category=self.printer,
            priority="Low",
        )
        self.client.force_login(self.technician)
        self.client.post(
            self.jam.get_absolute_url(),
            ticket_update_payload(
                self.jam,
                status=STATUS_IN_PROGRESS,
                assigned_technician=self.technician.pk,
                note="Clearing the tray.",
            ),
        )
        self.jam.refresh_from_db()

    def test_search_matches_title_or_description(self):
        by_title = self.client.get(reverse("ticket_list"), {"q": "boot"})
        self.assertContains(by_title, "Laptop will not boot")
        self.assertNotContains(by_title, "Printer jam")

        by_description = self.client.get(reverse("ticket_list"), {"q": "Tray 2"})
        self.assertContains(by_description, "Printer jam")
        self.assertNotContains(by_description, "Laptop will not boot")

    def test_filters_by_status_priority_and_category(self):
        by_status = self.client.get(reverse("ticket_list"), {"status": STATUS_IN_PROGRESS})
        self.assertContains(by_status, "Printer jam")
        self.assertNotContains(by_status, "Laptop will not boot")

        by_priority = self.client.get(reverse("ticket_list"), {"priority": "High"})
        self.assertContains(by_priority, "Laptop will not boot")
        self.assertNotContains(by_priority, "Printer jam")

        by_category = self.client.get(reverse("ticket_list"), {"category": str(self.printer.pk)})
        self.assertContains(by_category, "Printer jam")
        self.assertNotContains(by_category, "Laptop will not boot")

    def test_combined_filters_narrow_the_queue(self):
        response = self.client.get(
            reverse("ticket_list"),
            {"q": "Laptop", "status": "Open", "priority": "High", "category": str(self.hardware.pk)},
        )
        self.assertContains(response, "Laptop will not boot")
        self.assertNotContains(response, "Printer jam")

    def test_invalid_filters_are_ignored(self):
        response = self.client.get(
            reverse("ticket_list"),
            {"status": "Waiting", "priority": "Urgent", "category": "abc"},
        )
        self.assertContains(response, "Laptop will not boot")
        self.assertContains(response, "Printer jam")
        self.assertEqual(response.context["status"], "")
        self.assertEqual(response.context["priority"], "")
        self.assertEqual(response.context["category"], "")

    def test_empty_search_shows_the_empty_state(self):
        response = self.client.get(reverse("ticket_list"), {"q": "no-such-ticket"})
        self.assertContains(response, "No tickets match this view.")

    def test_ticket_list_paginates_after_twelve_tickets(self):
        for index in range(11):
            open_sample_ticket(self.customer, title=f"Extra ticket {index}")
        first = self.client.get(reverse("ticket_list"))
        self.assertEqual(first.context["page"].paginator.count, 13)
        self.assertEqual(len(first.context["page"].object_list), 12)
        self.assertContains(first, "Page 1 of 2")
        second = self.client.get(reverse("ticket_list"), {"page": 2})
        self.assertEqual(len(second.context["page"].object_list), 1)
        self.assertContains(second, "Page 2 of 2")

    def test_customer_search_still_hides_other_peoples_tickets(self):
        other = make_customer(username="grace")
        open_sample_ticket(other, title="Secret VPN outage", description="Only grace should see this.")
        self.client.force_login(self.customer)
        response = self.client.get(reverse("ticket_list"), {"q": "Secret"})
        self.assertNotContains(response, "Secret VPN outage")
        self.assertContains(response, "No tickets match this view.")


class ReportWorkflowTests(TestCase):
    def setUp(self):
        self.customer = make_customer()
        self.technician = make_technician()
        self.ticket = open_sample_ticket(self.customer, priority="High")

    def test_reports_show_queue_counts_before_any_resolution(self):
        self.client.force_login(self.technician)
        response = self.client.get(reverse("reports"))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Simple KPIs")
        kpis = response.context["kpis"]
        self.assertEqual(kpis["total"], 1)
        self.assertEqual(kpis["open"], 1)
        self.assertEqual(kpis["unassigned"], 1)
        self.assertIsNone(kpis["average_hours"])
        self.assertContains(response, "Average time to resolve appears after a ticket has resolved_at set.")

    def test_resolving_a_ticket_updates_reports(self):
        self.client.force_login(self.technician)
        self.client.post(
            self.ticket.get_absolute_url(),
            ticket_update_payload(
                self.ticket,
                status=STATUS_RESOLVED,
                assigned_technician=self.technician.pk,
                note="Fixed.",
            ),
        )
        response = self.client.get(reverse("reports"))
        kpis = response.context["kpis"]
        self.assertEqual(kpis["resolved"], 1)
        self.assertEqual(kpis["open"], 0)
        self.assertEqual(kpis["unassigned"], 0)
        self.assertIsNotNone(kpis["average_hours"])
        self.assertContains(response, "Average time to resolve:")
        technician_row = next(row for row in kpis["technician_rows"] if row["label"] == "linus")
        self.assertEqual(technician_row["total"], 1)

    def test_ticket_kpis_helper_matches_the_reports_page(self):
        kpis = ticket_kpis()
        self.assertEqual(kpis["total"], 1)
        self.assertEqual(sum(row["total"] for row in kpis["status_rows"]), 1)
        self.assertEqual(sum(row["total"] for row in kpis["priority_rows"]), 1)


class AdminAccessTests(TestCase):
    def test_technician_can_open_admin(self):
        technician = make_technician()
        self.client.force_login(technician)
        response = self.client.get("/admin/")
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Help-Desk Hub")

    def test_customer_cannot_open_admin(self):
        customer = make_customer()
        self.client.force_login(customer)
        response = self.client.get("/admin/")
        self.assertEqual(response.status_code, 302)
        self.assertIn("/admin/login/", response["Location"])

    def test_anonymous_user_cannot_open_admin(self):
        response = self.client.get("/admin/")
        self.assertEqual(response.status_code, 302)
        self.assertIn("/admin/login/", response["Location"])
