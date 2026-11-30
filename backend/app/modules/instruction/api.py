from fastapi import APIRouter, HTTPException

from .models import Workshop, WorkshopSummary
from .service import WorkshopService


def workshop_routes(service: WorkshopService) -> APIRouter:
    router = APIRouter(prefix="/api/v1/workshops", tags=["workshops"])

    @router.get("")
    def list_workshops() -> list[WorkshopSummary]:
        return service.list_workshops()

    @router.get("/{workshop_id}")
    def get_workshop(workshop_id: str) -> Workshop:
        workshop = service.get_workshop(workshop_id)
        if workshop is None:
            raise HTTPException(status_code=404, detail="Workshop not found")
        return workshop

    return router
