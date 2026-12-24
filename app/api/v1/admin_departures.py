"""
Admin Group Departures API Endpoints (Phase GT3 & GA1).
Permissions:
- inventory.manage for departures, cities, leaders
- content.manage for tags and badge labels
- Super Admin (or setting.manage) for languages and settings
"""
import io
import csv
from datetime import date, datetime
from typing import Any
from fastapi import APIRouter, Depends, Query, Response, status
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.api.dependencies import get_current_user, get_db, require_permission
from app.exceptions.errors import BadRequestError, NotFoundError
from app.models import Booking, Departure, DepartureCity, Language, Package, TourLeader, TourTag, BadgeLabel, User
from app.schemas.group_tour import (
    AdminDepartureListItem,
    BadgeLabelIn,
    BadgeLabelOut,
    BlockSeatsIn,
    BulkActionIn,
    BulkCreateIn,
    BulkCreatePreviewItem,
    CancelDepartureIn,
    ChangeCapacityIn,
    CloneDepartureIn,
    DepartureAdminDetail,
    DepartureCityIn,
    DepartureCityOut,
    DepartureIn,
    DepartureOut,
    LanguageIn,
    LanguageOut,
    ManualBookingIn,
    MoveTravellerIn,
    QuickEditDepartureIn,
    ReorderIn,
    RescheduleDepartureIn,
    TourLeaderIn,
    TourLeaderOut,
    TourTagIn,
    TourTagOut,
    WaitlistOfferSeatIn,
)
from app.services.admin_departures_service import AdminDeparturesService
from app.services.admin_group_tours_service import AdminGroupToursService
from app.services.group_tour_jobs import run_all_group_checks
from app.services.group_tours_cache import invalidate_config_cache
from app.services.notification_service import NotificationAdapter
from app.services.report_service import get_group_departures_report, export_group_departures_csv

router = APIRouter(prefix="/admin", tags=["Admin Group Departures"])


class RunGroupChecksIn(BaseModel):
    reference_time: datetime | None = None


class AnnouncementIn(BaseModel):
    message: str = Field(..., min_length=3, max_length=1000)


# ==============================================================================
# 1. LANGUAGES (Super Admin / setting.manage)
# ==============================================================================

@router.get("/languages", response_model=list[LanguageOut])
def list_languages(
    db: Session = Depends(get_db),
    _: User = Depends(require_permission("setting.manage")),
):
    svc = AdminGroupToursService(db)
    return svc.list_languages()


@router.post("/languages", response_model=LanguageOut, status_code=status.HTTP_201_CREATED)
def create_language(
    data: LanguageIn,
    db: Session = Depends(get_db),
    user: User = Depends(require_permission("setting.manage")),
):
    svc = AdminGroupToursService(db)
    return svc.create_language(data, user=user)


@router.put("/languages/{language_id}", response_model=LanguageOut)
def update_language(
    language_id: int,
    data: LanguageIn,
    db: Session = Depends(get_db),
    user: User = Depends(require_permission("setting.manage")),
):
    svc = AdminGroupToursService(db)
    return svc.update_language(language_id, data, user=user)


@router.delete("/languages/{language_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_language(
    language_id: int,
    db: Session = Depends(get_db),
    user: User = Depends(require_permission("setting.manage")),
):
    svc = AdminGroupToursService(db)
    svc.delete_language(language_id, user=user)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get("/languages/{language_id}/usage")
def get_language_usage(
    language_id: int,
    db: Session = Depends(get_db),
    _: User = Depends(require_permission("setting.manage")),
):
    svc = AdminGroupToursService(db)
    usage = svc.get_language_usage(language_id)
    return {"language_id": language_id, "usage": usage}


@router.post("/languages/reorder", status_code=status.HTTP_200_OK)
def reorder_languages(
    data: ReorderIn,
    db: Session = Depends(get_db),
    user: User = Depends(require_permission("setting.manage")),
):
    svc = AdminGroupToursService(db)
    svc.reorder_languages(data, user=user)
    return {"message": "Languages reordered"}


# ==============================================================================
# 2. DEPARTURE CITIES (inventory.manage)
# ==============================================================================

@router.get("/departure-cities", response_model=list[DepartureCityOut])
def list_departure_cities(
    db: Session = Depends(get_db),
    _: User = Depends(require_permission("inventory.manage")),
):
    svc = AdminGroupToursService(db)
    return svc.list_cities()


@router.post("/departure-cities", response_model=DepartureCityOut, status_code=status.HTTP_201_CREATED)
def create_departure_city(
    data: DepartureCityIn,
    db: Session = Depends(get_db),
    user: User = Depends(require_permission("inventory.manage")),
):
    svc = AdminGroupToursService(db)
    return svc.create_city(data, user=user)


@router.put("/departure-cities/{city_id}", response_model=DepartureCityOut)
def update_departure_city(
    city_id: int,
    data: DepartureCityIn,
    db: Session = Depends(get_db),
    user: User = Depends(require_permission("inventory.manage")),
):
    svc = AdminGroupToursService(db)
    return svc.update_city(city_id, data, user=user)


@router.delete("/departure-cities/{city_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_departure_city(
    city_id: int,
    db: Session = Depends(get_db),
    user: User = Depends(require_permission("inventory.manage")),
):
    svc = AdminGroupToursService(db)
    svc.delete_city(city_id, user=user)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get("/departure-cities/{city_id}/usage")
def get_departure_city_usage(
    city_id: int,
    db: Session = Depends(get_db),
    _: User = Depends(require_permission("inventory.manage")),
):
    svc = AdminGroupToursService(db)
    usage = svc.get_city_usage(city_id)
    return {"city_id": city_id, "usage": usage}


@router.post("/departure-cities/reorder", status_code=status.HTTP_200_OK)
def reorder_departure_cities(
    data: ReorderIn,
    db: Session = Depends(get_db),
    user: User = Depends(require_permission("inventory.manage")),
):
    svc = AdminGroupToursService(db)
    svc.reorder_cities(data, user=user)
    return {"message": "Departure cities reordered"}


# ==============================================================================
# 3. TOUR TAGS (content.manage)
# ==============================================================================

@router.get("/tour-tags", response_model=list[TourTagOut])
def list_tour_tags(
    db: Session = Depends(get_db),
    _: User = Depends(require_permission("content.manage")),
):
    svc = AdminGroupToursService(db)
    return svc.list_tags()


@router.post("/tour-tags", response_model=TourTagOut, status_code=status.HTTP_201_CREATED)
def create_tour_tag(
    data: TourTagIn,
    db: Session = Depends(get_db),
    user: User = Depends(require_permission("content.manage")),
):
    svc = AdminGroupToursService(db)
    return svc.create_tag(data, user=user)


@router.put("/tour-tags/{tag_id}", response_model=TourTagOut)
def update_tour_tag(
    tag_id: int,
    data: TourTagIn,
    db: Session = Depends(get_db),
    user: User = Depends(require_permission("content.manage")),
):
    svc = AdminGroupToursService(db)
    return svc.update_tag(tag_id, data, user=user)


@router.delete("/tour-tags/{tag_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_tour_tag(
    tag_id: int,
    db: Session = Depends(get_db),
    user: User = Depends(require_permission("content.manage")),
):
    svc = AdminGroupToursService(db)
    svc.delete_tag(tag_id, user=user)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get("/tour-tags/{tag_id}/usage")
def get_tour_tag_usage(
    tag_id: int,
    db: Session = Depends(get_db),
    _: User = Depends(require_permission("content.manage")),
):
    svc = AdminGroupToursService(db)
    usage = svc.get_tag_usage(tag_id)
    return {"tag_id": tag_id, "usage": usage}


@router.post("/tour-tags/reorder", status_code=status.HTTP_200_OK)
def reorder_tour_tags(
    data: ReorderIn,
    db: Session = Depends(get_db),
    user: User = Depends(require_permission("content.manage")),
):
    svc = AdminGroupToursService(db)
    svc.reorder_tags(data, user=user)
    return {"message": "Tour tags reordered"}


# ==============================================================================
# 4. BADGE LABELS (content.manage)
# ==============================================================================

@router.get("/badge-labels", response_model=list[BadgeLabelOut])
def list_badge_labels(
    db: Session = Depends(get_db),
    _: User = Depends(require_permission("content.manage")),
):
    svc = AdminGroupToursService(db)
    return svc.list_badge_labels()


@router.put("/badge-labels/{badge_id}", response_model=BadgeLabelOut)
def update_badge_label(
    badge_id: int,
    data: BadgeLabelIn,
    db: Session = Depends(get_db),
    user: User = Depends(require_permission("content.manage")),
):
    svc = AdminGroupToursService(db)
    return svc.update_badge_label(badge_id, data, user=user)


# ==============================================================================
# 5. TOUR LEADERS (inventory.manage)
# ==============================================================================

@router.get("/tour-leaders", response_model=list[TourLeaderOut])
def list_tour_leaders(
    db: Session = Depends(get_db),
    _: User = Depends(require_permission("inventory.manage")),
):
    svc = AdminGroupToursService(db)
    return svc.list_tour_leaders()


@router.post("/tour-leaders", response_model=TourLeaderOut, status_code=status.HTTP_201_CREATED)
def create_tour_leader(
    data: TourLeaderIn,
    db: Session = Depends(get_db),
    user: User = Depends(require_permission("inventory.manage")),
):
    svc = AdminGroupToursService(db)
    return svc.create_tour_leader(data, user=user)


@router.put("/tour-leaders/{leader_id}", response_model=TourLeaderOut)
def update_tour_leader(
    leader_id: int,
    data: TourLeaderIn,
    db: Session = Depends(get_db),
    user: User = Depends(require_permission("inventory.manage")),
):
    svc = AdminGroupToursService(db)
    return svc.update_tour_leader(leader_id, data, user=user)


@router.delete("/tour-leaders/{leader_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_tour_leader(
    leader_id: int,
    db: Session = Depends(get_db),
    user: User = Depends(require_permission("inventory.manage")),
):
    svc = AdminGroupToursService(db)
    svc.delete_tour_leader(leader_id, user=user)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get("/tour-leaders/{leader_id}/usage")
def get_tour_leader_usage(
    leader_id: int,
    db: Session = Depends(get_db),
    _: User = Depends(require_permission("inventory.manage")),
):
    svc = AdminGroupToursService(db)
    usage = svc.get_leader_usage(leader_id)
    return {"leader_id": leader_id, "usage": usage}


# ==============================================================================
# 6. DEPARTURES CRUD & OPERATIONS (inventory.manage)
# ==============================================================================

@router.get("/departures", response_model=list[AdminDepartureListItem])
def list_admin_departures(
    package_id: int | None = None,
    search: str | None = None,
    month: str | None = None,
    date_from: date | None = None,
    date_to: date | None = None,
    departure_city: str | None = None,
    city_id: int | None = None,
    status: str | None = None,
    destination: str | None = None,
    tag: str | None = None,
    tour_leader_id: int | None = None,
    featured: bool | None = None,
    hidden: bool | None = None,
    show_past: bool = False,
    sort: str | None = None,
    db: Session = Depends(get_db),
    _: User = Depends(require_permission("inventory.manage")),
):
    svc = AdminDeparturesService(db)
    return svc.list_admin_departures(
        package_id=package_id,
        search=search,
        month=month,
        date_from=date_from,
        date_to=date_to,
        departure_city=departure_city,
        city_id=city_id,
        status_filter=status,
        destination_slug=destination,
        tag=tag,
        tour_leader_id=tour_leader_id,
        featured=featured,
        hidden=hidden,
        show_past=show_past,
        sort=sort,
    )


@router.get("/departures/export")
def export_admin_departures_csv(
    package_id: int | None = None,
    search: str | None = None,
    month: str | None = None,
    date_from: date | None = None,
    date_to: date | None = None,
    departure_city: str | None = None,
    city_id: int | None = None,
    status: str | None = None,
    destination: str | None = None,
    tag: str | None = None,
    tour_leader_id: int | None = None,
    featured: bool | None = None,
    hidden: bool | None = None,
    show_past: bool = False,
    db: Session = Depends(get_db),
    _: User = Depends(require_permission("inventory.manage")),
):
    svc = AdminDeparturesService(db)
    deps = svc.list_admin_departures(
        package_id=package_id,
        search=search,
        month=month,
        date_from=date_from,
        date_to=date_to,
        departure_city=departure_city,
        city_id=city_id,
        status_filter=status,
        destination_slug=destination,
        tag=tag,
        tour_leader_id=tour_leader_id,
        featured=featured,
        hidden=hidden,
        show_past=show_past,
    )

    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow([
        "ID", "Package", "Destination", "City", "Start Date", "End Date",
        "Capacity", "Booked", "Held", "Available", "Price (INR)", "Early Bird (INR)",
        "Early Bird Until", "Status", "Tour Leader", "Featured", "Hidden"
    ])
    for d in deps:
        price_val = (d.price or d.price_from) / 100 if (d.price or d.price_from) else 0
        eb_val = (d.early_bird_price / 100) if d.early_bird_price else ""
        writer.writerow([
            d.id,
            d.package_title,
            d.destination_name or "",
            d.departure_city,
            str(d.start_date),
            str(d.end_date) if d.end_date else "",
            d.capacity,
            d.booked,
            d.held,
            d.available,
            price_val,
            eb_val,
            str(d.early_bird_until) if d.early_bird_until else "",
            d.status,
            d.tour_leader_name or "",
            "Yes" if d.featured else "No",
            "Yes" if d.hidden else "No",
        ])

    return Response(
        content=output.getvalue(),
        media_type="text/csv",
        headers={"Content-Disposition": "attachment; filename=departures.csv"},
    )


@router.patch("/departures/{departure_id}/quick-edit", response_model=AdminDepartureListItem)
def quick_edit_admin_departure(
    departure_id: int,
    data: QuickEditDepartureIn,
    db: Session = Depends(get_db),
    user: User = Depends(require_permission("inventory.manage")),
):
    svc = AdminDeparturesService(db)
    return svc.quick_edit_departure(
        departure_id=departure_id,
        price=data.price,
        capacity=data.capacity,
        user=user,
    )


@router.post("/departures/{departure_id}/toggle-hidden")
def toggle_departure_hidden(
    departure_id: int,
    db: Session = Depends(get_db),
    user: User = Depends(require_permission("inventory.manage")),
):
    svc = AdminDeparturesService(db)
    hidden_val = svc.toggle_hidden(departure_id, user=user)
    return {"departure_id": departure_id, "hidden": hidden_val}


@router.post("/departures/bulk-action")
def bulk_action_departures(
    data: BulkActionIn,
    db: Session = Depends(get_db),
    user: User = Depends(require_permission("inventory.manage")),
):
    if data.action not in ("close_sales", "reopen", "hide", "show"):
        raise BadRequestError("Invalid action. Must be close_sales, reopen, hide, or show.")
    svc = AdminDeparturesService(db)
    return svc.bulk_action(data.departure_ids, data.action, user=user)


@router.get("/departures/{departure_id}", response_model=DepartureAdminDetail)
def get_admin_departure(
    departure_id: int,
    db: Session = Depends(get_db),
    _: User = Depends(require_permission("inventory.manage")),
):
    svc = AdminDeparturesService(db)
    return svc.get_admin_departure_detail(departure_id)


@router.post("/departures", response_model=DepartureOut, status_code=status.HTTP_201_CREATED)
def create_admin_departure(
    data: DepartureIn,
    package_id: int | None = Query(None),
    db: Session = Depends(get_db),
    user: User = Depends(require_permission("inventory.manage")),
):
    target_package_id = package_id or data.package_id
    if not target_package_id:
        raise BadRequestError("package_id is required")

    svc_admin = AdminGroupToursService(db)
    pkg = db.get(Package, target_package_id)
    if not pkg:
        raise NotFoundError("Package not found")

    start_date, end_date, cleaned_room = svc_admin.validate_departure_data(pkg, data)

    # City mapping
    city_name = data.departure_city or "Chennai"
    city_id_val = data.city_id
    if city_id_val:
        c = db.get(DepartureCity, city_id_val)
        if c:
            city_name = c.name

    eff_price = data.price if data.price is not None else (data.price_override if data.price_override is not None else pkg.base_price)

    dep = Departure(
        package_id=target_package_id,
        start_date=start_date,
        end_date=end_date,
        city_id=city_id_val,
        departure_city=city_name,
        capacity=data.capacity,
        booked=0,
        min_group_size=data.min_group_size,
        price=eff_price,
        price_override=eff_price,
        early_bird_price=data.early_bird_price,
        early_bird_until=data.early_bird_until,
        price_by_room=cleaned_room,
        tags=data.tags or [],
        transport_mode=data.transport_mode,
        flight_included=data.flight_included,
        pickup_point=data.pickup_point,
        pickup_time=data.pickup_time,
        tour_leader_id=data.tour_leader_id,
        internal_notes=data.internal_notes,
        featured=data.featured,
        hidden=data.hidden,
        sales_closed=data.sales_closed,
        notes=data.internal_notes or data.notes,
        is_active=data.is_active,
        status="OPEN",
    )

    if data.tag_ids:
        for tid in data.tag_ids:
            t = db.get(TourTag, tid)
            if t:
                dep.tag_objects.append(t)
        dep.tags = [t.slug for t in dep.tag_objects]
    elif data.tags:
        dep.tags = data.tags

    db.add(dep)
    db.commit()
    db.refresh(dep)

    svc_admin._log_audit("departure", dep.id, "CREATE", user, {"package_id": target_package_id, "start_date": str(start_date)})
    invalidate_config_cache()

    # Tour leader assignment notification
    if data.tour_leader_id:
        tl = db.get(TourLeader, data.tour_leader_id)
        if tl:
            try:
                NotificationAdapter.log_and_send(
                    db=db,
                    recipient=tl.email or tl.phone or f"leader-{tl.id}",
                    channel="INTERNAL",
                    message_type="LEADER_ASSIGNMENT",
                    content=f"You have been assigned to lead {pkg.title} starting on {dep.start_date} from {dep.departure_city}.",
                    reference_id=f"dep-{dep.id}-leader-{tl.id}",
                )
            except Exception:
                pass

    return DepartureOut.model_validate(dep)


@router.put("/departures/{departure_id}", response_model=DepartureOut)
def update_admin_departure(
    departure_id: int,
    data: DepartureIn,
    db: Session = Depends(get_db),
    user: User = Depends(require_permission("inventory.manage")),
):
    dep = db.get(Departure, departure_id)
    if not dep:
        raise NotFoundError("Departure not found")

    svc_admin = AdminGroupToursService(db)
    pkg = dep.package

    start_date, end_date, cleaned_room = svc_admin.validate_departure_data(pkg, data, existing_departure=dep)

    dep.start_date = start_date
    dep.end_date = end_date
    if data.city_id:
        dep.city_id = data.city_id
        c = db.get(DepartureCity, data.city_id)
        if c:
            dep.departure_city = c.name
    elif data.departure_city:
        dep.departure_city = data.departure_city

    dep.capacity = data.capacity
    dep.min_group_size = data.min_group_size
    eff_price = data.price if data.price is not None else (data.price_override if data.price_override is not None else (dep.price or pkg.base_price))
    dep.price = eff_price
    dep.price_override = eff_price
    dep.early_bird_price = data.early_bird_price
    dep.early_bird_until = data.early_bird_until
    dep.price_by_room = cleaned_room
    dep.transport_mode = data.transport_mode
    dep.flight_included = data.flight_included
    dep.pickup_point = data.pickup_point
    dep.pickup_time = data.pickup_time
    dep.tour_leader_id = data.tour_leader_id
    dep.internal_notes = data.internal_notes
    dep.notes = data.internal_notes or data.notes
    dep.featured = data.featured
    dep.hidden = data.hidden
    dep.sales_closed = data.sales_closed
    dep.is_active = data.is_active

    if data.tag_ids is not None:
        selected_tags = []
        for tid in data.tag_ids:
            t = db.get(TourTag, tid)
            if t:
                selected_tags.append(t)
        dep.tag_objects = selected_tags
        dep.tags = [t.slug for t in selected_tags]
    elif data.tags is not None:
        dep.tags = data.tags

    db.commit()
    db.refresh(dep)
    svc_admin._log_audit("departure", dep.id, "UPDATE", user, {"capacity": dep.capacity, "price": dep.price, "sales_closed": dep.sales_closed})
    invalidate_config_cache()
    return DepartureOut.model_validate(dep)


@router.delete("/departures/{departure_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_admin_departure(
    departure_id: int,
    db: Session = Depends(get_db),
    user: User = Depends(require_permission("inventory.manage")),
):
    from app.services.departure_service import get_active_holds_count

    dep = db.get(Departure, departure_id)
    if not dep:
        raise NotFoundError("Departure not found")

    if dep.booked > 0:
        raise BadRequestError("A departure with confirmed bookings cannot be deleted. Please cancel it instead.")

    booking_count = db.scalar(
        select(func.count(Booking.id)).where(Booking.departure_id == departure_id)
    ) or 0
    if booking_count > 0:
        raise BadRequestError(
            f"A departure with {booking_count} linked booking/payment record(s) cannot be deleted. Please cancel it instead."
        )

    active_holds = get_active_holds_count(db, departure_id)
    if active_holds > 0:
        raise BadRequestError(
            f"A departure with {active_holds} active seat hold(s) cannot be deleted until holds expire or are released."
        )

    db.delete(dep)
    db.commit()

    svc_admin = AdminGroupToursService(db)
    svc_admin._log_audit("departure", departure_id, "DELETE", user, {"departure_id": departure_id})
    invalidate_config_cache()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post("/departures/{departure_id}/clone", response_model=DepartureOut, status_code=status.HTTP_201_CREATED)
def clone_admin_departure(
    departure_id: int,
    data: CloneDepartureIn | None = None,
    start_date: date | None = Query(None),
    db: Session = Depends(get_db),
    user: User = Depends(require_permission("inventory.manage")),
):
    target_start_date = (data.start_date if data else None) or start_date
    svc = AdminGroupToursService(db)
    cloned = svc.clone_departure(departure_id, new_start_date=target_start_date, user=user)
    return DepartureOut.model_validate(cloned)


@router.patch("/departures/{departure_id}/reschedule", response_model=DepartureOut)
def reschedule_admin_departure(
    departure_id: int,
    data: RescheduleDepartureIn,
    db: Session = Depends(get_db),
    user: User = Depends(require_permission("inventory.manage")),
):
    dep = db.get(Departure, departure_id)
    if not dep:
        raise NotFoundError("Departure not found")

    old_start = dep.start_date
    old_end = dep.end_date
    duration = (old_end - old_start).days if (old_end and old_start) else (dep.package.duration_days or 1)
    dep.start_date = data.new_start_date
    dep.end_date = data.new_start_date + timedelta(days=duration)
    db.commit()
    db.refresh(dep)

    svc_admin = AdminGroupToursService(db)
    svc_admin._log_audit(
        "departure",
        dep.id,
        "RESCHEDULE",
        user,
        {
            "old_start": str(old_start),
            "new_start": str(dep.start_date),
            "booked_travellers": dep.booked,
            "reason": data.reason or "Calendar drag reschedule",
        },
    )
    invalidate_config_cache()
    return DepartureOut.model_validate(dep)


@router.post("/departures/bulk/preview", response_model=list[BulkCreatePreviewItem])
def preview_bulk_departures(
    data: BulkCreateIn,
    db: Session = Depends(get_db),
    _: User = Depends(require_permission("inventory.manage")),
):
    svc = AdminGroupToursService(db)
    return svc.preview_bulk(data)


@router.post("/departures/bulk", response_model=list[DepartureOut], status_code=status.HTTP_201_CREATED)
def confirm_bulk_departures(
    data: BulkCreateIn,
    db: Session = Depends(get_db),
    user: User = Depends(require_permission("inventory.manage")),
):
    svc = AdminGroupToursService(db)
    created = svc.confirm_bulk(data, user=user)
    return [DepartureOut.model_validate(d) for d in created]


@router.post("/departures/{departure_id}/cancel", response_model=DepartureOut)
def cancel_admin_departure(
    departure_id: int,
    data: CancelDepartureIn,
    db: Session = Depends(get_db),
    user: User = Depends(require_permission("inventory.manage")),
):
    svc = AdminDeparturesService(db)
    return svc.cancel_departure(departure_id, data.reason, user=user)


@router.post("/departures/{departure_id}/close-sales", response_model=DepartureOut)
def close_departure_sales(
    departure_id: int,
    db: Session = Depends(get_db),
    user: User = Depends(require_permission("inventory.manage")),
):
    svc = AdminDeparturesService(db)
    return svc.close_sales(departure_id, user=user)


@router.post("/departures/{departure_id}/reopen", response_model=DepartureOut)
def reopen_departure_sales(
    departure_id: int,
    db: Session = Depends(get_db),
    user: User = Depends(require_permission("inventory.manage")),
):
    svc = AdminDeparturesService(db)
    return svc.reopen_sales(departure_id, user=user)


@router.post("/departures/{departure_id}/mark-guaranteed", response_model=DepartureOut)
def mark_departure_guaranteed(
    departure_id: int,
    db: Session = Depends(get_db),
    user: User = Depends(require_permission("inventory.manage")),
):
    svc = AdminDeparturesService(db)
    return svc.mark_guaranteed(departure_id, user=user)


@router.post("/departures/{departure_id}/holds/{hold_id}/release", status_code=status.HTTP_200_OK)
def release_departure_hold(
    departure_id: int,
    hold_id: int,
    db: Session = Depends(get_db),
    user: User = Depends(require_permission("inventory.manage")),
):
    svc = AdminDeparturesService(db)
    svc.release_hold(departure_id, hold_id, user=user)
    return {"message": "Hold successfully released"}


@router.post("/departures/move-traveller", status_code=status.HTTP_200_OK)
def move_traveller(
    data: MoveTravellerIn,
    db: Session = Depends(get_db),
    user: User = Depends(require_permission("inventory.manage")),
):
    svc = AdminDeparturesService(db)
    return svc.move_traveller(data.booking_id, data.target_departure_id, user=user)


@router.post("/departures/{departure_id}/manual-booking", status_code=status.HTTP_201_CREATED)
def add_manual_booking(
    departure_id: int,
    data: ManualBookingIn,
    db: Session = Depends(get_db),
    user: User = Depends(require_permission("inventory.manage")),
):
    svc = AdminDeparturesService(db)
    booking = svc.add_manual_booking(departure_id, data, user=user)
    return {"message": "Manual booking created successfully", "booking_id": booking.id, "booking_ref": booking.reference}


@router.post("/departures/{departure_id}/block-seats", status_code=status.HTTP_200_OK)
def block_departure_seats(
    departure_id: int,
    data: BlockSeatsIn,
    db: Session = Depends(get_db),
    user: User = Depends(require_permission("inventory.manage")),
):
    svc = AdminDeparturesService(db)
    dep = svc.block_seats(departure_id, data.seats, data.reason, user=user)
    return {"message": f"Successfully blocked {data.seats} seats", "blocked_seats": dep.blocked_seats}


@router.post("/departures/{departure_id}/unblock-seats", status_code=status.HTTP_200_OK)
def unblock_departure_seats(
    departure_id: int,
    seats: int | None = Query(None, description="Number of seats to unblock (omit to unblock all)"),
    db: Session = Depends(get_db),
    user: User = Depends(require_permission("inventory.manage")),
):
    svc = AdminDeparturesService(db)
    dep = svc.unblock_seats(departure_id, seats=seats, user=user)
    return {"message": "Seats successfully unblocked", "blocked_seats": dep.blocked_seats}


@router.post("/departures/{departure_id}/capacity", status_code=status.HTTP_200_OK)
def change_departure_capacity(
    departure_id: int,
    data: ChangeCapacityIn,
    db: Session = Depends(get_db),
    user: User = Depends(require_permission("inventory.manage")),
):
    svc = AdminDeparturesService(db)
    dep = svc.change_capacity(departure_id, data.capacity, user=user)
    return {"message": "Capacity updated successfully", "capacity": dep.capacity}


@router.post("/departures/{departure_id}/waitlist/notify-next", status_code=status.HTTP_200_OK)
def notify_next_waitlist(
    departure_id: int,
    db: Session = Depends(get_db),
    user: User = Depends(require_permission("inventory.manage")),
):
    svc = AdminDeparturesService(db)
    promoted = svc.notify_waitlist_next(departure_id, user=user)
    if not promoted:
        return {"message": "No eligible waitlist entries found to notify."}
    return {"message": f"Notified {promoted.name} for {promoted.seats} seats", "waitlist_id": promoted.id}


@router.post("/departures/{departure_id}/waitlist/{waitlist_id}/offer-seat", status_code=status.HTTP_200_OK)
def offer_seat_to_waitlist(
    departure_id: int,
    waitlist_id: int,
    data: WaitlistOfferSeatIn,
    db: Session = Depends(get_db),
    user: User = Depends(require_permission("inventory.manage")),
):
    svc = AdminDeparturesService(db)
    hold = svc.offer_seat_to_waitlist(departure_id, waitlist_id, hold_hours=data.hold_hours, user=user)
    return {"message": "Seat hold created and customer notified", "hold_id": hold.id, "expires_at": hold.expires_at}


@router.delete("/departures/{departure_id}/waitlist/{waitlist_id}", status_code=status.HTTP_200_OK)
def remove_waitlist_entry(
    departure_id: int,
    waitlist_id: int,
    db: Session = Depends(get_db),
    user: User = Depends(require_permission("inventory.manage")),
):
    svc = AdminDeparturesService(db)
    svc.remove_waitlist_entry(departure_id, waitlist_id, user=user)
    return {"message": "Waitlist entry removed"}


@router.get("/departures/{departure_id}/export/passengers/pdf")
def export_passengers_pdf(
    departure_id: int,
    db: Session = Depends(get_db),
    _: User = Depends(require_permission("inventory.manage", "booking.view")),
):
    svc = AdminDeparturesService(db)
    pdf_bytes = svc.export_passenger_list_pdf(departure_id)
    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={"Content-Disposition": f"attachment; filename=passengers_departure_{departure_id}.pdf"},
    )


@router.get("/departures/{departure_id}/export/rooming/pdf")
def export_rooming_pdf(
    departure_id: int,
    db: Session = Depends(get_db),
    _: User = Depends(require_permission("inventory.manage", "booking.view")),
):
    svc = AdminDeparturesService(db)
    pdf_bytes = svc.export_rooming_list_pdf(departure_id)
    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={"Content-Disposition": f"attachment; filename=rooming_departure_{departure_id}.pdf"},
    )


@router.get("/departures/{departure_id}/export/passengers")
def export_passengers_csv(
    departure_id: int,
    db: Session = Depends(get_db),
    _: User = Depends(require_permission("inventory.manage", "booking.view")),
):
    svc = AdminDeparturesService(db)
    csv_content = svc.export_passenger_list_csv(departure_id)
    return Response(
        content=csv_content,
        media_type="text/csv",
        headers={"Content-Disposition": f"attachment; filename=passengers_departure_{departure_id}.csv"},
    )


@router.get("/departures/{departure_id}/export/rooming")
def export_rooming_csv(
    departure_id: int,
    db: Session = Depends(get_db),
    _: User = Depends(require_permission("inventory.manage", "booking.view")),
):
    svc = AdminDeparturesService(db)
    csv_content = svc.export_rooming_list_csv(departure_id)
    return Response(
        content=csv_content,
        media_type="text/csv",
        headers={"Content-Disposition": f"attachment; filename=rooming_departure_{departure_id}.csv"},
    )


@router.post("/departures/{departure_id}/announce", status_code=status.HTTP_200_OK)
def send_group_announcement(
    departure_id: int,
    data: AnnouncementIn,
    db: Session = Depends(get_db),
    user: User = Depends(require_permission("inventory.manage")),
):
    dep = db.get(Departure, departure_id)
    if not dep:
        raise NotFoundError("Departure not found")

    from app.models import Booking, MessageLog
    from app.services.notification_service import NotificationAdapter

    bookings = db.query(Booking).filter(
        Booking.departure_id == departure_id,
        Booking.status.in_(["CONFIRMED", "PARTIALLY_PAID"]),
    ).all()

    recipients_count = len(bookings)
    dispatched_count = 0

    for b in bookings:
        recipient_mobile = ""
        if b.customer_id:
            u = db.get(User, b.customer_id)
            if u:
                recipient_mobile = u.mobile or ""
        if not recipient_mobile and getattr(b, "travellers", None) and isinstance(b.travellers, list) and len(b.travellers) > 0:
            recipient_mobile = b.travellers[0].get("phone") or b.travellers[0].get("mobile")
        if recipient_mobile:
            NotificationAdapter.log_and_send(
                db=db,
                recipient=recipient_mobile,
                channel="WHATSAPP",
                message_type="GROUP_ANNOUNCEMENT",
                content=data.message,
                reference_id=str(dep.id),
            )
            dispatched_count += 1

    db.commit()
    return {
        "departure_id": departure_id,
        "recipients_count": recipients_count,
        "dispatched_count": dispatched_count,
    }


@router.post("/jobs/run-group-checks", status_code=status.HTTP_200_OK)
def trigger_group_checks(
    data: RunGroupChecksIn | None = None,
    db: Session = Depends(get_db),
    _: User = Depends(require_permission("inventory.manage")),
):
    ref_time = data.reference_time if data else None
    res = run_all_group_checks(db=db, reference_time=ref_time)
    return res


@router.get("/reports/group-departures")
def get_admin_group_departures_report(
    from_date: date | None = Query(None),
    to_date: date | None = Query(None),
    date_from: date | None = Query(None),
    date_to: date | None = Query(None),
    destination_id: int | None = Query(None),
    db: Session = Depends(get_db),
    _: User = Depends(require_permission("inventory.manage")),
):
    eff_from = from_date or date_from
    eff_to = to_date or date_to
    return get_group_departures_report(
        db, from_date=eff_from, to_date=eff_to, destination_id=destination_id
    )


@router.get("/reports/group-departures/export")
def export_admin_group_departures_report(
    from_date: date | None = Query(None),
    to_date: date | None = Query(None),
    date_from: date | None = Query(None),
    date_to: date | None = Query(None),
    destination_id: int | None = Query(None),
    db: Session = Depends(get_db),
    _: User = Depends(require_permission("inventory.manage")),
):
    eff_from = from_date or date_from
    eff_to = to_date or date_to
    csv_content = export_group_departures_csv(
        db, from_date=eff_from, to_date=eff_to, destination_id=destination_id
    )
    return Response(
        content=csv_content,
        media_type="text/csv",
        headers={"Content-Disposition": "attachment; filename=group_departures_report.csv"},
    )

