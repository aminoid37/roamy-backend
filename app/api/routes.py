from fastapi import APIRouter

from app.api.v1 import (
    admin_departures,
    admin_notifications,
    admin_requests,
    ai,
    ai_receptionist,
    auth,
    auth_reset,
    bookings,
    categories,
    dashboard,
    departures,
    destinations,
    group_tour_page_settings,
    health,
    landing,
    leads,
    packages,
    regions,
    uploads,
    users,
)

api_router = APIRouter()
for module in (
    health,
    auth,
    auth_reset,
    users,
    destinations,
    regions,
    categories,
    packages,
    departures,
    landing,
    leads,
    bookings,
    dashboard,
    admin_notifications,
    ai,
    ai_receptionist,
    uploads,
):
    api_router.include_router(module.router)

api_router.include_router(departures.notify_router)
api_router.include_router(departures.group_req_router)
api_router.include_router(departures.tour_leader_router)
api_router.include_router(admin_departures.router)
api_router.include_router(admin_requests.router)
api_router.include_router(group_tour_page_settings.router)
