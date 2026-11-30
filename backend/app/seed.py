import argparse

from sqlalchemy.orm import Session

from app.config import Settings
from app.db import create_database
from app.modules.instruction.seed import import_workshop, read_workshops


def main() -> None:
    parser = argparse.ArgumentParser(description="Validate and import AfterClass workshop fixtures")
    parser.add_argument("--check", action="store_true", help="validate fixtures without opening a database")
    args = parser.parse_args()
    settings = Settings.from_env()
    workshops = read_workshops(settings.seed_dir)
    if not args.check:
        engine = create_database(settings.database_url)
        try:
            with Session(engine) as db, db.begin():
                for workshop in workshops:
                    import_workshop(db, workshop)
        finally:
            engine.dispose()
    action = "Validated" if args.check else "Imported"
    print(f"{action} {len(workshops)} workshop fixtures")


if __name__ == "__main__":
    main()
