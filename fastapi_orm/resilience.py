"""
Database Resilience and Connection Retry Logic

Provides automatic retry mechanisms for database operations:
- Connection retry with multiple configurable strategies (fixed delay, exponential
  backoff, Fibonacci backoff, and decorrelated jitter)
- Transient error handling
- Circuit breaker pattern
- Health check utilities

Example:
    from fastapi_orm import Database, resilient_connect, with_retry

    # Retry with a per-database strategy configuration
    db = Database(
        "postgresql+asyncpg://user:pass@localhost/db",
        retry_config={
            'strategy': 'exponential_backoff',  # or 'fixed_delay', 'fibonacci_backoff',
            #                               'decorrelated_jitter'
            'max_attempts': 5,
            'initial_delay': 1.0,
            'max_delay': 30.0,
            'exponential_base': 2,
            'jitter': True,
            'retry_on': [ConnectionError, TimeoutError],
            'circuit_breaker': {
                'failure_threshold': 5,
                'timeout': 60,
                'half_open_attempts': 2,
            },
        },
    )

    # Automatic retry for database operations
    @with_retry(max_attempts=3)
    async def create_user(session, username, email):
        return await User.create(session, username=username, email=email)
"""

import asyncio
import enum
import logging
import random
from datetime import datetime, timezone
from functools import wraps
from typing import Any, Callable, Dict, Optional, TypeVar

logger = logging.getLogger(__name__)

T = TypeVar('T')


class RetryStrategy(enum.Enum):
    """
    Supported retry delay strategies for production resilience.

    References:
        - AWS Exponential Backoff and Jitter:
          https://aws.amazon.com/blogs/architecture/exponential-backoff-and-jitter/
        - Circuit Breaker pattern (Martin Fowler):
          https://martinfowler.com/bliki/CircuitBreaker.html
    """

    FIXED_DELAY = "fixed_delay"
    EXPONENTIAL_BACKOFF = "exponential_backoff"
    FIBONACCI_BACKOFF = "fibonacci_backoff"
    DECORRELATED_JITTER = "decorrelated_jitter"


def compute_retry_delay(
    strategy: "RetryStrategy",
    attempt: int,
    config: "RetryConfig",
    previous_delay: float = 0.0,
) -> float:
    """
    Compute the delay (in seconds) before the next retry attempt.

    Args:
        strategy: Retry strategy to use
        attempt: Current attempt number (0-based)
        config: Retry configuration
        previous_delay: Delay used by the previous attempt
            (only used by DECORRELATED_JITTER)

    Returns:
        Delay in seconds, capped at config.max_delay
    """
    base = max(config.initial_delay, 0.0)
    cap = max(config.max_delay, base)

    if strategy is RetryStrategy.FIXED_DELAY:
        delay = base
    elif strategy is RetryStrategy.EXPONENTIAL_BACKOFF:
        delay = base * (config.exponential_base ** attempt)
        if config.jitter:
            delay = delay * (0.5 + random.random())
    elif strategy is RetryStrategy.FIBONACCI_BACKOFF:
        # Fibonacci progression: 1, 1, 2, 3, 5, 8, ... scaled by initial_delay
        previous, current = 0, 1
        for _ in range(attempt + 1):
            previous, current = current, previous + current
        delay = base * previous
        if config.jitter:
            delay = delay * (0.5 + random.random())
    elif strategy is RetryStrategy.DECORRELATED_JITTER:
        # AWS decorrelated jitter: sleep = min(cap, random.uniform(base, sleep * 3))
        previous_delay = previous_delay or base
        delay = random.uniform(base, previous_delay * 3)
    else:  # Fallback: exponential backoff without jitter
        delay = base * (config.exponential_base ** attempt)

    return min(delay, cap)


class RetryConfig:
    """Configuration for retry behavior."""

    def __init__(
        self,
        max_attempts: int = 3,
        initial_delay: float = 0.1,
        max_delay: float = 10.0,
        exponential_base: float = 2.0,
        jitter: bool = True,
        retry_on: Optional[tuple] = None,
        strategy: RetryStrategy = RetryStrategy.EXPONENTIAL_BACKOFF,
    ):
        """
        Initialize retry configuration.

        Args:
            max_attempts: Maximum number of retry attempts
            initial_delay: Initial delay in seconds
            max_delay: Maximum delay between retries in seconds
            exponential_base: Base for exponential backoff
            jitter: Whether to add random jitter to delays
            retry_on: Tuple of exception types to retry on
                (if None, uses transient error detection)
            strategy: Retry delay strategy to use (default: EXPONENTIAL_BACKOFF)
        """
        self.max_attempts = max_attempts
        self.initial_delay = initial_delay
        self.max_delay = max_delay
        self.exponential_base = exponential_base
        self.jitter = jitter
        self.retry_on = retry_on
        self.strategy = strategy

    @classmethod
    def from_dict(cls, config: Optional[Dict[str, Any]]) -> Optional["RetryConfig"]:
        """
        Build a RetryConfig from a plain dict, as accepted by Database(retry_config=...).

        Args:
            config: Dict with optional keys: strategy, max_attempts, initial_delay,
                max_delay, exponential_base, jitter, retry_on, circuit_breaker

        Returns:
            RetryConfig instance, or None if config is None or empty
        """
        if not config:
            return None

        data = dict(config)
        strategy = data.pop("strategy", RetryStrategy.EXPONENTIAL_BACKOFF)
        if isinstance(strategy, str):
            strategy = RetryStrategy(strategy.lower())

        retry_on = data.pop("retry_on", None)
        if retry_on is not None:
            retry_on = tuple(retry_on)

        # circuit_breaker dict is consumed by the Database, not RetryConfig
        data.pop("circuit_breaker", None)

        return cls(strategy=strategy, retry_on=retry_on, **data)


class CircuitBreaker:
    """
    Circuit breaker pattern to prevent cascading failures.

    States:
    - closed: Normal operation
    - open: Failing, reject requests immediately
    - half-open: Testing if service recovered
    """

    def __init__(
        self,
        failure_threshold: int = 5,
        recovery_timeout: Optional[float] = None,
        timeout: Optional[float] = None,
        half_open_attempts: int = 1,
    ):
        """
        Initialize circuit breaker.

        Args:
            failure_threshold: Number of failures before opening circuit
            recovery_timeout: Seconds to wait before attempting recovery
                (deprecated, use timeout)
            timeout: Seconds to wait before attempting recovery
            half_open_attempts: Number of successful attempts to close circuit
        """
        self.failure_threshold = failure_threshold
        self.recovery_timeout = timeout or recovery_timeout or 60.0
        self.timeout = self.recovery_timeout  # Alias for compatibility
        self.half_open_attempts = half_open_attempts

        self.failure_count = 0
        self.success_count = 0
        self.last_failure_time: Optional[datetime] = None
        self._state = "closed"

    @property
    def state(self) -> str:
        """Get the current state of the circuit breaker, updating it if necessary."""
        self.can_attempt()
        return self._state

    @state.setter
    def state(self, value: str):
        """Set the circuit breaker state."""
        self._state = value

    def record_success(self) -> None:
        """Record a successful operation."""
        if self._state == "half-open":
            self.success_count += 1
            if self.success_count >= self.half_open_attempts:
                logger.info("Circuit breaker closing after successful recovery")
                self._state = "closed"
                self.failure_count = 0
                self.success_count = 0
        else:
            self.failure_count = 0

    def record_failure(self) -> None:
        """Record a failed operation."""
        self.failure_count += 1
        self.last_failure_time = datetime.now(timezone.utc)

        if self.failure_count >= self.failure_threshold:
            if self._state != "open":
                logger.warning(
                    f"Circuit breaker opening after {self.failure_count} failures"
                )
            self._state = "open"

    def can_attempt(self) -> bool:
        """Check if operation can be attempted."""
        if self._state == "closed":
            return True

        if self._state == "open":
            if self.last_failure_time:
                last_failure = self.last_failure_time
                if last_failure.tzinfo is None:
                    last_failure = last_failure.replace(tzinfo=timezone.utc)
                time_since_failure = (
                    datetime.now(timezone.utc) - last_failure
                ).total_seconds()
                if time_since_failure >= self.recovery_timeout:
                    logger.info("Circuit breaker entering half-open state")
                    self._state = "half-open"
                    self.success_count = 0
                    return True
            return False

        # half-open state
        return True

    def reset(self) -> None:
        """Reset the circuit breaker to closed state."""
        self._state = "closed"
        self.failure_count = 0
        self.success_count = 0
        self.last_failure_time = None

    def get_stats(self) -> dict:
        """
        Get circuit breaker statistics.

        Returns:
            Dictionary containing state, failure_count, and success_count
        """
        # Update state before returning stats
        self.can_attempt()
        return {
            "state": self.state,
            "failure_count": self.failure_count,
            "success_count": self.success_count,
            "last_failure_time": self.last_failure_time,
        }

    async def __aenter__(self):
        """Async context manager entry."""
        # Check if circuit breaker is open and update state
        if not self.can_attempt():
            raise Exception(f"Circuit breaker is OPEN, rejecting request")

        return self

    async def __aexit__(self, exc_type, exc_val, exc_tb):
        """Async context manager exit."""
        if exc_type is None:
            # Operation succeeded
            self.record_success()
        else:
            # Operation failed
            self.record_failure()

        # Don't suppress the exception
        return False


# Default retry configuration
DEFAULT_RETRY_CONFIG = RetryConfig()

# Global circuit breaker for database operations
_circuit_breaker = CircuitBreaker()


def get_circuit_breaker() -> CircuitBreaker:
    """Get the global circuit breaker instance."""
    return _circuit_breaker


async def exponential_backoff(
    attempt: int,
    config: RetryConfig,
    previous_delay: float = 0.0,
) -> float:
    """
    Calculate and wait for a retry delay based on the configured strategy.

    Args:
        attempt: Current attempt number (0-based)
        config: Retry configuration (strategy selects the delay formula)
        previous_delay: Delay used by the previous attempt
            (only used by DECORRELATED_JITTER)

    Returns:
        The actual delay in seconds that was waited
    """
    delay = compute_retry_delay(config.strategy, attempt, config, previous_delay)
    logger.debug(
        f"Waiting {delay:.2f}s before retry attempt {attempt + 1} "
        f"({config.strategy.value})"
    )
    if delay > 0:
        await asyncio.sleep(delay)
    return delay


def is_transient_error(exception: Exception) -> bool:
    """
    Determine if an exception is transient and worth retrying.

    Args:
        exception: The exception to check

    Returns:
        True if the error is transient
    """
    import sqlalchemy.exc as sa_exc

    # Database connection errors
    if isinstance(exception, (
        sa_exc.OperationalError,
        sa_exc.DBAPIError,
        sa_exc.DisconnectionError,
        ConnectionError,
        TimeoutError,
    )):
        return True

    # Check error message for specific patterns
    error_msg = str(exception).lower()
    transient_patterns = [
        'connection',
        'timeout',
        'network',
        'temporary',
        'deadlock',
        'lock wait timeout',
        'server has gone away',
    ]

    return any(pattern in error_msg for pattern in transient_patterns)


def with_retry(
    max_attempts: Optional[int] = None,
    config: Optional[RetryConfig] = None,
    use_circuit_breaker: bool = True,
):
    """
    Decorator to add retry logic to async functions.

    Args:
        max_attempts: Maximum retry attempts (overrides config)
        config: Retry configuration
        use_circuit_breaker: Whether to use circuit breaker

    Returns:
        Decorated function with retry logic

    Example:
        @with_retry(max_attempts=3)
        async def create_user(session, username, email):
            return await User.create(session, username=username, email=email)

        # Usage
        user = await create_user(session, "john", "john@example.com")
    """
    retry_config = config or DEFAULT_RETRY_CONFIG
    max_tries = max_attempts if max_attempts is not None else retry_config.max_attempts
    # Total tries = initial attempt + retries
    total_attempts = max_tries + 1

    def decorator(func: Callable) -> Callable:
        @wraps(func)
        async def wrapper(*args, **kwargs):
            circuit_breaker = _circuit_breaker if use_circuit_breaker else None
            last_exception = None
            previous_delay = 0.0

            for attempt in range(total_attempts):
                # Check circuit breaker
                if circuit_breaker and not circuit_breaker.can_attempt():
                    raise Exception(
                        f"Circuit breaker is OPEN, rejecting request. "
                        f"Last failure: {circuit_breaker.last_failure_time}"
                    )

                try:
                    result = await func(*args, **kwargs)

                    # Record success
                    if circuit_breaker:
                        circuit_breaker.record_success()

                    if attempt > 0:
                        logger.info(
                            f"{func.__name__} succeeded on attempt {attempt + 1}"
                        )

                    return result

                except Exception as e:
                    last_exception = e

                    # Check if error is worth retrying
                    should_retry = False
                    if retry_config.retry_on:
                        # If retry_on is specified, only retry those exception types
                        should_retry = isinstance(e, retry_config.retry_on)
                    else:
                        # Otherwise use transient error detection
                        should_retry = is_transient_error(e)

                    if not should_retry:
                        logger.warning(
                            f"{func.__name__} failed with non-transient error: {e}"
                        )
                        raise

                    # Record failure
                    if circuit_breaker:
                        circuit_breaker.record_failure()

                    # Log retry attempt
                    if attempt < total_attempts - 1:
                        logger.warning(
                            f"{func.__name__} failed on attempt "
                            f"{attempt + 1}/{total_attempts}: {e}"
                        )
                        previous_delay = await exponential_backoff(
                            attempt, retry_config, previous_delay
                        )
                    else:
                        logger.error(
                            f"{func.__name__} failed after {total_attempts} "
                            f"attempts: {e}"
                        )

            # All attempts failed
            raise last_exception

        return wrapper

    return decorator


async def resilient_connect(
    database,
    max_attempts: int = 5,
    config: Optional[RetryConfig] = None,
) -> None:
    """
    Establish database connection with retry logic.

    Args:
        database: Database instance
        max_attempts: Maximum connection attempts
        config: Retry configuration
            (defaults to the database retry config if available)

    Example:
        from fastapi_orm import Database, resilient_connect

        db = Database("postgresql+asyncpg://...")
        await resilient_connect(db)
    """
    retry_config = (
        config
        or getattr(database, "retry_config", None)
        or DEFAULT_RETRY_CONFIG
    )

    @with_retry(max_attempts=max_attempts, config=retry_config)
    async def connect():
        # Test connection
        async with database.session() as session:
            from sqlalchemy import text
            await session.execute(text("SELECT 1"))

    await connect()


async def wait_for_database(
    database,
    timeout: float = 30.0,
    check_interval: float = 1.0,
) -> bool:
    """
    Wait for database to become available.

    Args:
        database: Database instance
        timeout: Maximum time to wait in seconds
        check_interval: Seconds between connection attempts

    Returns:
        True if database is available, False if timeout

    Example:
        from fastapi_orm import Database, wait_for_database

        db = Database("postgresql+asyncpg://...")
        if await wait_for_database(db, timeout=30):
            print("Database is ready!")
        else:
            print("Database connection timeout")
    """
    start_time = datetime.now(timezone.utc)

    while True:
        try:
            async with database.session() as session:
                from sqlalchemy import text
                await session.execute(text("SELECT 1"))
            logger.info("Database connection established")
            return True

        except Exception as e:
            elapsed = (datetime.now(timezone.utc) - start_time).total_seconds()

            if elapsed >= timeout:
                logger.error(f"Database connection timeout after {elapsed:.1f}s")
                return False

            logger.debug(f"Database not ready, retrying in {check_interval}s...")
            await asyncio.sleep(check_interval)
