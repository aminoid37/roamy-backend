"""Pricing engine. All amounts are integer paise.
Tax rules here are a simple starting point: confirm GST/TCS with an accountant."""
from datetime import date
from app.config.settings import get_settings
from app.models import Departure, Package

CHILD_FACTOR = 0.75


def format_inr(paise: int | None) -> str:
    """Formats integer paise to Indian Rupee string, e.g. 1999900 -> '₹19,999'."""
    if paise is None:
        return "₹0"
    rupees = int(round(paise / 100))
    s = str(abs(rupees))
    if len(s) <= 3:
        formatted = s
    else:
        last3 = s[-3:]
        other = s[:-3]
        parts = []
        while len(other) > 2:
            parts.insert(0, other[-2:])
            other = other[:-2]
        if other:
            parts.insert(0, other)
        formatted = ",".join(parts) + "," + last3
    prefix = "-₹" if rupees < 0 else "₹"
    return f"{prefix}{formatted}"


def _is_international_destination(dest) -> bool:
    curr = dest
    visited = set()
    while curr is not None and getattr(curr, "id", None) not in visited:
        visited.add(getattr(curr, "id", None))
        if getattr(curr, "slug", "") == "international":
            return True
        if getattr(curr, "slug", "") == "india":
            return False
        curr = getattr(curr, "parent", None)
    return getattr(dest, "kind", None) == "international"


def get_departure_effective_price(departure: Departure | None, package: Package, today: date | None = None) -> tuple[int, bool]:
    """
    Price for a departure = early bird (if still valid) else price_override else package base_price.
    Returns (price_in_paise, is_early_bird).
    """
    if not departure:
        return package.base_price, False

    if today is None:
        today = date.today()

    # Check early bird validity
    if departure.early_bird_price is not None and departure.early_bird_price > 0:
        if departure.early_bird_until is None or departure.early_bird_until >= today:
            return departure.early_bird_price, True

    if departure.price is not None and departure.price > 0:
        return departure.price, False

    if departure.price_override is not None and departure.price_override > 0:
        return departure.price_override, False

    return package.base_price, False


def quote(
    package: Package,
    adults: int,
    children: int = 0,
    departure: Departure | None = None,
    room_type: str = "twin",  # twin | triple | single
    children_with_bed: int = 0,
    children_no_bed: int = 0,
    single_rooms: int = 0,
    today: date | None = None,
) -> dict:
    """
    Calculates full package / departure quote with:
    - Early bird vs override vs base price
    - Room sharing / supplement prices (price_by_room)
    - Children breakdown (with bed vs no bed)
    - GST & TCS calculations
    """
    s = get_settings()
    base_adult_price, is_early_bird = get_departure_effective_price(departure, package, today=today)

    # Room prices from price_by_room if configured
    p_room = getattr(departure, "price_by_room", {}) or {}
    
    twin_rate = p_room.get("twin") or base_adult_price
    triple_rate = p_room.get("triple") or base_adult_price
    single_supp = p_room.get("single_supplement") or 0
    child_with_bed_rate = p_room.get("child_with_bed") or int(base_adult_price * CHILD_FACTOR)
    child_no_bed_rate = p_room.get("child_no_bed") or int(base_adult_price * 0.5)

    if room_type == "triple":
        per_adult = triple_rate
    else:
        per_adult = twin_rate

    # If detailed children breakdown not specified, fallback to standard children count
    if children_with_bed == 0 and children_no_bed == 0 and children > 0:
        children_with_bed = children

    adults_cost = per_adult * adults
    single_supplement_cost = single_supp * single_rooms
    child_with_bed_cost = child_with_bed_rate * children_with_bed
    child_no_bed_cost = child_no_bed_rate * children_no_bed
    children_cost = child_with_bed_cost + child_no_bed_cost

    subtotal = adults_cost + single_supplement_cost + children_cost

    gst = round(subtotal * s.gst_percent / 100)
    international = package.category == "international" or (
        package.destination is not None and (
            _is_international_destination(package.destination) or getattr(package.destination, "kind", None) == "international"
        )
    )
    tcs = round((subtotal + gst) * s.tcs_percent_international / 100) if international else 0
    total = subtotal + gst + tcs
    advance = round(total * s.advance_percent / 100)

    return {
        "per_adult": per_adult,
        "is_early_bird": is_early_bird,
        "early_bird_until": str(departure.early_bird_until) if departure and departure.early_bird_until else None,
        "adults": adults,
        "adults_cost": adults_cost,
        "room_type": room_type,
        "single_rooms": single_rooms,
        "single_supplement": single_supp,
        "single_supplement_cost": single_supplement_cost,
        "children": children_with_bed + children_no_bed,
        "children_with_bed": children_with_bed,
        "child_with_bed_rate": child_with_bed_rate,
        "child_with_bed_cost": child_with_bed_cost,
        "children_no_bed": children_no_bed,
        "child_no_bed_rate": child_no_bed_rate,
        "child_no_bed_cost": child_no_bed_cost,
        "children_cost": children_cost,
        "subtotal": subtotal,
        "gst_percent": s.gst_percent,
        "gst": gst,
        "tcs_percent": s.tcs_percent_international if tcs else 0,
        "tcs": tcs,
        "total": total,
        "advance_percent": s.advance_percent,
        "advance": advance,
        "balance": total - advance,
        "currency": "INR",
        "unit": "paise",
    }
