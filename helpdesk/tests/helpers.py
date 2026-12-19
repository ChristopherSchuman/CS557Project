from django.urls import reverse

from helpdesk.models import ROLE_CUSTOMER, ROLE_TECHNICIAN, Category, User
from helpdesk.services import open_ticket

CUSTOMER_PASSWORD = "HelpDesk!user"
TECH_PASSWORD = "HelpDesk!tech"


def category_named(name, description=""):
    category, _created = Category.objects.get_or_create(
        name=name,
        defaults={"description": description or name},
    )
    return category


def make_customer(username="ada", email=None, password=CUSTOMER_PASSWORD):
    return User.objects.create_user(
        username=username,
        email=email or f"{username}@example.com",
        password=password,
        role=ROLE_CUSTOMER,
    )


def make_technician(username="linus", email=None, password=TECH_PASSWORD):
    return User.objects.create_user(
        username=username,
        email=email or f"{username}@example.com",
        password=password,
        role=ROLE_TECHNICIAN,
    )


def login_through_form(client, username, password):
    return client.post(
        reverse("login"),
        {"username": username, "password": password},
    )


def open_sample_ticket(
    requester,
    title="Laptop will not boot",
    description="The fan spins, then the screen stays black.",
    category=None,
    priority="High",
):
    return open_ticket(
        requester=requester,
        title=title,
        description=description,
        category=category or category_named("Hardware", "Devices"),
        priority=priority,
    )


def ticket_update_payload(ticket, **overrides):
    payload = {
        "update_ticket": "1",
        "title": ticket.title,
        "description": ticket.description,
        "category": ticket.category_id,
        "priority": ticket.priority,
        "status": ticket.status,
        "assigned_technician": ticket.assigned_technician_id or "",
        "note": "",
    }
    payload.update(overrides)
    return payload
