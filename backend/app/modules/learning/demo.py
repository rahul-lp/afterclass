from sqlalchemy.orm import Session

from app.modules.instruction.repository import WorkshopRepository

from .persistence import SqlLearningRepository
from .service import LearningService


def seed_demo(db: Session, workshops: WorkshopRepository, learner_id: str, profile: str) -> None:
    history = SqlLearningRepository(db, learner_id)
    learning = LearningService(workshops, history)
    if profile == "aanya":
        learning.ask("paper-folding", "How do I keep the paper edges aligned?")
        return

    workshop_id = "pour-over" if profile == "rohan" else "paper-folding"
    activity = learning.workshop(workshop_id).activities[0]
    attempt = learning.start(workshop_id, activity["id"])
    attempt = learning.prepare(attempt.id, attempt.version, "Practising at home", None)
    attempt = learning.complete_step(attempt.id, attempt.version, attempt.steps[0]["id"])
    if profile == "meera":
        attempt = learning.transition(attempt.id, attempt.version, "finish-early", "Practised the first fold.")
        learning.journal(attempt.id, "The edges lined up when I held the corners steady.", "Make the next crease slowly.")
