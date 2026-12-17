from alembic import context
from sqlalchemy import create_engine

from holychat.config import settings
from holychat.models import Base

engine = create_engine(settings()["DB"], hide_parameters=True)
with engine.connect() as conn:
    context.configure(
        connection=conn,
        target_metadata=Base.metadata,
        render_as_batch=conn.dialect.name == "sqlite",
    )
    with context.begin_transaction():
        context.run_migrations()
engine.dispose()
