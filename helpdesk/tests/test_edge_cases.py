from django.db import IntegrityError
from django.db.models.deletion import ProtectedError
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from helpdesk.models import (
    STATUS_CLOSED,
    STATUS_IN_PROGRESS,
    STATUS_OPEN,
    STATUS_RESOLVED,
    Category,
    StatusHistory,
    Ticket,
    TicketComment,
)
from helpdesk.services import ticket_kpis
from helpdesk.tests.helpers import (
    category_named,
    make_customer,
    make_technician,
    open_sample_ticket,
    ticket_update_payload,
)


class TicketInputEdgeCaseTests(TestCase):
    def setUp(self):
        self.customer = make_customer()
        self.technician = make_technician()
        self.hardware = category_named("Hardware", "Devices")
        self.client.force_login(self.customer)

    def test_title_of_200_characters_is_accepted(self):
        title = "T" * 200
        response = self.client.post(
            reverse("ticket_create"),
            {
                "title": title,
                "description": "Max length title.",
                "category": self.hardware.pk,
                "priority": "Low",
            },
        )
        ticket = Ticket.objects.get(description="Max length title.")
        self.assertRedirects(response, ticket.get_absolute_url())
        self.assertEqual(ticket.title, title)

    def test_title_longer_than_200_characters_is_rejected(self):
        response = self.client.post(
            reverse("ticket_create"),
            {
                "title": "T" * 201,
                "description": "Too long.",
                "category": self.hardware.pk,
                "priority": "Low",
            },
        )
        self.assertEqual(response.status_code, 200)
        self.assertFalse(Ticket.objects.filter(description="Too long.").exists())

    def test_invalid_priority_is_rejected(self):
        response = self.client.post(
            reverse("ticket_create"),
            {
                "title": "Bad priority",
                "description": "Nope",
                "category": self.hardware.pk,
                "priority": "Urgent",
            },
        )
        self.assertEqual(response.status_code, 200)
        self.assertFalse(Ticket.objects.filter(title="Bad priority").exists())

    def test_missing_priority_is_rejected(self):
        response = self.client.post(
            reverse("ticket_create"),
            {
                "title": "No priority",
                "description": "Nope",
                "category": self.hardware.pk,
            },
        )
        self.assertEqual(response.status_code, 200)
        self.assertFalse(Ticket.objects.filter(title="No priority").exists())

    def test_unknown_category_is_rejected(self):
        response = self.client.post(
            reverse("ticket_create"),
            {
                "title": "Bad category",
                "description": "Nope",
                "category": 99999,
                "priority": "Low",
            },
        )
        self.assertEqual(response.status_code, 200)
        self.assertFalse(Ticket.objects.filter(title="Bad category").exists())

    def test_whitespace_title_is_rejected(self):
        response = self.client.post(
            reverse("ticket_create"),
            {
                "title": "   ",
                "description": "Blank title",
                "category": self.hardware.pk,
                "priority": "Low",
            },
        )
        self.assertEqual(response.status_code, 200)
        self.assertFalse(Ticket.objects.filter(description="Blank title").exists())

    def test_each_priority_can_be_submitted(self):
        for priority in ("Low", "Medium", "High", "Critical"):
            with self.subTest(priority=priority):
                response = self.client.post(
                    reverse("ticket_create"),
                    {
                        "title": f"{priority} ticket",
                        "description": f"{priority} description",
                        "category": self.hardware.pk,
                        "priority": priority,
                    },
                )
                ticket = Ticket.objects.get(title=f"{priority} ticket")
                self.assertRedirects(response, ticket.get_absolute_url())
                self.assertEqual(ticket.priority, priority)

    def test_unicode_title_and_description_are_saved(self):
        response = self.client.post(
            reverse("ticket_create"),
            {
                "title": "Wi-Fi caída en el laboratorio",
                "description": "No conecta después de reiniciar el router.",
                "category": category_named("Network").pk,
                "priority": "Medium",
            },
        )
        ticket = Ticket.objects.get(title="Wi-Fi caída en el laboratorio")
        self.assertRedirects(response, ticket.get_absolute_url())
        page = self.client.get(ticket.get_absolute_url())
        self.assertContains(page, "No conecta después de reiniciar el router.")

    def test_html_in_a_ticket_is_escaped_on_the_detail_page(self):
        ticket = open_sample_ticket(
            self.customer,
            title="Html <b>title</b>",
            description="<script>alert(1)</script>",
        )
        page = self.client.get(ticket.get_absolute_url())
        self.assertContains(page, "&lt;script&gt;alert(1)&lt;/script&gt;")
        self.assertNotContains(page, "<script>alert(1)</script>")

    def test_missing_ticket_returns_404(self):
        response = self.client.get(reverse("ticket_detail", args=[99999]))
        self.assertEqual(response.status_code, 404)

    def test_new_customer_sees_empty_dashboard_and_ticket_list(self):
        dashboard = self.client.get(reverse("dashboard"))
        self.assertContains(dashboard, "No tickets yet.")
        listing = self.client.get(reverse("ticket_list"))
        self.assertContains(listing, "No tickets match this view.")

    def test_dashboard_shows_only_the_six_most_recent_tickets(self):
        for index in range(8):
            open_sample_ticket(self.customer, title=f"Recent {index}")
        dashboard = self.client.get(reverse("dashboard"))
        self.assertEqual(len(dashboard.context["recent_tickets"]), 6)
        self.assertEqual(dashboard.context["mine_count"], 8)

    def test_ticket_reference_and_css_classes(self):
        ticket = open_sample_ticket(self.customer)
        self.assertEqual(ticket.reference, f"HD-{ticket.id:04d}")
        ticket.status = STATUS_IN_PROGRESS
        ticket.priority = "High"
        self.assertEqual(ticket.status_class, "in-progress")
        self.assertEqual(ticket.priority_class, "high")


class CommentAndUpdateEdgeCaseTests(TestCase):
    def setUp(self):
        self.customer = make_customer()
        self.technician = make_technician()
        self.hardware = category_named("Hardware", "Devices")
        self.ticket = open_sample_ticket(self.customer)

    def test_whitespace_only_comment_is_rejected(self):
        self.client.force_login(self.customer)
        response = self.client.post(
            self.ticket.get_absolute_url(),
            {"add_comment": "1", "body": "   "},
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(self.ticket.comments.count(), 0)

    def test_comment_body_is_stripped(self):
        self.client.force_login(self.customer)
        self.client.post(
            self.ticket.get_absolute_url(),
            {"add_comment": "1", "body": "  padded update  "},
        )
        self.assertEqual(self.ticket.comments.get().body, "padded update")

    def test_html_in_a_comment_is_escaped(self):
        self.client.force_login(self.customer)
        self.client.post(
            self.ticket.get_absolute_url(),
            {"add_comment": "1", "body": "<script>alert(2)</script>"},
        )
        page = self.client.get(self.ticket.get_absolute_url())
        self.assertContains(page, "&lt;script&gt;alert(2)&lt;/script&gt;")
        self.assertNotContains(page, "<script>alert(2)</script>")

    def test_customer_can_comment_after_a_ticket_is_closed(self):
        self.client.force_login(self.technician)
        self.client.post(
            self.ticket.get_absolute_url(),
            ticket_update_payload(
                self.ticket,
                status=STATUS_CLOSED,
                assigned_technician=self.technician.pk,
                note="Closed.",
            ),
        )
        self.client.force_login(self.customer)
        response = self.client.post(
            self.ticket.get_absolute_url(),
            {"add_comment": "1", "body": "Thanks, it works now."},
        )
        self.assertRedirects(response, self.ticket.get_absolute_url())
        self.assertEqual(self.ticket.comments.get().body, "Thanks, it works now.")

    def test_technician_empty_comment_is_rejected(self):
        self.client.force_login(self.technician)
        response = self.client.post(
            self.ticket.get_absolute_url(),
            {"add_comment": "1", "body": ""},
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(self.ticket.comments.count(), 0)

    def test_empty_title_on_update_is_rejected(self):
        self.client.force_login(self.technician)
        response = self.client.post(
            self.ticket.get_absolute_url(),
            ticket_update_payload(self.ticket, title=""),
        )
        self.assertEqual(response.status_code, 200)
        self.ticket.refresh_from_db()
        self.assertEqual(self.ticket.title, "Laptop will not boot")

    def test_invalid_priority_on_update_is_rejected(self):
        self.client.force_login(self.technician)
        response = self.client.post(
            self.ticket.get_absolute_url(),
            ticket_update_payload(self.ticket, priority="Urgent"),
        )
        self.assertEqual(response.status_code, 200)
        self.ticket.refresh_from_db()
        self.assertEqual(self.ticket.priority, "High")

    def test_unknown_category_on_update_is_rejected(self):
        self.client.force_login(self.technician)
        response = self.client.post(
            self.ticket.get_absolute_url(),
            ticket_update_payload(self.ticket, category=99999),
        )
        self.assertEqual(response.status_code, 200)
        self.ticket.refresh_from_db()
        self.assertEqual(self.ticket.category, self.hardware)

    def test_open_ticket_can_jump_directly_to_closed(self):
        self.client.force_login(self.technician)
        self.client.post(
            self.ticket.get_absolute_url(),
            ticket_update_payload(
                self.ticket,
                status=STATUS_CLOSED,
                assigned_technician=self.technician.pk,
                note="Closed without a resolve step.",
            ),
        )
        self.ticket.refresh_from_db()
        self.assertEqual(self.ticket.status, STATUS_CLOSED)
        self.assertIsNotNone(self.ticket.resolved_at)
        latest = self.ticket.status_history.order_by("-id").first()
        self.assertEqual(latest.old_status, STATUS_OPEN)
        self.assertEqual(latest.new_status, STATUS_CLOSED)

    def test_open_ticket_can_jump_directly_to_resolved(self):
        self.client.force_login(self.technician)
        self.client.post(
            self.ticket.get_absolute_url(),
            ticket_update_payload(
                self.ticket,
                status=STATUS_RESOLVED,
                note="Fixed on the first pass.",
            ),
        )
        self.ticket.refresh_from_db()
        self.assertEqual(self.ticket.status, STATUS_RESOLVED)
        self.assertIsNotNone(self.ticket.resolved_at)

    def test_moving_resolved_ticket_back_to_in_progress_clears_resolved_at(self):
        self.client.force_login(self.technician)
        self.client.post(
            self.ticket.get_absolute_url(),
            ticket_update_payload(self.ticket, status=STATUS_RESOLVED, note="Fixed."),
        )
        self.ticket.refresh_from_db()
        self.client.post(
            self.ticket.get_absolute_url(),
            ticket_update_payload(
                self.ticket,
                status=STATUS_IN_PROGRESS,
                note="The fault came back.",
            ),
        )
        self.ticket.refresh_from_db()
        self.assertEqual(self.ticket.status, STATUS_IN_PROGRESS)
        self.assertIsNone(self.ticket.resolved_at)

    def test_whitespace_status_note_uses_the_default_history_note(self):
        self.client.force_login(self.technician)
        self.client.post(
            self.ticket.get_absolute_url(),
            ticket_update_payload(self.ticket, status=STATUS_IN_PROGRESS, note="   "),
        )
        latest = self.ticket.status_history.order_by("-id").first()
        self.assertEqual(latest.note, "Status updated.")

    def test_comment_flag_wins_when_both_actions_are_posted(self):
        self.client.force_login(self.technician)
        response = self.client.post(
            self.ticket.get_absolute_url(),
            {
                **ticket_update_payload(self.ticket, title="Should not change"),
                "add_comment": "1",
                "body": "Comment only.",
            },
        )
        self.assertRedirects(response, self.ticket.get_absolute_url())
        self.ticket.refresh_from_db()
        self.assertEqual(self.ticket.title, "Laptop will not boot")
        self.assertEqual(self.ticket.comments.get().body, "Comment only.")

    def test_post_without_an_action_flag_does_not_change_the_ticket(self):
        self.client.force_login(self.technician)
        payload = ticket_update_payload(
            self.ticket,
            title="Ignored change",
            status=STATUS_CLOSED,
        )
        payload.pop("update_ticket")
        response = self.client.post(self.ticket.get_absolute_url(), payload)
        self.assertEqual(response.status_code, 200)
        self.ticket.refresh_from_db()
        self.assertEqual(self.ticket.title, "Laptop will not boot")
        self.assertEqual(self.ticket.status, STATUS_OPEN)

    def test_customer_cannot_update_a_closed_ticket(self):
        self.ticket.status = STATUS_CLOSED
        self.ticket.save(update_fields=["status"])
        self.client.force_login(self.customer)
        response = self.client.post(
            self.ticket.get_absolute_url(),
            ticket_update_payload(self.ticket, status=STATUS_OPEN, note="Reopen"),
        )
        self.assertEqual(response.status_code, 403)
        self.ticket.refresh_from_db()
        self.assertEqual(self.ticket.status, STATUS_CLOSED)


class SearchPaginationAndReportEdgeCaseTests(TestCase):
    def setUp(self):
        self.customer = make_customer()
        self.technician = make_technician()
        self.hardware = category_named("Hardware", "Devices")
        self.ticket = open_sample_ticket(self.customer)
        self.client.force_login(self.technician)

    def test_search_is_case_insensitive(self):
        response = self.client.get(reverse("ticket_list"), {"q": "LAPTOP"})
        self.assertContains(response, "Laptop will not boot")

    def test_whitespace_search_is_ignored(self):
        response = self.client.get(reverse("ticket_list"), {"q": "   "})
        self.assertContains(response, "Laptop will not boot")
        self.assertEqual(response.context["query"], "")

    def test_search_with_special_characters_does_not_crash(self):
        response = self.client.get(reverse("ticket_list"), {"q": "%_' OR 1=1 --"})
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "No tickets match this view.")

    def test_unknown_numeric_category_filter_is_ignored(self):
        response = self.client.get(reverse("ticket_list"), {"category": "99999"})
        self.assertContains(response, "Laptop will not boot")
        self.assertEqual(response.context["category"], "")

    def test_negative_category_filter_is_ignored(self):
        response = self.client.get(reverse("ticket_list"), {"category": "-1"})
        self.assertContains(response, "Laptop will not boot")
        self.assertEqual(response.context["category"], "")

    def test_invalid_page_values_still_render_the_list(self):
        for page in ("abc", "0", "-1", "999"):
            with self.subTest(page=page):
                response = self.client.get(reverse("ticket_list"), {"page": page})
                self.assertEqual(response.status_code, 200)
                self.assertContains(response, "Laptop will not boot")

    def test_second_page_keeps_the_status_filter(self):
        for index in range(12):
            open_sample_ticket(self.customer, title=f"Open extra {index}")
        open_sample_ticket(self.customer, title="Closed extra")
        closed = Ticket.objects.get(title="Closed extra")
        closed.status = STATUS_CLOSED
        closed.save(update_fields=["status"])
        first = self.client.get(reverse("ticket_list"), {"status": STATUS_OPEN, "page": 1})
        second = self.client.get(reverse("ticket_list"), {"status": STATUS_OPEN, "page": 2})
        self.assertEqual(first.context["status"], STATUS_OPEN)
        self.assertEqual(second.context["status"], STATUS_OPEN)
        self.assertNotContains(second, "Closed extra")
        self.assertContains(first, "Page 1 of 2")

    def test_reports_with_no_tickets_are_all_zero(self):
        Ticket.objects.all().delete()
        response = self.client.get(reverse("reports"))
        kpis = response.context["kpis"]
        self.assertEqual(kpis["total"], 0)
        self.assertEqual(kpis["open"], 0)
        self.assertEqual(kpis["unassigned"], 0)
        self.assertIsNone(kpis["average_hours"])
        self.assertTrue(all(row["percent"] == 0 for row in kpis["status_rows"]))

    def test_closed_unassigned_ticket_is_not_counted_as_unassigned(self):
        self.client.post(
            self.ticket.get_absolute_url(),
            ticket_update_payload(self.ticket, status=STATUS_CLOSED, note="Closed unassigned."),
        )
        kpis = ticket_kpis()
        self.assertEqual(kpis["closed"], 1)
        self.assertEqual(kpis["unassigned"], 0)

    def test_technician_post_to_reports_still_renders(self):
        response = self.client.post(reverse("reports"))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Reports")

    def test_customer_post_to_reports_is_denied(self):
        self.client.force_login(self.customer)
        response = self.client.post(reverse("reports"))
        self.assertEqual(response.status_code, 403)

    def test_unknown_url_returns_404(self):
        response = self.client.get("/no-such-page/")
        self.assertEqual(response.status_code, 404)

    def test_register_page_is_available_when_logged_out(self):
        self.client.logout()
        response = self.client.get(reverse("register"))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Create an account")

    def test_login_redirects_back_to_the_page_that_required_authentication(self):
        self.client.logout()
        blocked = self.client.get(reverse("ticket_create"))
        self.assertIn("next=/tickets/new/", blocked["Location"])
        logged_in = self.client.post(
            blocked["Location"],
            {"username": "linus", "password": "HelpDesk!tech"},
        )
        self.assertRedirects(logged_in, reverse("ticket_create"))


class DatabaseConstraintEdgeCaseTests(TestCase):
    def setUp(self):
        self.customer = make_customer()
        self.ticket = open_sample_ticket(self.customer)

    def test_invalid_ticket_priority_is_rejected_by_the_database(self):
        with self.assertRaises(IntegrityError):
            Ticket.objects.filter(pk=self.ticket.pk).update(priority="Urgent")

    def test_invalid_ticket_status_is_rejected_by_the_database(self):
        with self.assertRaises(IntegrityError):
            Ticket.objects.filter(pk=self.ticket.pk).update(status="Waiting")

    def test_invalid_status_history_value_is_rejected_by_the_database(self):
        with self.assertRaises(IntegrityError):
            StatusHistory.objects.create(
                ticket=self.ticket,
                changed_by=self.customer,
                old_status=STATUS_OPEN,
                new_status="Waiting",
                note="Bad status",
            )

    def test_duplicate_category_name_is_rejected(self):
        with self.assertRaises(IntegrityError):
            Category.objects.create(name="Hardware", description="Duplicate")

    def test_requester_with_tickets_cannot_be_deleted(self):
        with self.assertRaises(ProtectedError):
            self.customer.delete()
        self.assertTrue(Ticket.objects.filter(pk=self.ticket.pk).exists())

    def test_deleting_a_ticket_cascades_to_comments_and_history(self):
        TicketComment.objects.create(
            ticket=self.ticket,
            author=self.customer,
            body="Will disappear with the ticket.",
        )
        ticket_id = self.ticket.pk
        self.ticket.delete()
        self.assertFalse(TicketComment.objects.filter(ticket_id=ticket_id).exists())
        self.assertFalse(StatusHistory.objects.filter(ticket_id=ticket_id).exists())

    def test_blank_old_status_is_allowed_on_history(self):
        history = StatusHistory.objects.get(ticket=self.ticket)
        self.assertEqual(history.old_status, "")
        self.assertEqual(history.new_status, STATUS_OPEN)
        self.assertLessEqual(history.changed_at, timezone.now())
