from django.test import TestCase
from django.urls import reverse

from helpdesk.models import (
    STATUS_CLOSED,
    STATUS_IN_PROGRESS,
    STATUS_OPEN,
    STATUS_RESOLVED,
    User,
)
from helpdesk.tests.helpers import (
    category_named,
    make_customer,
    make_technician,
    open_sample_ticket,
    ticket_update_payload,
)


class TechnicianTicketWorkflowTests(TestCase):
    def setUp(self):
        self.customer = make_customer()
        self.technician = make_technician()
        self.other_tech = make_technician(username="margaret")
        self.hardware = category_named("Hardware", "Devices")
        self.software = category_named("Software", "Applications")
        self.ticket = open_sample_ticket(self.customer)
        self.client.force_login(self.technician)

    def test_technician_sees_the_full_queue(self):
        other = open_sample_ticket(make_customer(username="grace"), title="Printer jam")
        listing = self.client.get(reverse("ticket_list"))
        self.assertContains(listing, "All tickets")
        self.assertContains(listing, self.ticket.title)
        self.assertContains(listing, other.title)
        self.assertContains(listing, self.customer.username)
        detail = self.client.get(self.ticket.get_absolute_url())
        self.assertEqual(detail.status_code, 200)
        self.assertContains(detail, "Update ticket")

    def test_technician_can_also_open_a_ticket(self):
        response = self.client.post(
            reverse("ticket_create"),
            {
                "title": "Lab switch is offline",
                "description": "Port 12 has no link light.",
                "category": category_named("Network").pk,
                "priority": "Critical",
            },
        )
        ticket = self.technician.requested_tickets.get(title="Lab switch is offline")
        self.assertRedirects(response, ticket.get_absolute_url())
        self.assertEqual(ticket.requester, self.technician)

    def test_technician_assigns_self_and_moves_ticket_in_progress(self):
        response = self.client.post(
            self.ticket.get_absolute_url(),
            ticket_update_payload(
                self.ticket,
                status=STATUS_IN_PROGRESS,
                assigned_technician=self.technician.pk,
                note="Checking the power supply.",
            ),
        )
        self.assertRedirects(response, self.ticket.get_absolute_url())
        self.ticket.refresh_from_db()
        self.assertEqual(self.ticket.status, STATUS_IN_PROGRESS)
        self.assertEqual(self.ticket.assigned_technician, self.technician)
        self.assertIsNone(self.ticket.resolved_at)
        latest = self.ticket.status_history.order_by("-id").first()
        self.assertEqual(latest.old_status, STATUS_OPEN)
        self.assertEqual(latest.new_status, STATUS_IN_PROGRESS)
        self.assertEqual(latest.note, "Checking the power supply.")
        self.assertEqual(latest.changed_by, self.technician)

    def test_technician_can_edit_fields_without_changing_status(self):
        history_before = self.ticket.status_history.count()
        response = self.client.post(
            self.ticket.get_absolute_url(),
            ticket_update_payload(
                self.ticket,
                title="Laptop will not boot after update",
                description="Black screen after the BIOS splash.",
                category=self.software.pk,
                priority="Critical",
                assigned_technician=self.technician.pk,
            ),
        )
        self.assertRedirects(response, self.ticket.get_absolute_url())
        self.ticket.refresh_from_db()
        self.assertEqual(self.ticket.title, "Laptop will not boot after update")
        self.assertEqual(self.ticket.category, self.software)
        self.assertEqual(self.ticket.priority, "Critical")
        self.assertEqual(self.ticket.status, STATUS_OPEN)
        self.assertEqual(self.ticket.status_history.count(), history_before)

    def test_status_change_without_a_note_uses_the_default_history_note(self):
        self.client.post(
            self.ticket.get_absolute_url(),
            ticket_update_payload(self.ticket, status=STATUS_IN_PROGRESS, note=""),
        )
        latest = self.ticket.status_history.order_by("-id").first()
        self.assertEqual(latest.note, "Status updated.")

    def test_technician_can_reassign_and_unassign(self):
        self.client.post(
            self.ticket.get_absolute_url(),
            ticket_update_payload(self.ticket, assigned_technician=self.technician.pk),
        )
        self.ticket.refresh_from_db()
        self.assertEqual(self.ticket.assigned_technician, self.technician)

        self.client.post(
            self.ticket.get_absolute_url(),
            ticket_update_payload(self.ticket, assigned_technician=self.other_tech.pk),
        )
        self.ticket.refresh_from_db()
        self.assertEqual(self.ticket.assigned_technician, self.other_tech)

        self.client.post(
            self.ticket.get_absolute_url(),
            ticket_update_payload(self.ticket, assigned_technician=""),
        )
        self.ticket.refresh_from_db()
        self.assertIsNone(self.ticket.assigned_technician)

    def test_form_rejects_assigning_a_customer(self):
        response = self.client.post(
            self.ticket.get_absolute_url(),
            ticket_update_payload(self.ticket, assigned_technician=self.customer.pk),
        )
        self.assertEqual(response.status_code, 200)
        self.ticket.refresh_from_db()
        self.assertIsNone(self.ticket.assigned_technician)

    def test_inactive_technician_is_not_an_assignment_choice(self):
        inactive = make_technician(username="retired")
        inactive.is_active = False
        inactive.save(update_fields=["is_active"])
        page = self.client.get(self.ticket.get_absolute_url())
        choices = page.context["update_form"].fields["assigned_technician"].queryset
        self.assertIn(self.technician, choices)
        self.assertNotIn(inactive, choices)
        response = self.client.post(
            self.ticket.get_absolute_url(),
            ticket_update_payload(self.ticket, assigned_technician=inactive.pk),
        )
        self.assertEqual(response.status_code, 200)
        self.ticket.refresh_from_db()
        self.assertIsNone(self.ticket.assigned_technician)

    def test_technician_can_comment_on_any_ticket(self):
        response = self.client.post(
            self.ticket.get_absolute_url(),
            {"add_comment": "1", "body": "Please try a different charger."},
        )
        self.assertRedirects(response, self.ticket.get_absolute_url())
        comment = self.ticket.comments.get()
        self.assertEqual(comment.author, self.technician)
        page = self.client.get(self.ticket.get_absolute_url())
        self.assertContains(page, "Please try a different charger.")
        self.assertContains(page, "Technician")

    def test_technician_category_counts_include_every_ticket(self):
        open_sample_ticket(make_customer(username="grace"), category=self.hardware, title="Second hardware")
        response = self.client.get(reverse("category_list"))
        hardware = next(item for item in response.context["categories"] if item.name == "Hardware")
        self.assertEqual(hardware.ticket_count, 2)

    def test_technician_dashboard_shows_queue_kpis(self):
        response = self.client.get(reverse("dashboard"))
        self.assertContains(response, "Queue")
        self.assertContains(response, "Unassigned")
        self.assertEqual(response.context["kpis"]["total"], 1)
        self.assertEqual(response.context["kpis"]["open"], 1)
        self.assertEqual(response.context["kpis"]["unassigned"], 1)


class TechnicianResolutionWorkflowTests(TestCase):
    def setUp(self):
        self.customer = make_customer()
        self.technician = make_technician()
        self.ticket = open_sample_ticket(self.customer)
        self.client.force_login(self.technician)

    def test_resolve_then_close_keeps_the_first_resolved_at(self):
        self.client.post(
            self.ticket.get_absolute_url(),
            ticket_update_payload(
                self.ticket,
                status=STATUS_RESOLVED,
                assigned_technician=self.technician.pk,
                note="Drive replaced.",
            ),
        )
        self.ticket.refresh_from_db()
        first_resolved_at = self.ticket.resolved_at
        self.assertIsNotNone(first_resolved_at)
        self.assertEqual(self.ticket.status, STATUS_RESOLVED)

        self.client.post(
            self.ticket.get_absolute_url(),
            ticket_update_payload(
                self.ticket,
                status=STATUS_CLOSED,
                assigned_technician=self.technician.pk,
                note="Customer confirmed the fix.",
            ),
        )
        self.ticket.refresh_from_db()
        self.assertEqual(self.ticket.status, STATUS_CLOSED)
        self.assertEqual(self.ticket.resolved_at, first_resolved_at)
        self.assertEqual(self.ticket.status_history.count(), 3)

    def test_reopening_a_closed_ticket_clears_resolved_at(self):
        self.client.post(
            self.ticket.get_absolute_url(),
            ticket_update_payload(
                self.ticket,
                status=STATUS_CLOSED,
                assigned_technician=self.technician.pk,
                note="Closed.",
            ),
        )
        self.ticket.refresh_from_db()
        self.assertIsNotNone(self.ticket.resolved_at)

        self.client.post(
            self.ticket.get_absolute_url(),
            ticket_update_payload(
                self.ticket,
                status=STATUS_OPEN,
                assigned_technician=self.technician.pk,
                note="The fault came back.",
            ),
        )
        self.ticket.refresh_from_db()
        self.assertEqual(self.ticket.status, STATUS_OPEN)
        self.assertIsNone(self.ticket.resolved_at)

    def test_invalid_status_is_rejected(self):
        response = self.client.post(
            self.ticket.get_absolute_url(),
            ticket_update_payload(self.ticket, status="Waiting", note="Nope"),
        )
        self.assertEqual(response.status_code, 200)
        self.ticket.refresh_from_db()
        self.assertEqual(self.ticket.status, STATUS_OPEN)
        self.assertEqual(User.objects.filter(role="Technician").count(), 1)
