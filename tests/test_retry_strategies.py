"""
Tests for configurable retry strategies and circuit breaker configuration
implemented for Issue #7.

Covers:
- RetryStrategy enum and compute_retry_delay() for all four strategies
- RetryConfig.from_dict() parsing
- Database(retry_config=...) integration (retry config + circuit breaker)
- resilient_connect() honoring the database retry config
- Backward compatibility: defaults unchanged, old RetryConfig behavior preserved
"""
from unittest.mock import AsyncMock, patch

import pytest

from fastapi_orm import (
    CircuitBreaker,
    Database,
    RetryConfig,
    RetryStrategy,
    compute_retry_delay,
)
from fastapi_orm.resilience import (
    DEFAULT_RETRY_CONFIG,
    _circuit_breaker as _global_cb,
    exponential_backoff,
    is_transient_error,
    resilient_connect,
    with_retry,
)


@pytest.fixture(autouse=True)
def reset_global_circuit_breaker():
    """Isolate tests from the shared global circuit breaker state."""
    _global_cb.reset()
    yield
    _global_cb.reset()


# ---------------------------------------------------------------------------
# Strategy delay computation (Issue #7 requirement: four strategies)
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_retry_strategy_enum_members():
    """All four strategies required by Issue #7 must be available."""
    assert len(RetryStrategy) == 4
    assert RetryStrategy.FIXED_DELAY.value == "fixed_delay"
    assert RetryStrategy.EXPONENTIAL_BACKOFF.value == "exponential_backoff"
    assert RetryStrategy.FIBONACCI_BACKOFF.value == "fibonacci_backoff"
    assert RetryStrategy.DECORRELATED_JITTER.value == "decorrelated_jitter"


def test_retry_config_default_strategy_is_exponential():
    """Backward compatibility: default strategy stays exponential backoff."""
    config = RetryConfig()
    assert config.strategy is RetryStrategy.EXPONENTIAL_BACKOFF


def test_compute_retry_delay_fixed_delay():
    config = RetryConfig(initial_delay=2.0, max_delay=10.0)
    delays = [
        compute_retry_delay(RetryStrategy.FIXED_DELAY, attempt, config)
        for attempt in range(5)
    ]
    assert delays == [2.0, 2.0, 2.0, 2.0, 2.0]


def test_compute_retry_delay_exponential_backoff_deterministic():
    """With jitter disabled, exponential backoff = base * base^n, capped."""
    config = RetryConfig(
        initial_delay=1.0, max_delay=10.0, exponential_base=2.0, jitter=False
    )
    delays = [
        compute_retry_delay(RetryStrategy.EXPONENTIAL_BACKOFF, attempt, config)
        for attempt in range(6)
    ]
    assert delays == [1.0, 2.0, 4.0, 8.0, 10.0, 10.0]


def test_compute_retry_delay_fibonacci_backoff():
    """Fibonacci progression: 1, 1, 2, 3, 5, 8, ... scaled by initial_delay."""
    config = RetryConfig(initial_delay=1.0, max_delay=100.0, jitter=False)
    delays = [
        compute_retry_delay(RetryStrategy.FIBONACCI_BACKOFF, attempt, config)
        for attempt in range(7)
    ]
    assert delays == [1.0, 1.0, 2.0, 3.0, 5.0, 8.0, 13.0]


def test_compute_retry_delay_fibonacci_capped_at_max_delay():
    config = RetryConfig(initial_delay=2.0, max_delay=5.0, jitter=False)
    delays = [
        compute_retry_delay(RetryStrategy.FIBONACCI_BACKOFF, attempt, config)
        for attempt in range(6)
    ]
    assert all(d <= 5.0 for d in delays)
    # 5th attempt would be 2 * 5 = 10 -> capped
    assert delays[4] == 5.0


def test_compute_retry_delay_decorrelated_jitter_within_bounds():
    config = RetryConfig(initial_delay=1.0, max_delay=20.0, exponential_base=2.0)
    with patch("fastapi_orm.resilience.random") as rng:
        rng.uniform.return_value = 3.0
        for attempt in range(5):
            delay = compute_retry_delay(
                RetryStrategy.DECORRELATED_JITTER,
                attempt,
                config,
                previous_delay=2.0 if attempt else 1.0,
            )
            # AWS formula: min(cap, uniform(base, previous * 3))
            assert 1.0 <= delay <= 20.0

    # Without mocking: delays must stay within [base, cap] for any attempt
    for attempt in range(20):
        delay = compute_retry_delay(
            RetryStrategy.DECORRELATED_JITTER,
            attempt,
            config,
            previous_delay=attempt * 2.0,
        )
        assert 1.0 <= delay <= 20.0


def test_compute_retry_delay_randomness_with_jitter():
    config = RetryConfig(initial_delay=1.0, max_delay=30.0, jitter=True)
    delays = [
        compute_retry_delay(RetryStrategy.EXPONENTIAL_BACKOFF, 2, config)
        for _ in range(20)
    ]
    # With jitter, delays for the same attempt must vary
    assert len(set(delays)) > 1


def test_compute_retry_delay_negative_initial_delay_clamped():
    config = RetryConfig(initial_delay=-1.0, max_delay=10.0)
    assert compute_retry_delay(RetryStrategy.FIXED_DELAY, 0, config) == 0.0


# ---------------------------------------------------------------------------
# RetryConfig.from_dict() (Issue #7 requirement: dict config on Database)
# ---------------------------------------------------------------------------

def test_retry_config_from_dict_full():
    config = RetryConfig.from_dict({
        "strategy": "fibonacci_backoff",
        "max_attempts": 5,
        "initial_delay": 1.0,
        "max_delay": 30.0,
        "exponential_base": 2,
        "jitter": True,
        "retry_on": [ConnectionError, TimeoutError],
        "circuit_breaker": {"failure_threshold": 5, "timeout": 60},
    })
    assert config.strategy is RetryStrategy.FIBONACCI_BACKOFF
    assert config.max_attempts == 5
    assert config.initial_delay == 1.0
    assert config.max_delay == 30.0
    assert config.exponential_base == 2
    assert config.jitter is True
    assert config.retry_on == (ConnectionError, TimeoutError)


def test_retry_config_from_dict_string_strategy_case_insensitive():
    config = RetryConfig.from_dict({"strategy": "Fixed_Delay"})
    assert config.strategy is RetryStrategy.FIXED_DELAY


def test_retry_config_from_dict_defaults_and_none():
    assert RetryConfig.from_dict(None) is None
    assert RetryConfig.from_dict({}) is None
    config = RetryConfig.from_dict({"max_attempts": 4})
    assert config.strategy is RetryStrategy.EXPONENTIAL_BACKOFF
    assert config.max_attempts == 4


def test_retry_config_from_dict_circuit_breaker_not_passed_to_config():
    """The circuit_breaker key is consumed by Database, not RetryConfig."""
    config = RetryConfig.from_dict({
        "circuit_breaker": {"failure_threshold": 99},
        "max_attempts": 2,
    })
    assert not hasattr(config, "circuit_breaker") or "circuit_breaker" not in vars(config)


# ---------------------------------------------------------------------------
# Database(retry_config=...) integration (Issue #7 core requirement)
# ---------------------------------------------------------------------------

def test_database_default_retry_config():
    db = Database("sqlite+aiosqlite:///:memory:")
    assert isinstance(db.retry_config, RetryConfig)
    assert db.retry_config is DEFAULT_RETRY_CONFIG
    assert isinstance(db.circuit_breaker, CircuitBreaker)


def test_database_retry_config_dict_applied():
    db = Database(
        "sqlite+aiosqlite:///:memory:",
        retry_config={
            "strategy": "exponential_backoff",
            "max_attempts": 5,
            "initial_delay": 1.0,
            "max_delay": 30.0,
            "exponential_base": 2,
            "jitter": True,
            "retry_on": [ConnectionError],
        },
    )
    assert db.retry_config.strategy is RetryStrategy.EXPONENTIAL_BACKOFF
    assert db.retry_config.max_attempts == 5
    assert db.retry_config.initial_delay == 1.0
    assert db.retry_config.retry_on == (ConnectionError,)


def test_database_circuit_breaker_config_applied():
    db = Database(
        "sqlite+aiosqlite:///:memory:",
        retry_config={
            "circuit_breaker": {
                "failure_threshold": 5,
                "timeout": 60,
                "half_open_attempts": 2,
            },
        },
    )
    assert db.circuit_breaker.failure_threshold == 5
    assert db.circuit_breaker.timeout == 60.0
    assert db.circuit_breaker.half_open_attempts == 2


def test_database_circuit_breaker_defaults_without_config():
    db = Database("sqlite+aiosqlite:///:memory:")
    assert db.circuit_breaker.failure_threshold == 5
    assert db.circuit_breaker.timeout == 60.0
    assert db.circuit_breaker.half_open_attempts == 1


def test_database_existing_options_unchanged():
    """Ensure pool/query options still work alongside retry_config."""
    db = Database(
        "sqlite+aiosqlite:///:memory:",
        pool_size=10,
        log_slow_queries=True,
        slow_query_threshold=0.5,
        retry_config={"strategy": "fixed_delay"},
    )
    assert db.pool_size == 10
    assert db.log_slow_queries is True
    assert db.slow_query_threshold == 0.5
    assert db.retry_config.strategy is RetryStrategy.FIXED_DELAY


# ---------------------------------------------------------------------------
# resilient_connect honors database retry_config (Issue #7)
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_resilient_connect_uses_database_retry_config():
    db = Database(
        "sqlite+aiosqlite:///:memory:",
        retry_config={"strategy": "fixed_delay", "max_attempts": 3},
    )
    # Should succeed against a healthy sqlite database
    await resilient_connect(db)
    async with db.session() as session:
        from sqlalchemy import text
        await session.execute(text("SELECT 1"))


@pytest.mark.asyncio
async def test_resilient_connect_custom_config_overrides():
    db = Database("sqlite+aiosqlite:///:memory:")
    custom = RetryConfig(strategy=RetryStrategy.FIBONACCI_BACKOFF, max_attempts=2)
    await resilient_connect(db, config=custom)


@pytest.mark.asyncio
async def test_resilient_connect_exhausts_attempts_with_transient_error():
    db = Database(
        "sqlite+aiosqlite:///nonexistent.db",
        retry_config={
            "strategy": "fixed_delay",
            "max_attempts": 2,
            "initial_delay": 0.01,
            "max_delay": 0.01,
        },
    )
    # Corrupt path: sqlite file path doesn't fail at connect for aiosqlite,
    # so simulate failure by patching session()
    failing_session = AsyncMock()
    failing_session.__aenter__ = AsyncMock(
        side_effect=ConnectionError("connection refused")
    )
    with (
        patch.object(db, "session", return_value=failing_session),
        pytest.raises(ConnectionError),
    ):
        await resilient_connect(db, max_attempts=2)
    # Restore global circuit breaker regardless of outcome
    _global_cb.reset()


# ---------------------------------------------------------------------------
# with_retry uses new strategy configuration (backward compatibility)
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_with_retry_fibonacci_strategy_delays():
    config = RetryConfig(
        strategy=RetryStrategy.FIBONACCI_BACKOFF,
        max_attempts=3,
        initial_delay=0.01,
        max_delay=10.0,
        jitter=False,
    )
    call_count = 0

    @with_retry(max_attempts=3, config=config)
    async def flaky():
        nonlocal call_count
        call_count += 1
        if call_count < 3:
            raise ConnectionError("transient")
        return "ok"

    assert await flaky() == "ok"
    assert call_count == 3


@pytest.mark.asyncio
async def test_with_retry_exponential_backoff_returns_actual_delay():
    config = RetryConfig(
        strategy=RetryStrategy.EXPONENTIAL_BACKOFF,
        initial_delay=0.1,
        max_delay=5.0,
        exponential_base=2.0,
        jitter=False,
    )
    with patch("fastapi_orm.resilience.asyncio.sleep") as sleep:
        delays = []
        sleep.side_effect = lambda d: delays.append(d)
        await exponential_backoff(0, config)
        await exponential_backoff(2, config)
        await exponential_backoff(10, config)  # beyond cap
    assert delays[0] == pytest.approx(0.1)
    assert delays[1] == pytest.approx(0.4)
    assert delays[2] == 5.0  # capped at max_delay


# ---------------------------------------------------------------------------
# datetime.timezone.utc fix (deprecation warning removed)
# ---------------------------------------------------------------------------

def test_circuit_breaker_uses_timezone_aware_timestamps():
    cb = CircuitBreaker(failure_threshold=1, timeout=60.0)
    cb.record_failure()
    assert cb.last_failure_time.tzinfo is not None
    assert cb.state == "open"


def test_is_transient_error_unchanged():
    assert is_transient_error(ConnectionError("lost connection"))
    assert is_transient_error(TimeoutError("timeout"))
    assert not is_transient_error(ValueError("invalid value"))
