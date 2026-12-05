import re
import secrets
from datetime import datetime


def slugify(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")


def booking_reference() -> str:
    return f"RV-{datetime.now():%y%m%d}-{secrets.token_hex(2).upper()}"
