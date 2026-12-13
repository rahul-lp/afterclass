import json
import os
import tempfile
import unittest
from datetime import UTC, datetime, timedelta
from pathlib import Path
from unittest.mock import patch

from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from app.config import Settings
from app.db import create_database
from app.main import create_app
from app.modules.identity.persistence import LearnerRow
from app.modules.instruction.persistence import KnowledgeRow, SqlWorkshopRepository
from app.modules.instruction.seed import read_workshops
from app.modules.learning.persistence import ObservationRow, PracticeRow, SqlLearningRepository
from app.modules.learning.service import LearningService
from app.seed import main as seed_main

ROOT = Path(__file__).resolve().parents[1]
FIXTURES = ROOT.parent / "data/seed/workshops"


class WorkshopCatalogueTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.directory = Path(self.temp.name)
        self.seed_dir = self.directory / "workshops"
        self.seed_dir.mkdir()
        for fixture in FIXTURES.glob("*.json"):
            (self.seed_dir / fixture.name).write_bytes(fixture.read_bytes())
        self.url = f"sqlite:///{self.directory / 'test.sqlite3'}"
        self.settings = Settings(self.url, self.seed_dir)

    def migrate(self):
        with patch.dict(os.environ, {"DATABASE_URL": self.url}):
            command.upgrade(Config(str(ROOT / "alembic.ini")), "head")

    def seed(self):
        with (
            patch.dict(os.environ, {"DATABASE_URL": self.url, "WORKSHOP_SEED_DIR": str(self.seed_dir)}),
            patch("sys.argv", ["seed"]),
        ):
            seed_main()

    def test_practice_countdowns_can_run_sequentially_and_are_owner_scoped(self):
        self.migrate()
        self.seed()
        with TestClient(create_app(self.settings)) as client, patch(
            "app.modules.learning.persistence.now_ms", return_value=100_000,
        ) as clock:
            client.post("/api/v1/learning/identity")
            practice = client.post("/api/v1/learning/workshops/paper-folding/practices",
                                   json={"activity_id": "fold-a-kite-base"}).json()
            path = f"/api/v1/learning/practices/{practice['id']}"
            url = f"{path}/timer"
            client.post(f"{path}/prepare", json={"version": practice["version"]})

            def action(name, revision, seconds=None, status=200):
                response = client.post(url, json={"action": name, "revision": revision, "duration_seconds": seconds,
                                                  "label": None, "preset_id": None})
                self.assertEqual(response.status_code, status, response.text)
                return response.json()

            self.assertEqual(client.get(url).json()["status"], "idle")
            first = action("start", 0, 5)["timer"]
            self.assertEqual(first["remaining_ms"], 5000)
            action("start", 0, 9, status=409)
            self.assertEqual(action("start", 1, 9)["outcome"], "already_active")
            clock.return_value = 102_000
            paused = action("pause", 1)["timer"]
            self.assertEqual((paused["status"], paused["remaining_ms"]), ("paused", 3000))
            clock.return_value = 110_000
            self.assertEqual(client.get(url).json()["remaining_ms"], 3000)
            self.assertEqual(action("resume", 2)["timer"]["status"], "running")
            clock.return_value = 114_000
            self.assertEqual(client.get(url).json()["status"], "expired")
            second = action("start", 3, 60)["timer"]
            self.assertNotEqual(second["run_id"], first["run_id"])
            self.assertEqual(action("stop", 4)["timer"]["status"], "stopped")
            action("start", 5, 20)
            self.assertEqual(client.post(f"{path}/transition", json={"version": 1, "action": "finish-early"}).status_code, 200)
            self.assertEqual(client.get(url).json()["status"], "stopped")
            with TestClient(create_app(self.settings)) as other:
                other.post("/api/v1/learning/identity")
                self.assertEqual(other.get(url).status_code, 404)

    def test_practice_history_counts_all_owned_attempts_and_returns_bounded_workshop_details(self):
        self.migrate()
        self.seed()
        engine = create_database(self.url)
        self.addCleanup(engine.dispose)
        workshop = "paper-folding"
        activity = "fold-a-kite-base"
        fixtures = {item.id: item for item in read_workshops(self.seed_dir)}
        other_activity = next(item.id for item in fixtures[workshop].activities if item.id != activity)
        started = datetime(2026, 1, 1, tzinfo=UTC)

        def attempt(learner, identifier, activity_id, offset, *, workshop_id=workshop, status="completed"):
            return PracticeRow(id=identifier, learner_id=learner, workshop_id=workshop_id, activity_id=activity_id,
                               title=identifier, steps=[{"id": "fold", "title": "First fold", "instruction": ""}],
                               context="", focus="", status=status, completed_steps=int(status == "completed"),
                               version=1, created_at=started + timedelta(minutes=offset))

        with Session(engine) as db, db.begin():
            db.add_all([LearnerRow(id="learner-a", token_hash="hash-a"), LearnerRow(id="learner-b", token_hash="hash-b")])
            db.flush()
            db.add_all([
                attempt("learner-a", "current", activity, 60),
                attempt("learner-a", "older-same-activity", activity, 0),
                *[attempt("learner-a", f"prior-{n}", other_activity, n + 1) for n in range(6)],
                attempt("learner-a", "partial", other_activity, 8, status="partial"),
                attempt("learner-a", "other-workshop", fixtures["pour-over"].activities[0].id, 40,
                        workshop_id="pour-over"),
                attempt("learner-b", "other-profile", activity, 50),
            ])
            db.flush()
            repo = SqlLearningRepository(db, "learner-a")
            repo.save_journal("older-same-activity", "The corners matched.", "Hold the tips steady.",
                              {"discovery": "A slower crease helped.", "experiment": "Try thinner paper."})
            db.add(ObservationRow(practice_id="older-same-activity", turn_id="observation", step_id="fold",
                                  plan_revision=1, text="The corners matched."))
            db.flush()
            workshops = SqlWorkshopRepository(sessionmaker(engine))
            learning = LearningService(workshops, repo)
            result = learning.practice_history(workshop, "current")
            self.assertEqual(result["summary"], {"prior_attempt_count": 8, "completed_count": 8,
                                                  "includes_current_in_completed_count": True})
            self.assertEqual([row["activity"]["title"] for row in result["recent_attempts"]],
                             ["partial", "prior-5", "prior-4", "prior-3", "prior-2"])
            self.assertIsNone(result["recent_attempts"][0]["journal"])
            previous = result["previous_attempt_for_current_activity"]
            self.assertEqual(previous["journal"]["planned_experiment"], "Try thinner paper.")
            self.assertEqual(previous["observations"], [{"step_title": "First fold", "text": "The corners matched."}])
            other = LearningService(workshops, SqlLearningRepository(db, "learner-b"))
            first = other.practice_history(workshop, "other-profile")
            self.assertEqual(first["summary"]["prior_attempt_count"], 0)
            self.assertEqual(first["recent_attempts"], [])

    def test_clean_start_and_restart(self):
        with TestClient(create_app(self.settings)) as client:
            self.assertEqual(client.get("/healthz").status_code, 503)
        self.migrate()
        self.seed()
        for _ in range(2):
            with TestClient(create_app(self.settings)) as client:
                self.assertEqual(client.get("/healthz").status_code, 200)
                listing = client.get("/api/v1/workshops")
                self.assertCountEqual([item["id"] for item in listing.json()], [
                    "paper-folding", "pour-over", "south-indian-cooking", "baking-fundamentals",
                ])
                detail = client.get("/api/v1/workshops/paper-folding")
                self.assertEqual(detail.status_code, 200)
                self.assertTrue(detail.json()["summary"]["illustrative"])
                self.assertEqual(detail.json()["summary"]["held_on"], "2026-11-14")
                self.assertEqual(detail.json()["summary"]["instructor_avatar"], "maya-sen")
                self.assertIn("kite-base-demo", {source["id"] for source in detail.json()["sources"]})
                self.assertEqual(client.get("/api/v1/workshops/missing").status_code, 404)

    def test_demo_profiles_preserve_and_isolate_practice_history(self):
        self.migrate()
        self.seed()
        settings = Settings(self.url, self.seed_dir, demo_profiles=True)
        app = create_app(settings)
        with TestClient(app) as client:
            prefix = "/api/v1/learning"
            demo = f"{prefix}/identity/profiles"
            self.assertEqual(client.get(f"{prefix}/home").status_code, 401)
            client.post(f"{prefix}/identity")
            personal = client.cookies.get("afterclass_learner")
            self.assertEqual(client.get(f"{prefix}/home").json(), {"continuation": None, "reflections": []})
            self.assertEqual(client.post(demo, json={"profile": "rohan"}).status_code, 204)
            active = client.get(f"{prefix}/home").json()["continuation"]
            self.assertEqual(active["status"], "active")
            path = f"{prefix}/practices/{active['id']}"
            self.assertEqual(client.get(path).status_code, 200)

            self.assertEqual(client.post(demo, json={"profile": "meera"}).status_code, 204)
            self.assertEqual(client.get(path).status_code, 404)
            self.assertEqual(len(client.get(f"{prefix}/home").json()["reflections"]), 1)
            self.assertEqual(client.post(demo, json={"profile": "aanya"}).status_code, 204)
            overview = client.get(f"{prefix}/workshops/paper-folding").json()
            self.assertEqual(len(overview["recall"]), 1)
            self.assertFalse(overview["practices"])

            self.assertEqual(client.post(demo, json={"profile": "rohan"}).status_code, 204)
            self.assertEqual(client.get(f"{prefix}/home").json()["continuation"]["id"], active["id"])
            with TestClient(app) as other:
                self.assertEqual(other.post(demo, json={"profile": "rohan"}).status_code, 204)
                self.assertEqual(other.get(path).status_code, 404)
            self.assertEqual(client.post(demo, json={"profile": "personal"}).status_code, 204)
            self.assertEqual(client.cookies.get("afterclass_learner"), personal)
        with TestClient(create_app(self.settings)) as client:
            self.assertEqual(client.get(demo).status_code, 404)

    def test_repeat_seed_and_source_revision_preserve_history(self):
        self.migrate()
        self.seed()
        self.seed()
        engine = create_database(self.url)
        self.addCleanup(engine.dispose)
        with Session(engine) as db, db.begin():
            db.add(LearnerRow(id="existing-learner", token_hash="example"))
            originals = list(db.scalars(select(KnowledgeRow)))
            original_count = sum(len(workshop.knowledge) for workshop in read_workshops(self.seed_dir))
            self.assertEqual(len(originals), original_count)
            original_keys = {(row.workshop_id, row.id, row.revision) for row in originals}

        path = self.seed_dir / "paper-folding.json"
        fixture = json.loads(path.read_text())
        source = fixture["sources"][0]
        updated_count = sum(item["source_id"] == source["id"] for item in fixture["knowledge"])
        source["title"] = "Updated attribution title"
        path.write_text(json.dumps(fixture))
        self.seed()
        with Session(engine) as db:
            rows = list(db.scalars(select(KnowledgeRow)))
            self.assertEqual(len(rows), original_count + updated_count)
            self.assertTrue(original_keys <= {(row.workshop_id, row.id, row.revision) for row in rows})
            self.assertEqual(sum(item.current for item in rows), original_count)
            self.assertIsNotNone(db.get(LearnerRow, "existing-learner"))

    def test_reject_invalid_provenance_reference(self):
        path = self.seed_dir / "paper-folding.json"
        fixture = json.loads(path.read_text())
        fixture["knowledge"][0]["source_id"] = "missing-source"
        path.write_text(json.dumps(fixture))
        with self.assertRaisesRegex(ValueError, "unknown source missing-source"):
            read_workshops(self.seed_dir)

    def test_learning_journey_with_isolated_persistent_history(self):
        self.migrate()
        self.seed()
        base = "/api/v1/learning"
        workshop = f"{base}/workshops/paper-folding"
        with TestClient(create_app(self.settings)) as client:
            self.assertEqual(client.get(workshop).status_code, 401)
            identity = client.post(f"{base}/identity")
            self.assertEqual(identity.status_code, 204)
            self.assertIn("HttpOnly", identity.headers["set-cookie"])
            self.assertNotIn("set-cookie", client.post(f"{base}/identity").headers)
            cookie = client.cookies["afterclass_learner"]
            answer = client.post(f"{workshop}/recall", json={"question": "What did the instructor say about the kite base?"})
            self.assertEqual(answer.status_code, 201, answer.text)
            citation = answer.json()["citation"]
            detail = client.get("/api/v1/workshops/paper-folding").json()
            self.assertTrue(any(
                item["text"] == citation["passage"] and item["revision"] == citation["knowledge_revision"]
                for item in detail["knowledge"]
            ))
            self.assertTrue(citation["illustrative"])
            gap = client.post(f"{workshop}/recall", json={
                "question": "What temperature should the oven be?", "parent_id": answer.json()["id"],
            })
            self.assertIsNone(gap.json()["citation"])
            self.assertEqual(gap.json()["parent_id"], answer.json()["id"])
            self.assertEqual(client.post(f"{base}/workshops/pour-over/recall", json={
                "question": "What about this?", "parent_id": answer.json()["id"],
            }).status_code, 404)
            other = client.get(f"{base}/workshops/pour-over").json()
            self.assertEqual(other["recall"], [])
            self.assertEqual(other["practices"], [])
            activity = {"activity_id": "fold-a-kite-base"}
            created = client.post(f"{workshop}/practices", json=activity)
            self.assertEqual(created.status_code, 201, created.text)
            practice = created.json()
            self.assertTrue(practice["started_at"])
            self.assertEqual(client.get(workshop).json()["practices"][0]["started_at"], practice["started_at"])
            path = f"{base}/practices/{practice['id']}"
            journal = {"reflection": "My corners drifted.", "improvement_focus": "Check alignment before pressing."}
            self.assertEqual(client.put(f"{path}/journal", json=journal).status_code, 409)
            ready = client.post(f"{path}/prepare", json={"version": 0, "context": "One square sheet"})
            self.assertEqual(ready.status_code, 200, ready.text)
            version = ready.json()["version"]
            first, second, *_ = practice["steps"]
            self.assertEqual(client.post(
                f"{path}/complete-step", json={"step_id": second["id"], "version": version}
            ).status_code, 409)
            step = {"step_id": first["id"], "version": version}
            completed = client.post(f"{path}/complete-step", json=step)
            self.assertEqual(completed.json()["completed_steps"], 1)
            self.assertEqual(client.post(f"{path}/complete-step", json=step).status_code, 409)
            progress = completed.json()
            for remaining in practice["steps"][1:]:
                response = client.post(f"{path}/complete-step", json={
                    "step_id": remaining["id"], "version": progress["version"],
                })
                self.assertEqual(response.status_code, 200, response.text)
                progress = response.json()
            self.assertEqual(progress["status"], "completed")
            saved = client.put(f"{path}/journal", json=journal)
            self.assertEqual(saved.status_code, 200, saved.text)
            journal["reflection"] = "The corners drifted during the first fold."
            edited = client.put(f"{path}/journal", json=journal)
            self.assertEqual(edited.json()["id"], saved.json()["id"])

        self.seed()
        with TestClient(create_app(self.settings)) as other:
            other.post(f"{base}/identity")
            self.assertEqual(other.get(path).status_code, 404)
            self.assertEqual(other.put(f"{path}/journal", json=journal).status_code, 404)
            self.assertEqual(other.get(workshop).json(), {"recall": [], "practices": []})
            self.assertEqual(other.post(f"{workshop}/recall", json={
                "question": "Can I see it?", "parent_id": answer.json()["id"],
            }).status_code, 404)
            self.assertEqual(other.post(f"{workshop}/practices", json=activity).json()["focus"], "")

        with TestClient(create_app(self.settings)) as returning:
            returning.cookies.set("afterclass_learner", cookie)
            state = returning.get(path).json()
            self.assertEqual(state["journal"]["reflection"], journal["reflection"])
            saved_questions = {item["id"]: item for item in returning.get(workshop).json()["recall"]}
            self.assertEqual(len(saved_questions), 2)
            self.assertEqual(saved_questions[gap.json()["id"]]["parent_id"], answer.json()["id"])
            repeat = returning.post(f"{workshop}/practices", json=activity).json()
            self.assertNotEqual(repeat["id"], practice["id"])
            self.assertEqual(repeat["completed_steps"], 0)
            self.assertEqual(repeat["focus"], journal["improvement_focus"])
            self.assertEqual(repeat["prior_journal_id"], saved.json()["id"])
            repeat_path = f"{base}/practices/{repeat['id']}"
            accepted = returning.post(f"{repeat_path}/prepare", json={"version": 0}).json()
            self.assertIn(accepted["coaching_step_id"], {step["id"] for step in repeat["steps"]})
            self.assertEqual(accepted["steps"], repeat["steps"])
            dropped = returning.post(f"{workshop}/practices", json=activity).json()
            cleared = returning.post(f"{base}/practices/{dropped['id']}/prepare", json={"version": 0, "focus": ""}).json()
            self.assertIsNone(cleared["coaching_step_id"])

    def test_repeat_uses_a_saved_difficulty_when_there_is_no_explicit_focus(self):
        self.migrate()
        self.seed()
        base = "/api/v1/learning"
        workshop = f"{base}/workshops/paper-folding"
        activity = {"activity_id": "fold-a-kite-base"}
        with TestClient(create_app(self.settings)) as client:
            client.post(f"{base}/identity")
            initial = client.post(f"{workshop}/practices", json=activity).json()
            path = f"{base}/practices/{initial['id']}"
            client.post(f"{path}/prepare", json={"version": 0})
            client.post(f"{path}/transition", json={"version": 1, "action": "finish-early"})
            difficulty = "The lower edges overlapped."
            draft = {"went_well": "", "difficulty": difficulty, "discovery": "", "improvement_focus": "", "experiment": ""}
            review = client.post(f"{path}/reflection", json={"action": "draft", "version": 0, "draft": draft}).json()
            saved = client.post(f"{path}/reflection", json={"action": "save", "version": review["wrap"]["version"]}).json()
            repeat = client.post(f"{workshop}/practices", json=activity).json()
            self.assertEqual(repeat["prior_journal_id"], saved["journal"]["id"])
            self.assertEqual(repeat["focus"], difficulty)
            self.assertEqual(repeat["coaching_step_id"], "fold-lower-edges")

    def test_preparation_equipment_is_saved_per_attempt_and_reused_for_the_same_activity(self):
        self.migrate()
        self.seed()
        base = "/api/v1/learning"
        workshop = f"{base}/workshops/paper-folding"
        activity_id = "fold-a-kite-base"
        fixture = json.loads((self.seed_dir / "paper-folding.json").read_text())
        activity = next(item for item in fixture["activities"] if item["id"] == activity_id)
        selected = activity["materials"][:1] + activity["equipment"][:1]
        with TestClient(create_app(self.settings)) as client:
            client.post(f"{base}/identity")
            first = client.post(f"{workshop}/practices", json={"activity_id": activity_id}).json()
            path = f"{base}/practices/{first['id']}"
            saved = client.put(f"{path}/equipment", json={"version": first["version"], "selected": selected})
            self.assertEqual(saved.status_code, 200, saved.text)
            self.assertEqual(saved.json()["status"], "preparing")
            self.assertEqual(client.get(path).json()["practice"]["equipment_checked"], selected)
            repeat = client.post(f"{workshop}/practices", json={"activity_id": activity_id}).json()
            self.assertEqual(repeat["equipment_checked"], selected)
            other = client.post(f"{workshop}/practices", json={"activity_id": "fold-a-standing-swan"}).json()
            self.assertEqual(other["equipment_checked"], [])
            cleared = client.put(f"{base}/practices/{repeat['id']}/equipment",
                                 json={"version": repeat["version"], "selected": []})
            self.assertEqual(cleared.status_code, 200, cleared.text)
            self.assertEqual(client.post(f"{workshop}/practices", json={"activity_id": activity_id})
                             .json()["equipment_checked"], [])

    def test_practice_transitions_revisions_and_partial_outcome(self):
        self.migrate()
        self.seed()
        base = "/api/v1/learning"
        workshop = f"{base}/workshops/paper-folding"
        with TestClient(create_app(self.settings)) as client:
            client.post(f"{base}/identity")
            cookie = client.cookies["afterclass_learner"]
            practice = client.post(f"{workshop}/practices", json={"activity_id": "fold-a-kite-base"}).json()
            path = f"{base}/practices/{practice['id']}"
            steps = practice["steps"]

            def post(command, data, expected=200):
                response = client.post(f"{path}/{command}", json=data)
                self.assertEqual(response.status_code, expected, response.text)
                return response.json()

            post("transition", {"version": 0, "action": "resume"}, 409)
            state = post("prepare", {"version": 0})
            state = post("complete-step", {"version": state["version"], "step_id": steps[0]["id"]})
            pause = {"version": state["version"], "action": "pause"}
            state = post("transition", pause)
            post("transition", pause, 409)
            self.assertEqual(state["status"], "paused")
            post("complete-step", {"version": state["version"], "step_id": steps[1]["id"]}, 409)
            pending = [
                {key: item.get(key) for key in ("id", "title", "instruction", "checkpoint")} for item in steps[1:]
            ]
            pending[0]["instruction"] = "Check the alignment against the centre crease before pressing."
            edit = {"version": state["version"], "reason": "I need an alignment check.", "pending_steps": pending}
            post("revise-plan", {**edit, "pending_steps": [{**pending[0], "id": steps[0]["id"]}]}, 409)
            state = post("revise-plan", edit)
            post("revise-plan", edit, 409)
            self.assertEqual(state["plan_revision"], 2)
            self.assertEqual(state["steps"][0], steps[0])
            self.assertEqual(state["steps"][1]["knowledge_ids"], [])
            self.assertTrue(state["steps"][1]["adapted"])
            self.assertEqual(state["steps"][2:], steps[2:])
            self.assertEqual(state["completed_steps"], 1)
            state = post("transition", {"version": state["version"], "action": "resume"})
            finished = post("transition", {"version": state["version"], "action": "finish-early", "note": "Stopping here."})
            self.assertEqual(finished["status"], "partial")
            self.assertEqual(finished["completed_steps"], 1)
            post("transition", {"version": finished["version"], "action": "resume"}, 409)
            self.assertEqual(client.put(f"{path}/journal", json={"reflection": "Finished one step."}).status_code, 200)

            second = client.post(f"{workshop}/practices", json={"activity_id": "fold-a-kite-base"}).json()
            second_path = f"{base}/practices/{second['id']}"
            abandoned = client.post(f"{second_path}/transition", json={"version": 0, "action": "abandon"})
            self.assertEqual(abandoned.json()["status"], "abandoned")
            self.assertEqual(abandoned.json()["completed_steps"], 0)

        with TestClient(create_app(self.settings)) as returning:
            returning.cookies.set("afterclass_learner", cookie)
            reloaded = returning.get(path).json()
            self.assertEqual(reloaded["practice"], finished)
            self.assertEqual(reloaded["plan_history"], [{
                "revision": 1, "steps": steps, "completed_steps": 1,
                "superseded_reason": "I need an alignment check.",
            }])
            self.assertEqual(reloaded["journal"]["reflection"], "Finished one step.")
