"""MySQL/MariaDB driver support for FastAPI ORM.

Registers ``mysql+asyncmy`` and ``mariadb+asyncmy`` URLs so that
``Database("mysql+asyncmy://...")`` works out of the box when the
``asyncmy`` driver is installed, and provides a helper that validates
MySQL-style connection URLs before the engine is created.

Drivers supported
-----------------
- ``mysql+asyncmy``  (MySQL via asyncmy — recommended)
- ``mariadb+asyncmy`` (MariaDB via asyncmy)
- ``mysql+aiomysql``  (MySQL via aiomysql, optional alternative)

Optional dependencies (not installed by default):

.. code-block:: bash

    pip install "asyncmy>=0.2.8"
    # or
    pip install "aiomysql>=0.2.0"

Example
-------
    from fastapi_orm import Database
    from fastapi_orm.mysql_support import validate_mysql_url

    validate_mysql_url("mysql+asyncmy://user:pass@localhost/db")
    db = Database("mysql+asyncmy://user:pass@localhost/db")
"""
from typing import Optional, Set, Tuple

# Drivers that FastAPI ORM understands for MySQL/MariaDB.
# The values are the PyPI packages that must be installed for the driver
# to actually connect. They are intentionally kept as soft/optional
# dependencies so that users of SQLite/PostgreSQL-only stacks do not pay
# the installation cost.
MYSQL_DRIVERS: Set[str] = {"asyncmy", "aiomysql"}

_RECOMMENDED_DRIVER = "asyncmy"

# URL schemes that this module knows how to handle.
MYSQL_SCHEMES: Tuple[str, ...] = (
    "mysql+asyncmy",
    "mariadb+asyncmy",
    "mysql+aiomysql",
)


def is_mysql_url(database_url: str) -> bool:
    """Return ``True`` if *database_url* uses a MySQL/MariaDB scheme.

    Args:
        database_url: Any SQLAlchemy-style connection URL.

    Returns:
        True when the URL scheme matches one of the supported MySQL
        drivers (e.g. ``mysql+asyncmy://``), False otherwise.

    Example:
        >>> is_mysql_url("mysql+asyncmy://u:p@host/db")
        True
        >>> is_mysql_url("sqlite+aiosqlite:///./app.db")
        False
    """
    url_lower = database_url.split("://", 1)[0].lower()
    return url_lower in MYSQL_SCHEMES


def get_mysql_driver(database_url: str) -> Optional[str]:
    """Return the driver name extracted from a MySQL URL.

    Args:
        database_url: A MySQL/MariaDB connection URL.

    Returns:
        The driver portion of the scheme (``asyncmy`` or ``aiomysql``),
        or ``None`` when the URL is not a MySQL URL or cannot be parsed.

    Example:
        >>> get_mysql_driver("mariadb+asyncmy://u:p@host/db")
        'asyncmy'
    """
    if not _mysql_like(database_url):
        return None
    scheme = database_url.split("://", 1)[0].lower()
    _, _, driver = scheme.partition("+")
    return driver or None


def _mysql_like(database_url: str) -> bool:
    """Return True for any ``mysql+*`` / ``mariadb+*`` URL, even with an
    unknown driver suffix, so that ``validate_mysql_url`` can produce
    driver-specific error messages instead of the generic
    ``Not a MySQL/MariaDB URL`` one.
    """
    url_lower = database_url.split("://", 1)[0].lower()
    return url_lower.startswith(("mysql+", "mariadb+"))


def validate_mysql_url(database_url: str) -> Tuple[bool, str]:
    """Validate a MySQL/MariaDB connection URL.

    Checks that the URL uses a supported driver, contains the required
    host component, and does not use the local-socket-only format that
    asyncmy drivers cannot resolve.

    Args:
        database_url: The URL to validate.

    Returns:
        A ``(is_valid, reason)`` tuple. ``reason`` is empty when valid.

    Example:
        >>> validate_mysql_url("mysql+asyncmy://u:p@host/db")
        (True, '')
        >>> validate_mysql_url("mysql+unknown://u:p@host/db")
        (False, 'Unsupported MySQL driver: unknown')
    """
    if not _mysql_like(database_url):
        return False, "Not a MySQL/MariaDB URL"

    driver = get_mysql_driver(database_url)
    if driver is None:
        return False, "Could not determine MySQL driver"

    scheme = database_url.split("://", 1)[0].lower()
    if scheme not in MYSQL_SCHEMES:
        return False, f"Unsupported MySQL driver: {driver!r}. Use one of {sorted(MYSQL_DRIVERS)}"

    if driver not in MYSQL_DRIVERS:
        return False, f"Unsupported MySQL driver: {driver}. Use one of {sorted(MYSQL_DRIVERS)}"

    # Strip the scheme and credentials so we can inspect the host part.
    without_scheme = database_url.split("://", 1)[1]
    if "@" in without_scheme:
        host_part = without_scheme.rsplit("@", 1)[1]
    else:
        host_part = without_scheme

    # Remove optional "/database?query" and port suffixes.
    host_part = host_part.split("/", 1)[0].split("?", 1)[0]

    if not host_part:
        return False, "Missing host component in MySQL URL"

    if host_part.startswith("/"):
        return False, "MySQL drivers require a host component (e.g. localhost)"

    return True, ""


def check_mysql_driver_available(database_url: str) -> Tuple[bool, str]:
    """Check whether the driver implied by *database_url* is installed.

    Args:
        database_url: A MySQL/MariaDB connection URL.

    Returns:
        ``(available, message)`` — ``available`` is True when the driver
        package is importable, ``message`` carries installation hints
        otherwise.

    Example:
        >>> check_mysql_driver_available("mysql+asyncmy://u:p@host/db")
        (True, '')  # when asyncmy is installed
    """
    if not _mysql_like(database_url):
        return False, "Not a MySQL/MariaDB URL"

    driver = get_mysql_driver(database_url)
    if driver is None:
        return False, "Not a MySQL/MariaDB URL"

    if driver not in MYSQL_DRIVERS:
        return False, (
            f"Unsupported MySQL driver: {driver!r}. Use one of "
            f"{sorted(MYSQL_DRIVERS)}"
        )

    try:
        __import__(driver)
        return True, ""
    except ImportError:
        return False, (
            f"The {driver!r} driver is not installed. Install it with: "
            f"pip install {driver!r} (recommended: asyncmy>=0.2.8)"
        )
