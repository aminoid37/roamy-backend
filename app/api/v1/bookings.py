from fastapi import APIRouter, Depends, Query, Response
from fastapi.responses import HTMLResponse
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.api.dependencies import get_current_user, require_permission
from app.database.session import get_db
from app.models import User
from app.repositories.booking_repository import BookingRepository
from app.schemas.booking import BookingIn, BookingOut, PaymentIn
from app.services.booking_service import BookingService

router = APIRouter(prefix="/bookings", tags=["Bookings"])


class CancelBookingIn(BaseModel):
    reason: str = ""


@router.post("", response_model=BookingOut, status_code=201)
def create_booking(data: BookingIn, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    return BookingService(db).create(user, data)


@router.get("/me", response_model=list[BookingOut])
def my_bookings(db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    return BookingRepository(db).for_customer(user.id)


@router.get("", response_model=list[BookingOut])
def all_bookings(db: Session = Depends(get_db), _: User = Depends(require_permission("booking.view"))):
    return BookingRepository(db).list_all()


@router.get("/{booking_id}", response_model=BookingOut)
def get_booking(booking_id: int, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    return BookingService(db).get_for(user, booking_id)


@router.post("/{booking_id}/pay", response_model=BookingOut, summary="Mock payment")
def pay(booking_id: int, data: PaymentIn, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    return BookingService(db).pay(user, booking_id, data)


@router.post("/{booking_id}/cancel", response_model=BookingOut, summary="Cancel booking and free seats")
def cancel_booking(
    booking_id: int,
    data: CancelBookingIn | None = None,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    reason = data.reason if data else ""
    return BookingService(db).cancel(user, booking_id, reason=reason)


@router.get("/{booking_id}/invoice", response_class=HTMLResponse, summary="Download / View HTML Tax Invoice")
def get_booking_invoice(
    booking_id: int,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    booking = BookingService(db).get_for(user, booking_id)
    pkg = booking.package
    dep = booking.departure
    breakdown = booking.price_breakdown or {}

    total_inr = booking.total_amount / 100
    paid_inr = booking.paid_amount / 100
    due_inr = max(0, total_inr - paid_inr)
    gst_inr = (breakdown.get("gst") or 0) / 100
    subtotal_inr = (breakdown.get("subtotal") or 0) / 100

    travellers_rows = "".join(
        f"<tr><td>{t.get('name', 'N/A')}</td><td>{t.get('age', '-')}</td><td>{t.get('gender', '-')}</td><td>{t.get('room_type', breakdown.get('room_type', 'twin'))}</td></tr>"
        for t in (booking.travellers or [])
    ) or "<tr><td colspan='4'>Lead Passenger Only</td></tr>"

    html = f"""<!DOCTYPE html>
<html>
<head>
  <meta charset="utf-8">
  <title>Invoice - {booking.reference}</title>
  <style>
    body {{ font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif; margin: 40px; color: #2D3748; }}
    .header {{ display: flex; justify-content: space-between; border-bottom: 2px solid #E2E8F0; padding-bottom: 20px; }}
    .brand {{ font-size: 28px; font-weight: bold; color: #0D9488; }}
    .badge {{ display: inline-block; padding: 4px 12px; border-radius: 9999px; font-size: 13px; font-weight: 600; text-transform: uppercase; background: #DEF7EC; color: #03543F; }}
    .badge.cancelled {{ background: #FDE8E8; color: #9B1C1C; }}
    .details {{ display: grid; grid-template-columns: 1fr 1fr; gap: 20px; margin: 30px 0; }}
    table {{ width: 100%; border-collapse: collapse; margin: 20px 0; }}
    th, td {{ padding: 10px 12px; border-bottom: 1px solid #E2E8F0; text-align: left; }}
    th {{ background: #F7FAFC; font-weight: 600; }}
    .summary {{ width: 320px; margin-left: auto; margin-top: 20px; }}
    .summary-row {{ display: flex; justify-content: space-between; padding: 6px 0; font-size: 15px; }}
    .summary-row.total {{ font-size: 18px; font-weight: bold; border-top: 2px solid #CBD5E0; padding-top: 10px; color: #1A202C; }}
    .print-btn {{ margin-bottom: 20px; padding: 8px 16px; background: #0D9488; color: white; border: none; border-radius: 6px; cursor: pointer; }}
    @media print {{ .print-btn {{ display: none; }} body {{ margin: 0; }} }}
  </style>
</head>
<body>
  <button class="print-btn" onclick="window.print()">Print / Save as PDF</button>
  <div class="header">
    <div>
      <div class="brand">Roamy Vibes</div>
      <p style="margin: 4px 0; color: #718096; font-size: 14px;">Fixed Departure & Group Tour Specialist</p>
      <p style="margin: 2px 0; color: #718096; font-size: 14px;">support@roamyvibes.com | +91 98765 43210</p>
    </div>
    <div style="text-align: right;">
      <h2>TAX INVOICE</h2>
      <p style="margin: 4px 0;"><strong>Invoice Ref:</strong> {booking.reference}</p>
      <p style="margin: 4px 0;"><strong>Date:</strong> {booking.created_at.strftime('%d %b %Y') if booking.created_at else ''}</p>
      <div class="badge {'cancelled' if booking.status == 'CANCELLED' else ''}">{booking.status}</div>
    </div>
  </div>

  <div class="details">
    <div>
      <h4 style="margin-bottom: 8px;">Billed To</h4>
      <p style="margin: 2px 0;"><strong>User ID:</strong> #{booking.customer_id}</p>
      <p style="margin: 2px 0;"><strong>Travel Date:</strong> {booking.travel_date}</p>
      <p style="margin: 2px 0;"><strong>Passengers:</strong> {booking.adults} Adults, {booking.children} Children</p>
    </div>
    <div>
      <h4 style="margin-bottom: 8px;">Tour Details</h4>
      <p style="margin: 2px 0;"><strong>Tour:</strong> {pkg.title if pkg else 'Group Departure'}</p>
      <p style="margin: 2px 0;"><strong>Departure City:</strong> {dep.departure_city if dep else 'N/A'}</p>
      <p style="margin: 2px 0;"><strong>Duration:</strong> {getattr(pkg, 'duration_days', 0)} Days / {getattr(pkg, 'duration_nights', 0)} Nights</p>
    </div>
  </div>

  <h4>Passenger List</h4>
  <table>
    <thead>
      <tr><th>Name</th><th>Age</th><th>Gender</th><th>Room / Arrangement</th></tr>
    </thead>
    <tbody>
      {travellers_rows}
    </tbody>
  </table>

  <h4>Financial Breakdown</h4>
  <div class="summary">
    <div class="summary-row"><span>Base Package Subtotal:</span><span>₹{subtotal_inr:,.2f}</span></div>
    <div class="summary-row"><span>GST ({breakdown.get('gst_percent', 5)}%):</span><span>₹{gst_inr:,.2f}</span></div>
    <div class="summary-row total"><span>Total Amount:</span><span>₹{total_inr:,.2f}</span></div>
    <div class="summary-row" style="color: #0D9488; font-weight: 600;"><span>Amount Paid:</span><span>₹{paid_inr:,.2f}</span></div>
    <div class="summary-row" style="color: #E53E3E; font-weight: 600;"><span>Balance Due:</span><span>₹{due_inr:,.2f}</span></div>
  </div>

  <div style="margin-top: 50px; font-size: 13px; color: #A0AEC0; border-top: 1px solid #E2E8F0; padding-top: 15px;">
    Thank you for choosing Roamy Vibes! Please carry valid government photo IDs for all travellers. For cancellations or assistance, contact support@roamyvibes.com.
  </div>
</body>
</html>
"""
    return HTMLResponse(content=html)
