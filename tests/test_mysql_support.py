"""Tests for fastapi_orm.mysql_support (Issue #1: MySQL/MariaDB Support).

Covers URL detection, driver extraction, URL validation (positive and
negative cases) and driver-availability checks. Connectivity tests
against a real MySQL server are intentionally not included because CI
has no MySQL service available; driver discovery is verified via
importlib mocking instead.
"""
import pytest
from unittest.mock import patch

from fastapi_orm.mysql_support import (
    MYSQL_DRIVERS,
    MYSQL_SCHEMES,
    check_mysql_driver_available,
    get_mysql_driver,
    is_mysql_url,
    validate_mysql_url,
)


@pytest.mark.parametrize(
    "url",
    [
        "mysql+asyncmy://user:pass@localhost/db",
        "mysql+asyncmy://root@127.0.0.1:3306/app?charset=utf8mb4",
        "mariadb+asyncmy://u:p@replica.example.com:3307/data",
        "mysql+aiomysql://u:p@host/db",
        "MYSQL+ASYNCMY://u:p@host/db",  # case-insensitive scheme
    ],
)
def test_is_mysql_url_true(url: str):
    assert is_mysql_url(url) is True


@pytest.mark.parametrize(
    "url",
    [
        "sqlite+aiosqlite:///./app.db",
        "sqlite+aiosqlite:///:memory:",
        "postgresql+asyncpg://u:p@host/db",
        "postgresql+psycopg://u:p@host/db",
        "mssql+pyodbc://u:p@host/db",
        "redis://localhost",
        "ftp://files.example.com",
        "mysql://u:p@host/db",  # bare mysql:// is NOT one of the registered schemes
    ],
)
def test_is_mysql_url_false(url: str):
    assert is_mysql_url(url) is False


@pytest.mark.parametrize(
    "url, expected",
    [
        ("mysql+asyncmy://u:p@host/db", "asyncmy"),
        ("mariadb+asyncmy://u:p@host/db", "asyncmy"),
        ("mysql+aiomysql://u:p@host/db", "aiomysql"),
        ("sqlite+aiosqlite:///:memory:", None),
        ("postgresql+asyncpg://u:p@host/db", None),
    ],
)
def test_get_mysql_driver(url: str, expected):
    assert get_mysql_driver(url) == expected


def test_is_mysql_url_all_registered_schemes():
    """Every registered scheme must be recognised."""
    for scheme in MYSQL_SCHEMES:
        assert is_mysql_url(f"{scheme}://u:p@host/db")


def test_validate_mysql_url_valid_full_url():
    is_valid, reason = validate_mysql_url("mysql+asyncmy://user:pass@localhost:3306/app?charset=utf8mb4")
    assert is_valid is True
    assert reason == ""


def test_validate_mysql_url_mariadb():
    is_valid, reason = validate_mysql_url("mariadb+asyncmy://root@db.example.com/data")
    assert is_valid is True
    assert reason == ""


def test_validate_mysql_url_minimal():
    """host-only URL (no credentials/database) is still valid."""
    is_valid, reason = validate_mysql_url("mysql+asyncmy://localhost")
    assert is_valid is True
    assert reason == ""


def test_validate_mysql_url_not_mysql():
    is_valid, reason = validate_mysql_url("sqlite+aiosqlite:///:memory:")
    assert is_valid is False
    assert "Not a MySQL" in reason


def test_validate_mysql_url_bare_scheme():
    """The bare mysql:// scheme is intentionally unsupported."""
    is_valid, reason = validate_mysql_url("mysql://u:p@host/db")
    assert is_valid is False
    assert "Not a MySQL" in reason


def test_validate_mysql_url_unknown_driver():
    is_valid, reason = validate_mysql_url("mysql+unknown://u:p@host/db")
    assert is_valid is False
    assert "Unsupported MySQL driver" in reason
    assert "unknown" in reason


def test_validate_mysql_url_missing_host():
    is_valid, reason = validate_mysql_url("mysql+asyncmy://")
    assert is_valid is False
    assert "Missing host" in reason


def test_validate_mysql_url_socket_like_no_host():
    is_valid, reason = validate_mysql_url("mysql+asyncmy:///only-db")
    assert is_valid is False
    assert "host" in reason.lower()


def test_mysql_drivers_registration():
    """Both documented drivers must be in the registry."""
    assert "asyncmy" in MYSQL_DRIVERS
    assert "aiomysql" in MYSQL_DRIVERS


def test_check_mysql_driver_available_with_asyncmy_installed():
    """asyncmy is installed in the test environment, so it must resolve."""
    available, message = check_mysql_driver_available("mysql+asyncmy://u:p@host/db")
    assert available is True
    assert message == ""


def test_check_mysql_driver_available_not_mysql_url():
    available, message = check_mysql_driver_available("sqlite+aiosqlite:///:memory:")
    assert available is False
    assert "Not a MySQL" in message


def test_check_mysql_driver_available_unsupported_driver():
    """A MySQL URL with an unsupported driver must report the driver name."""
    available, message = check_mysql_driver_available("mysql+definitely_not_installed_xyz://u:p@host/db")
    assert available is False
    assert "definitely_not_installed_xyz" in message


def test_check_mysql_driver_available_unsupported_driver_install_hint():
    """An unsupported driver that happens to be importable (edge case)
    is still reported as unsupported rather than silently accepted."""
    available, message = check_mysql_driver_available("mysql+unknown://u:p@host/db")
    assert available is False
    assert "Unsupported MySQL driver" in message


def test_check_mysql_driver_available_missing_driver_via_import_error():
    """Force ImportError by patching __import__ for asyncmy."""
    def raising_import(name, globals=None, locals=None, fromlist=(), level=0):
        if name == "asyncmy":
            raise ImportError("no asyncmy")
        return __builtins__.__import__(name, globals, locals, fromlist, level)

    with patch("builtins.__import__", side_effect=raising_import):
        available, message = check_mysql_driver_available("mysql+asyncmy://u:p@host/db")
    assert available is False
    assert "asyncmy" in message
