from .models import Workshop, WorkshopSummary
from .repository import WorkshopRepository


class WorkshopService:
    def __init__(self, repository: WorkshopRepository):
        self.repository = repository

    def list_workshops(self) -> list[WorkshopSummary]:
        return self.repository.list_workshops()

    def get_workshop(self, workshop_id: str) -> Workshop | None:
        return self.repository.get_workshop(workshop_id)
