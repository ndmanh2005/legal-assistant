import logging
import shutil
import asyncio
from sqlalchemy import event, text
from sqlalchemy.ext.asyncio import create_async_engine, async_sessionmaker
from app.core.config import settings, ROOT

logger = logging.getLogger(__name__)
engine = None
session_factory = None
mode = 'uninitialized'


def make_engine(url):
    created = create_async_engine(url, pool_pre_ping=True)
    if created.dialect.name == 'sqlite':
        # Register BEFORE the first connection enters the pool.
        @event.listens_for(created.sync_engine, 'connect')
        def configure_sqlite(connection, _):
            connection.execute('PRAGMA foreign_keys=ON')
            connection.execute('PRAGMA busy_timeout=5000')
    return created

async def connect():
    global engine, session_factory, mode
    engine = make_engine(settings.database_url)
    try:
        async with asyncio.timeout(settings.database_connect_timeout_seconds):
            async with engine.connect() as conn:
                await conn.execute(text('SELECT 1'))
    except Exception as exc:
        await engine.dispose()
        if not settings.allow_sqlite_fallback or settings.database_url.startswith('sqlite'):
            raise
        logger.warning('PostgreSQL unavailable (%s). SQLite DEMO. Fix: docker compose up -d db', type(exc).__name__)
        demo_path = ROOT / 'demo.db'
        seed_path = ROOT / 'data' / 'legal_seed.sqlite3'
        if not demo_path.exists() and seed_path.is_file():
            shutil.copy2(seed_path, demo_path)
            logger.info('Initialized writable SQLite demo database from bundled legal seed.')
        engine = make_engine(f'sqlite+aiosqlite:///{demo_path.as_posix()}')
    mode = engine.dialect.name
    session_factory = async_sessionmaker(engine, expire_on_commit=False)

async def migrate():
    from alembic.config import Config
    from alembic import command
    def upgrade(connection):
        config = Config(str(ROOT / 'alembic.ini'))
        config.attributes['connection'] = connection
        command.upgrade(config, 'head')
    async with engine.begin() as conn:
        await conn.run_sync(upgrade)

async def get_session():
    async with session_factory() as session:
        yield session
