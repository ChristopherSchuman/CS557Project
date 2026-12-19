from django.core.exceptions import ValidationError
from django.db import IntegrityError, connection
from django.test import TestCase
from django.utils import timezone

from helpdesk.models import ROLE_CUSTOMER, Category, Ticket, User
from helpdesk.tests.helpers import category_named, make_customer, make_technician


def column_names(table):
    with connection.cursor() as cursor:
        return {column.name for column in connection.introspection.get_table_description(cursor, table)}


class SchemaTests(TestCase):
    def test_proposal_tables_and_columns(self):
        tables = set(connection.introspection.table_names())
        self.assertTrue(
            {"Users", "Categories", "Tickets", "Ticket_Comments", "Status_History"} <= tables
        )
        self.assertEqual(
            column_names("Users"),
            {"Id", "Username", "Email", "Password", "Role", "Is_active", "Date_Joined", "last_login"},
        )
        self.assertEqual(column_names("Categories"), {"Id", "Name", "Description"})
        self.assertEqual(
            column_names("Tickets"),
            {
                "id",
                "Requester_id",
                "Assigned_Technichan_id",
                "category_id",
                "Title",
                "Description",
                "Priority",
                "Status",
                "Created_at",
                "resolved_at",
            },
        )
        self.assertEqual(
            column_names("Ticket_Comments"),
            {"id", "ticket_id", "author_id", "Body", "created_at"},
        )
        self.assertEqual(
            column_names("Status_History"),
            {"id", "ticket_id", "changed_by_id", "old_Status", "New_status", "Changed_at", "Note"},
        )

    def test_role_constraint_rejects_unknown_role(self):
        with self.assertRaises(IntegrityError):
            User.objects.create(
                username="manager",
                email="manager@example.com",
                password="not-a-login",
                role="Manager",
                is_active=True,
                date_joined=timezone.now(),
            )

    def test_seeded_proposal_categories_exist(self):
        names = set(Category.objects.values_list("name", flat=True))
        self.assertTrue(
            {"Hardware", "Software", "Network", "Account_Access", "Printer", "Other"} <= names
        )

    def test_ticket_rejects_customer_as_assigned_technician(self):
        customer = make_customer()
        ticket = Ticket(
            requester=customer,
            assigned_technician=customer,
            category=category_named("Hardware"),
            title="Bad assignment",
            description="A customer cannot own the technician slot.",
            priority="Low",
        )
        with self.assertRaises(ValidationError):
            ticket.full_clean()

    def test_customer_and_technician_role_helpers(self):
        customer = make_customer()
        technician = make_technician()
        self.assertFalse(customer.is_technician)
        self.assertFalse(customer.is_staff)
        self.assertTrue(technician.is_technician)
        self.assertTrue(technician.is_staff)
        self.assertEqual(customer.role, ROLE_CUSTOMER)
