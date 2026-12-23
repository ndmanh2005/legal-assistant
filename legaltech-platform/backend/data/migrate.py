import asyncio
from app.core import database as db

async def main():
    await db.connect()
    try:
        await db.migrate()
        print(f'Schema ready: {db.mode}')
    finally:
        await db.engine.dispose()

if __name__ == '__main__':
    asyncio.run(main())
