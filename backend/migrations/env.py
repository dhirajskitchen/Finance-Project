from alembic import context

import app.models  # noqa: F401
from app.core.db import Base, engine

target_metadata = Base.metadata

with engine.connect() as conn:
    if conn.dialect.name == "sqlite":
        # Batch migrations rebuild tables (create, copy, drop). With foreign keys on, dropping the old parent
        # table would cascade and delete its children's rows.
        conn.exec_driver_sql("PRAGMA foreign_keys=OFF")
        conn.commit()
    context.configure(connection=conn, target_metadata=target_metadata, render_as_batch=True)
    with context.begin_transaction():
        context.run_migrations()
