from typing import Protocol

from .models import Workshop, WorkshopSummary


class WorkshopRepository(Protocol):
    def list_workshops(self) -> list[WorkshopSummary]: ...
    def get_workshop(self, workshop_id: str) -> Workshop | None: ...
