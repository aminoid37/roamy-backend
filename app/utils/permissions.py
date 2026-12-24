"""Role based access control. Roles live on the user; permissions are mapped here."""
from app.models.enums import Role

ALL_PERMISSIONS = {
    "lead.view_own", "lead.view_all", "lead.assign", "lead.edit", "lead.delete",
    "package.view", "package.create", "package.edit", "package.publish",
    "destination.manage", "inventory.manage",
    "booking.view", "booking.edit", "booking.confirm",
    "payment.view", "payment.record", "refund.approve",
    "user.manage", "role.manage", "report.view", "setting.manage",
    "content.manage", "ticket.view", "ticket.reply", "ai.review", "audit.view",
}

ROLE_PERMISSIONS: dict[str, set[str]] = {
    Role.SUPER_ADMIN: set(ALL_PERMISSIONS),
    Role.ADMIN: ALL_PERMISSIONS - {"setting.manage", "role.manage"},
    Role.SALES_EXECUTIVE: {"lead.view_own", "lead.edit", "package.view", "booking.view"},
    Role.TRAVEL_PLANNER: {"package.view", "package.create", "package.edit", "inventory.manage",
                          "booking.view", "booking.edit", "booking.confirm", "lead.view_own"},
    Role.FINANCE: {"payment.view", "payment.record", "refund.approve", "report.view", "booking.view"},
    Role.SUPPORT: {"ticket.view", "ticket.reply", "booking.view"},
    Role.CONTENT_EDITOR: {"content.manage", "destination.manage", "package.view"},
    Role.CUSTOMER: set(),
}


def has_permission(role: str, permission: str) -> bool:
    return permission in ROLE_PERMISSIONS.get(role, set())
