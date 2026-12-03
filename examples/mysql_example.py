"""Example: Using FastAPI ORM with MySQL/MariaDB (Issue #1).

Prerequisites (install ONE of them):

.. code-block:: bash

    pip install "asyncmy>=0.2.8"   # recommended (fastest async MySQL driver)
    # or
    pip install "aiomysql>=0.2.0"

Usage:

.. code-block:: bash

    # MySQL
    python mysql_example.py mysql+asyncmy://root:secret@localhost:3306/app_db
    # MariaDB
    python mysql_example.py mariadb+asyncmy://root:secret@localhost:3306/app_db
"""
import asyncio
import sys

from fastapi_orm import Database, IntegerField, StringField, Model
from fastapi_orm.mysql_support import (
    check_mysql_driver_available,
    validate_mysql_url,
)


class User(Model):
    __tablename__ = "mysql_example_users"
    id: int = IntegerField(primary_key=True)
    username: str = StringField(max_length=100, nullable=False)
    email: str = StringField(max_length=255, nullable=False)


async def main() -> None:
    if len(sys.argv) < 2:
        print(__doc__)
        sys.exit(1)

    database_url = sys.argv[1]

    # 1. Validate the URL before spending resources on the engine.
    is_valid, reason = validate_mysql_url(database_url)
    if not is_valid:
        print(f"Invalid URL: {reason}")
        sys.exit(1)

    # 2. Make sure the driver package is importable.
    available, message = check_mysql_driver_available(database_url)
    if not available:
        print(f"Driver unavailable: {message}")
        sys.exit(1)

    db = Database(
        database_url,
        pool_size=10,
        pool_recycle=3600,
        pool_pre_ping=True,
    )

    try:
        await db.create_tables()

        async with db.session() as session:
            user = await User.create(session, username="alice", email="alice@example.com")
            print(f"Created user: {user.username} (id={user.id})")

        print(f"Health check: {await db.health_check()}")
    finally:
        await db.close()


if __name__ == "__main__":
    asyncio.run(main())
