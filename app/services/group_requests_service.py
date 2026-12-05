"""
Service for Group Tours Requests & Enquiries (Phase GA6).
Handles:
- Private group requests (GroupRequest)
- Notify me requests (NotifyRequest with matching upcoming departures)
- Waitlist requests (Waitlist)
- General Enquiries (Lead)
- Role scoping: Sales Executive sees only assigned requests
- Row actions: Open, Assign to, Call, WhatsApp, Add note, Change status, Convert to quote, Notify now
- Bulk assign & Export CSV
"""
import csv
import io
from datetime import date, datetime, timezone
from typing import Any
from sqlalchemy import select, or_, and_, func
from sqlalchemy.orm import Session

from app.exceptions.errors import NotFoundError, BadRequestError, ForbiddenError
from app.models.enums import Role
from app.models.group_tour import GroupRequest, NotifyRequest, Waitlist
from app.models.lead import Lead, LeadActivity
from app.models.package import Departure, Package
from app.models.user import User
from app.services.notification_service import NotificationAdapter
from app.utils.permissions import has_permission


class GroupRequestsService:
    def __init__(self, db: Session):
        self.db = db

    def _is_sales_only(self, user: User) -> bool:
        """True if user has lead.view_own but NOT lead.view_all (typically SALES_EXECUTIVE)."""
        return user.role == Role.SALES_EXECUTIVE or (
            has_permission(user.role, "lead.view_own") and not has_permission(user.role, "lead.view_all")
        )

    def _ensure_lead_for_request(
        self,
        name: str,
        mobile: str,
        email: str,
        destination: str,
        people: int = 1,
        source: str = "WEBSITE",
        notes: str | None = None,
    ) -> Lead:
        lead = Lead(
            name=name,
            mobile=mobile,
            email=email,
            destination=destination,
            people_count=people,
            source=source,
            status="NEW",
            message=notes or f"Group Tour request from {name}",
        )
        self.db.add(lead)
        self.db.flush()
        return lead

    def list_requests(
        self,
        user: User,
        tab: str = "private",  # private | notify | waitlist | enquiries
        status: str | None = None,
        assigned_to: str | None = None,
        destination: str | None = None,
        date_from: date | None = None,
        date_to: date | None = None,
        q: str | None = None,
        page: int = 1,
        page_size: int = 20,
    ) -> dict:
        sales_only = self._is_sales_only(user)
        today = date.today()

        items = []
        total = 0

        # Helper to fetch staff users for assignee list
        staff_stmt = select(User).where(User.is_active.is_(True)).order_by(User.name.asc())
        staff_users = [
            {"id": u.id, "name": u.name, "role": u.role}
            for u in self.db.scalars(staff_stmt).all()
            if u.role in [Role.SALES_EXECUTIVE, Role.ADMIN, Role.SUPER_ADMIN, Role.TRAVEL_PLANNER]
        ]

        # ---------------------------------------------------------
        # TAB 1: PRIVATE GROUP REQUESTS
        # ---------------------------------------------------------
        if tab == "private":
            stmt = select(GroupRequest).outerjoin(GroupRequest.lead)
            if sales_only:
                stmt = stmt.where(Lead.assigned_to == user.id)
            elif assigned_to == "unassigned":
                stmt = stmt.where(or_(GroupRequest.lead_id.is_(None), Lead.assigned_to.is_(None)))
            elif assigned_to:
                stmt = stmt.where(Lead.assigned_to == int(assigned_to))

            if status:
                stmt = stmt.where(Lead.status == status)
            if destination:
                stmt = stmt.where(GroupRequest.destination.ilike(f"%{destination}%"))
            if date_from:
                stmt = stmt.where(GroupRequest.created_at >= datetime.combine(date_from, datetime.min.time()))
            if date_to:
                stmt = stmt.where(GroupRequest.created_at <= datetime.combine(date_to, datetime.max.time()))
            if q:
                q_like = f"%{q}%"
                stmt = stmt.where(
                    or_(
                        GroupRequest.name.ilike(q_like),
                        GroupRequest.mobile.ilike(q_like),
                        GroupRequest.destination.ilike(q_like),
                        GroupRequest.notes.ilike(q_like),
                    )
                )

            total = self.db.scalar(select(func.count()).select_from(stmt.subquery())) or 0
            reqs = self.db.scalars(
                stmt.order_by(GroupRequest.id.desc()).offset((page - 1) * page_size).limit(page_size)
            ).all()

            for r in reqs:
                lead = r.lead
                assignee_name = None
                if lead and lead.assigned_to:
                    assignee_user = self.db.get(User, lead.assigned_to)
                    assignee_name = assignee_user.name if assignee_user else None

                items.append({
                    "id": r.id,
                    "tab": "private",
                    "lead_id": lead.id if lead else None,
                    "name": r.name,
                    "mobile": r.mobile,
                    "email": lead.email if lead else "",
                    "destination": r.destination,
                    "people": r.people,
                    "preferred_dates": r.preferred_dates,
                    "notes": r.notes,
                    "status": lead.status if lead else "NEW",
                    "source": "PRIVATE_GROUP",
                    "assigned_to": lead.assigned_to if lead else None,
                    "assignee_name": assignee_name,
                    "created_at": r.created_at.isoformat() if r.created_at else None,
                })

        # ---------------------------------------------------------
        # TAB 2: NOTIFY ME REQUESTS
        # ---------------------------------------------------------
        elif tab == "notify":
            stmt = select(NotifyRequest).outerjoin(NotifyRequest.lead)
            if sales_only:
                stmt = stmt.where(Lead.assigned_to == user.id)
            elif assigned_to == "unassigned":
                stmt = stmt.where(or_(NotifyRequest.lead_id.is_(None), Lead.assigned_to.is_(None)))
            elif assigned_to:
                stmt = stmt.where(Lead.assigned_to == int(assigned_to))

            if status:
                stmt = stmt.where(Lead.status == status)
            if date_from:
                stmt = stmt.where(NotifyRequest.created_at >= datetime.combine(date_from, datetime.min.time()))
            if date_to:
                stmt = stmt.where(NotifyRequest.created_at <= datetime.combine(date_to, datetime.max.time()))
            if q:
                q_like = f"%{q}%"
                stmt = stmt.where(
                    or_(
                        NotifyRequest.mobile.ilike(q_like),
                        NotifyRequest.email.ilike(q_like),
                        NotifyRequest.month.ilike(q_like),
                    )
                )

            total = self.db.scalar(select(func.count()).select_from(stmt.subquery())) or 0
            reqs = self.db.scalars(
                stmt.order_by(NotifyRequest.id.desc()).offset((page - 1) * page_size).limit(page_size)
            ).all()

            for r in reqs:
                lead = r.lead
                assignee_name = None
                if lead and lead.assigned_to:
                    assignee_user = self.db.get(User, lead.assigned_to)
                    assignee_name = assignee_user.name if assignee_user else None

                target_dest = ""
                if r.package:
                    target_dest = r.package.title
                elif r.destination:
                    target_dest = r.destination.name

                # Find matching upcoming departures
                match_stmt = select(Departure).where(
                    Departure.is_active.is_(True),
                    Departure.start_date >= today,
                )
                if r.package_id:
                    match_stmt = match_stmt.where(Departure.package_id == r.package_id)
                elif r.destination_id:
                    match_stmt = match_stmt.join(Departure.package).where(Package.destination_id == r.destination_id)

                matching_deps = self.db.scalars(match_stmt.limit(5)).all()
                dep_matches = [
                    {
                        "id": d.id,
                        "title": d.package.title if d.package else "Tour",
                        "start_date": str(d.start_date),
                        "departure_city": d.departure_city,
                        "price": (d.price or 0) / 100.0,
                        "seats_left": max(0, d.capacity - d.booked),
                    }
                    for d in matching_deps
                ]

                items.append({
                    "id": r.id,
                    "tab": "notify",
                    "lead_id": lead.id if lead else None,
                    "name": lead.name if lead else f"Customer ({r.email})",
                    "mobile": r.mobile,
                    "email": r.email,
                    "destination": target_dest or "Any",
                    "people": 1,
                    "month": r.month,
                    "notes": f"Interested in departures during month: {r.month or 'Flexible'}",
                    "status": lead.status if lead else "NEW",
                    "source": "NOTIFY_ME",
                    "assigned_to": lead.assigned_to if lead else None,
                    "assignee_name": assignee_name,
                    "notified_at": r.notified_at.isoformat() if r.notified_at else None,
                    "created_at": r.created_at.isoformat() if r.created_at else None,
                    "matching_departures": dep_matches,
                })

        # ---------------------------------------------------------
        # TAB 3: WAITLIST
        # ---------------------------------------------------------
        elif tab == "waitlist":
            stmt = select(Waitlist).outerjoin(Waitlist.lead)
            if sales_only:
                stmt = stmt.where(Lead.assigned_to == user.id)
            elif assigned_to == "unassigned":
                stmt = stmt.where(or_(Waitlist.lead_id.is_(None), Lead.assigned_to.is_(None)))
            elif assigned_to:
                stmt = stmt.where(Lead.assigned_to == int(assigned_to))

            if status:
                stmt = stmt.where(Waitlist.status == status)
            if date_from:
                stmt = stmt.where(Waitlist.created_at >= datetime.combine(date_from, datetime.min.time()))
            if date_to:
                stmt = stmt.where(Waitlist.created_at <= datetime.combine(date_to, datetime.max.time()))
            if q:
                q_like = f"%{q}%"
                stmt = stmt.where(
                    or_(
                        Waitlist.name.ilike(q_like),
                        Waitlist.mobile.ilike(q_like),
                        Waitlist.email.ilike(q_like),
                    )
                )

            total = self.db.scalar(select(func.count()).select_from(stmt.subquery())) or 0
            reqs = self.db.scalars(
                stmt.order_by(Waitlist.id.desc()).offset((page - 1) * page_size).limit(page_size)
            ).all()

            for w in reqs:
                lead = w.lead
                assignee_name = None
                if lead and lead.assigned_to:
                    assignee_user = self.db.get(User, lead.assigned_to)
                    assignee_name = assignee_user.name if assignee_user else None

                dep = w.departure
                pkg_title = dep.package.title if dep and dep.package else "Group Tour"
                dep_summary = f"{pkg_title} ({dep.departure_city}, {dep.start_date})" if dep else "Departure"

                items.append({
                    "id": w.id,
                    "tab": "waitlist",
                    "lead_id": lead.id if lead else None,
                    "departure_id": w.departure_id,
                    "name": w.name,
                    "mobile": w.mobile,
                    "email": w.email,
                    "destination": dep_summary,
                    "people": w.seats,
                    "notes": f"Waitlisted for {w.seats} seats. Notified: {w.notified_at or 'Never'}",
                    "status": w.status,  # WAITING, NOTIFIED, CONVERTED, CANCELLED
                    "source": "WAITLIST",
                    "assigned_to": lead.assigned_to if lead else None,
                    "assignee_name": assignee_name,
                    "notified_at": w.notified_at.isoformat() if w.notified_at else None,
                    "priority_expires_at": w.priority_expires_at.isoformat() if w.priority_expires_at else None,
                    "created_at": w.created_at.isoformat() if w.created_at else None,
                })

        # ---------------------------------------------------------
        # TAB 4: ENQUIRIES (General Leads)
        # ---------------------------------------------------------
        else:
            stmt = select(Lead).where(
                Lead.source.in_([
                    "WEBSITE", "PACKAGE_ENQUIRY", "GROUP_TOUR_ENQUIRY",
                    "ENQUIRY", "CUSTOM", "WEBSITE_ENQUIRY"
                ])
            )
            if sales_only:
                stmt = stmt.where(Lead.assigned_to == user.id)
            elif assigned_to == "unassigned":
                stmt = stmt.where(Lead.assigned_to.is_(None))
            elif assigned_to:
                stmt = stmt.where(Lead.assigned_to == int(assigned_to))

            if status:
                stmt = stmt.where(Lead.status == status)
            if destination:
                stmt = stmt.where(Lead.destination.ilike(f"%{destination}%"))
            if date_from:
                stmt = stmt.where(Lead.created_at >= datetime.combine(date_from, datetime.min.time()))
            if date_to:
                stmt = stmt.where(Lead.created_at <= datetime.combine(date_to, datetime.max.time()))
            if q:
                q_like = f"%{q}%"
                stmt = stmt.where(
                    or_(
                        Lead.name.ilike(q_like),
                        Lead.mobile.ilike(q_like),
                        Lead.email.ilike(q_like),
                        Lead.destination.ilike(q_like),
                        Lead.message.ilike(q_like),
                    )
                )

            total = self.db.scalar(select(func.count()).select_from(stmt.subquery())) or 0
            leads = self.db.scalars(
                stmt.order_by(Lead.id.desc()).offset((page - 1) * page_size).limit(page_size)
            ).all()

            for l in leads:
                assignee_name = None
                if l.assigned_to:
                    assignee_user = self.db.get(User, l.assigned_to)
                    assignee_name = assignee_user.name if assignee_user else None

                items.append({
                    "id": l.id,
                    "tab": "enquiries",
                    "lead_id": l.id,
                    "name": l.name,
                    "mobile": l.mobile,
                    "email": l.email or "",
                    "destination": l.destination or "Custom",
                    "people": l.people_count or 1,
                    "preferred_dates": l.travel_date,
                    "notes": l.message,
                    "status": l.status,
                    "source": l.source,
                    "assigned_to": l.assigned_to,
                    "assignee_name": assignee_name,
                    "created_at": l.created_at.isoformat() if l.created_at else None,
                })

        return {
            "tab": tab,
            "items": items,
            "total": total,
            "page": page,
            "page_size": page_size,
            "staff_users": staff_users,
        }

    def get_request_detail(self, request_id: int, tab: str, user: User) -> dict:
        sales_only = self._is_sales_only(user)

        lead: Lead | None = None
        detail: dict[str, Any] = {}

        if tab == "private":
            req = self.db.get(GroupRequest, request_id)
            if not req:
                raise NotFoundError(f"Group request {request_id} not found")
            lead = req.lead
            if sales_only and lead and lead.assigned_to != user.id:
                raise ForbiddenError("You can only access requests assigned to you")
            detail = {
                "id": req.id,
                "tab": "private",
                "name": req.name,
                "mobile": req.mobile,
                "destination": req.destination,
                "people": req.people,
                "preferred_dates": req.preferred_dates,
                "notes": req.notes,
                "created_at": req.created_at.isoformat() if req.created_at else None,
            }
        elif tab == "notify":
            req = self.db.get(NotifyRequest, request_id)
            if not req:
                raise NotFoundError(f"Notify request {request_id} not found")
            lead = req.lead
            if sales_only and lead and lead.assigned_to != user.id:
                raise ForbiddenError("You can only access requests assigned to you")
            target_dest = req.package.title if req.package else (req.destination.name if req.destination else "Any")
            detail = {
                "id": req.id,
                "tab": "notify",
                "name": lead.name if lead else f"Customer ({req.email})",
                "mobile": req.mobile,
                "email": req.email,
                "destination": target_dest,
                "month": req.month,
                "notified_at": req.notified_at.isoformat() if req.notified_at else None,
                "created_at": req.created_at.isoformat() if req.created_at else None,
            }
        elif tab == "waitlist":
            req = self.db.get(Waitlist, request_id)
            if not req:
                raise NotFoundError(f"Waitlist entry {request_id} not found")
            lead = req.lead
            if sales_only and lead and lead.assigned_to != user.id:
                raise ForbiddenError("You can only access requests assigned to you")
            dep = req.departure
            detail = {
                "id": req.id,
                "tab": "waitlist",
                "name": req.name,
                "mobile": req.mobile,
                "email": req.email,
                "seats": req.seats,
                "status": req.status,
                "departure_id": req.departure_id,
                "departure_title": dep.package.title if dep and dep.package else "Departure",
                "start_date": str(dep.start_date) if dep else None,
                "city": dep.departure_city if dep else None,
                "notified_at": req.notified_at.isoformat() if req.notified_at else None,
                "created_at": req.created_at.isoformat() if req.created_at else None,
            }
        else:
            lead = self.db.get(Lead, request_id)
            if not lead:
                raise NotFoundError(f"Enquiry {request_id} not found")
            if sales_only and lead.assigned_to != user.id:
                raise ForbiddenError("You can only access enquiries assigned to you")
            detail = {
                "id": lead.id,
                "tab": "enquiries",
                "name": lead.name,
                "mobile": lead.mobile,
                "email": lead.email,
                "destination": lead.destination,
                "people": lead.people_count,
                "notes": lead.message,
                "status": lead.status,
                "source": lead.source,
                "created_at": lead.created_at.isoformat() if lead.created_at else None,
            }

        activities = []
        if lead:
            act_stmt = select(LeadActivity).where(LeadActivity.lead_id == lead.id).order_by(LeadActivity.id.desc())
            for a in self.db.scalars(act_stmt).all():
                creator_name = "System"
                if a.created_by:
                    c_user = self.db.get(User, a.created_by)
                    creator_name = c_user.name if c_user else "Staff"
                activities.append({
                    "id": a.id,
                    "kind": a.kind,
                    "text": a.text,
                    "created_by": creator_name,
                    "created_at": a.created_at.isoformat() if a.created_at else None,
                })

        detail["lead"] = {
            "id": lead.id if lead else None,
            "status": lead.status if lead else "NEW",
            "assigned_to": lead.assigned_to if lead else None,
            "activities": activities,
        }
        return detail

    def assign_request(self, request_id: int, tab: str, user_id: int | None, current_user: User) -> dict:
        lead = self._get_or_create_lead_for_request(request_id, tab)
        old_assigned = lead.assigned_to
        lead.assigned_to = user_id

        target_user = self.db.get(User, user_id) if user_id else None
        target_name = target_user.name if target_user else "Unassigned"

        act = LeadActivity(
            lead_id=lead.id,
            kind="STATUS",
            text=f"Assigned to {target_name} by {current_user.name}",
            created_by=current_user.id,
        )
        self.db.add(act)
        self.db.commit()
        return {"success": True, "assigned_to": user_id, "assignee_name": target_name}

    def bulk_assign(self, request_ids: list[int], tab: str, user_id: int, current_user: User) -> dict:
        target_user = self.db.get(User, user_id)
        if not target_user:
            raise NotFoundError(f"Staff user {user_id} not found")

        count = 0
        for rid in request_ids:
            try:
                lead = self._get_or_create_lead_for_request(rid, tab)
                lead.assigned_to = user_id
                act = LeadActivity(
                    lead_id=lead.id,
                    kind="STATUS",
                    text=f"Bulk assigned to {target_user.name} by {current_user.name}",
                    created_by=current_user.id,
                )
                self.db.add(act)
                count += 1
            except Exception:
                continue

        self.db.commit()
        return {"success": True, "count": count, "assigned_to": user_id, "assignee_name": target_user.name}

    def change_status(self, request_id: int, tab: str, new_status: str, current_user: User) -> dict:
        lead = self._get_or_create_lead_for_request(request_id, tab)
        old_status = lead.status
        lead.status = new_status

        if tab == "waitlist":
            w = self.db.get(Waitlist, request_id)
            if w:
                w_status_map = {
                    "NEW": "WAITING",
                    "CONTACTED": "NOTIFIED",
                    "QUOTED": "NOTIFIED",
                    "CONVERTED": "CONVERTED",
                    "CLOSED": "CANCELLED",
                }
                w.status = w_status_map.get(new_status, new_status)

        act = LeadActivity(
            lead_id=lead.id,
            kind="STATUS",
            text=f"Status changed from {old_status} to {new_status} by {current_user.name}",
            created_by=current_user.id,
        )
        self.db.add(act)
        self.db.commit()
        return {"success": True, "status": new_status}

    def add_activity(self, request_id: int, tab: str, kind: str, text: str, current_user: User) -> dict:
        lead = self._get_or_create_lead_for_request(request_id, tab)
        act = LeadActivity(
            lead_id=lead.id,
            kind=kind.upper(),  # NOTE, CALL, WHATSAPP, STATUS, QUOTE
            text=text,
            created_by=current_user.id,
        )
        self.db.add(act)
        self.db.commit()
        self.db.refresh(act)
        return {
            "id": act.id,
            "kind": act.kind,
            "text": act.text,
            "created_by": current_user.name,
            "created_at": act.created_at.isoformat() if act.created_at else None,
        }

    def convert_to_quote(self, request_id: int, tab: str, current_user: User) -> dict:
        lead = self._get_or_create_lead_for_request(request_id, tab)
        lead.status = "QUOTED"
        act = LeadActivity(
            lead_id=lead.id,
            kind="QUOTE",
            text=f"Converted to Quote by {current_user.name}",
            created_by=current_user.id,
        )
        self.db.add(act)
        self.db.commit()
        return {"success": True, "status": "QUOTED"}

    def notify_departure(self, notify_request_id: int, departure_id: int, current_user: User) -> dict:
        req = self.db.get(NotifyRequest, notify_request_id)
        if not req:
            raise NotFoundError(f"Notify request {notify_request_id} not found")
        dep = self.db.get(Departure, departure_id)
        if not dep:
            raise NotFoundError(f"Departure {departure_id} not found")

        lead = self._get_or_create_lead_for_request(notify_request_id, "notify")
        now = datetime.now(timezone.utc)
        req.notified_at = now

        pkg_title = dep.package.title if dep.package else "Group Tour"
        msg = f"Upcoming Departure Alert: {pkg_title} departing from {dep.departure_city} on {dep.start_date}! Few seats remaining."

        # Send WhatsApp & Email using NotificationAdapter
        NotificationAdapter.send_whatsapp(req.mobile, msg)
        NotificationAdapter.send_email(req.email, f"New Departure Available: {pkg_title}", msg)

        act = LeadActivity(
            lead_id=lead.id,
            kind="SYSTEM",
            text=f"Sent departure notification for {pkg_title} ({dep.start_date}) to {req.mobile} by {current_user.name}",
            created_by=current_user.id,
        )
        self.db.add(act)
        self.db.commit()
        return {"success": True, "notified_at": now.isoformat(), "departure_id": departure_id}

    def export_csv(
        self,
        user: User,
        tab: str = "private",
        status: str | None = None,
        assigned_to: str | None = None,
        destination: str | None = None,
        date_from: date | None = None,
        date_to: date | None = None,
        q: str | None = None,
    ) -> str:
        data = self.list_requests(
            user=user,
            tab=tab,
            status=status,
            assigned_to=assigned_to,
            destination=destination,
            date_from=date_from,
            date_to=date_to,
            q=q,
            page=1,
            page_size=1000,
        )

        output = io.StringIO()
        writer = csv.writer(output)
        writer.writerow([
            "ID", "Tab", "Customer Name", "Mobile", "Email", "Destination",
            "People", "Preferred Dates", "Status", "Assignee", "Source", "Created At", "Notes"
        ])

        for item in data["items"]:
            writer.writerow([
                item["id"],
                item["tab"],
                item["name"],
                item["mobile"],
                item["email"],
                item["destination"],
                item["people"],
                item.get("preferred_dates") or item.get("month") or "",
                item["status"],
                item.get("assignee_name") or "Unassigned",
                item["source"],
                item["created_at"],
                item.get("notes") or "",
            ])

        return output.getvalue()

    def _get_or_create_lead_for_request(self, request_id: int, tab: str) -> Lead:
        if tab == "private":
            req = self.db.get(GroupRequest, request_id)
            if not req:
                raise NotFoundError(f"Group request {request_id} not found")
            if req.lead:
                return req.lead
            lead = self._ensure_lead_for_request(
                name=req.name,
                mobile=req.mobile,
                email="",
                destination=req.destination,
                people=req.people,
                source="PRIVATE_GROUP",
                notes=req.notes,
            )
            req.lead_id = lead.id
            self.db.commit()
            return lead

        elif tab == "notify":
            req = self.db.get(NotifyRequest, request_id)
            if not req:
                raise NotFoundError(f"Notify request {request_id} not found")
            if req.lead:
                return req.lead
            dest = req.package.title if req.package else (req.destination.name if req.destination else "Any")
            lead = self._ensure_lead_for_request(
                name=f"Notify ({req.email})",
                mobile=req.mobile,
                email=req.email,
                destination=dest,
                people=1,
                source="NOTIFY_ME",
                notes=f"Interested in month {req.month}",
            )
            req.lead_id = lead.id
            self.db.commit()
            return lead

        elif tab == "waitlist":
            w = self.db.get(Waitlist, request_id)
            if not w:
                raise NotFoundError(f"Waitlist entry {request_id} not found")
            if w.lead:
                return w.lead
            dep = w.departure
            dest = dep.package.title if dep and dep.package else "Group Tour"
            lead = self._ensure_lead_for_request(
                name=w.name,
                mobile=w.mobile,
                email=w.email,
                destination=dest,
                people=w.seats,
                source="WAITLIST",
                notes=f"Waitlisted for {w.seats} seats",
            )
            w.lead_id = lead.id
            self.db.commit()
            return lead

        else:
            lead = self.db.get(Lead, request_id)
            if not lead:
                raise NotFoundError(f"Enquiry {request_id} not found")
            return lead
