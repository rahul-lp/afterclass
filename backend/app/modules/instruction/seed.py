import hashlib
import json
from pathlib import Path

from sqlalchemy import update
from sqlalchemy.orm import Session

from .persistence import ActivityRow, KnowledgeRow, SourceRow, WorkshopRow
from .seed_schema import WorkshopSeed


def fingerprint(content: dict) -> str:
    payload = json.dumps(content, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(payload.encode()).hexdigest()


def read_workshops(directory: Path) -> list[WorkshopSeed]:
    paths = sorted(directory.glob("*.json"))
    if not paths:
        raise ValueError(f"No workshop JSON files found in {directory}")
    workshops: list[WorkshopSeed] = []
    for path in paths:
        try:
            workshops.append(WorkshopSeed.model_validate_json(path.read_text(encoding="utf-8")))
        except ValueError as error:
            raise ValueError(f"Invalid workshop fixture {path}: {error}") from error
    if len({workshop.id for workshop in workshops}) != len(workshops):
        raise ValueError("Workshop IDs must be unique across seed files")
    return workshops


def save_revision(db: Session, model, workshop_id: str, content: dict, **references: str) -> str:
    revision = fingerprint(content)
    row = db.get(model, (workshop_id, content["id"], revision))
    if row is None:
        db.add(model(workshop_id=workshop_id, id=content["id"], revision=revision, current=True, content=content, **references))
    else:
        row.current = True
    return revision


def import_workshop(db: Session, workshop: WorkshopSeed) -> None:
    db.merge(WorkshopRow(**workshop.model_dump(exclude={"schema_version", "activities", "sources", "knowledge"})))
    db.flush()
    for model in (SourceRow, KnowledgeRow):
        db.execute(update(model).where(model.workshop_id == workshop.id).values(current=False))
    db.execute(update(ActivityRow).where(ActivityRow.workshop_id == workshop.id).values(available=False))

    source_revisions = {
        source.id: save_revision(db, SourceRow, workshop.id, source.model_dump())
        for source in workshop.sources
    }
    db.flush()
    for item in workshop.knowledge:
        source_revision = source_revisions[item.source_id]
        save_revision(
            db, KnowledgeRow, workshop.id,
            {**item.model_dump(), "source_revision": source_revision},
            source_id=item.source_id, source_revision=source_revision,
        )
    for position, item in enumerate(workshop.activities):
        db.merge(ActivityRow(
            workshop_id=workshop.id, id=item.id, position=position,
            available=True, content=item.model_dump(),
        ))
