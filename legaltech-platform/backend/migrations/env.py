"""Migrations run on the async connection selected by data.migrate."""
from alembic import context
from app.models.document import Base
from app.models import chat_history

connection = context.config.attributes.get('connection')
if connection is None:
    raise RuntimeError('Run migrations with: python -m data.migrate')
context.configure(connection=connection, target_metadata=Base.metadata, compare_type=True)
with context.begin_transaction():
    context.run_migrations()
