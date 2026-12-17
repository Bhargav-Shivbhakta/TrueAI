"""Alembic environment. Run from the repo root:  alembic -c backend/alembic.ini upgrade head"""

import os

from alembic import context
from sqlalchemy import create_engine

from backend import models  # noqa: F401  (registers the tables)
from backend.db import Base

url = os.environ.get("TRUEAI_DATABASE_URL") or context.config.get_main_option("sqlalchemy.url")
if not url:
    raise SystemExit("Set TRUEAI_DATABASE_URL to the database to migrate.")

if context.is_offline_mode():
    context.configure(url=url, target_metadata=Base.metadata, literal_binds=True)
    with context.begin_transaction():
        context.run_migrations()
else:
    engine = create_engine(url)
    with engine.connect() as conn:
        context.configure(connection=conn, target_metadata=Base.metadata)
        with context.begin_transaction():
            context.run_migrations()
