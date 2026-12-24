from alembic import context
from app.core.config import Settings
from app.core.database import Base
from app.models import (  # noqa: F401
    agent,
    discovery,
    food,
    identity,
    nutrition,
    plans,
    proactivity,
    receipts,
    schedule,
    shopping,
)
from sqlalchemy import create_engine, pool

url = Settings().database_url
if context.is_offline_mode():
    context.configure(url=url, target_metadata=Base.metadata, literal_binds=True)
    with context.begin_transaction():
        context.run_migrations()
else:
    engine = create_engine(url, poolclass=pool.NullPool)
    with engine.connect() as connection:
        context.configure(connection=connection, target_metadata=Base.metadata)
        with context.begin_transaction():
            context.run_migrations()
    engine.dispose()
