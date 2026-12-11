from alembic import context

from app.config import Settings
from app.db import Base, create_database
from app.modules.identity import persistence as _identity
from app.modules.instruction import persistence as _instruction

from app.modules.learning import persistence as _learning
from app.modules.voice import persistence as _voice

settings = Settings.from_env()
if context.is_offline_mode():
    context.configure(url=settings.database_url, target_metadata=Base.metadata, literal_binds=True)
    with context.begin_transaction():
        context.run_migrations()
else:
    engine = create_database(settings.database_url)
    try:
        with engine.connect() as connection:
            context.configure(connection=connection, target_metadata=Base.metadata)
            with context.begin_transaction():
                context.run_migrations()
    finally:
        engine.dispose()
