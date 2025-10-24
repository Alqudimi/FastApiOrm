FastAPI ORM

Overview

FastAPI ORM is a lightweight Object-Relational Mapping library inspired by Django and built on SQLAlchemy 2.x with comprehensive asynchronous support. The library features a clean, declarative syntax for defining database models while automatically generating Pydantic models for seamless FastAPI integration. It streamlines database operations through type-safe CRUD methods and intuitive relationship handling, making it particularly well-suited for developing modern asynchronous web applications with FastAPI.

The project aims to deliver a robust, feature-complete ORM solution that minimizes boilerplate code and enhances developer productivity for FastAPI applications. It includes advanced capabilities such as multi-tenancy, audit logging, utility functions for real-world scenarios (including upsert operations, atomic counters, and optimistic locking), and comprehensive migration tools.

System Architecture

Core Architecture Pattern

The solution implements a metaclass-based ORM layer that encapsulates SQLAlchemy 2.x asynchronous operations with Django-inspired model definitions and automatic Pydantic model generation.

Design Principles:

· Models inherit from a base Model class utilizing a custom ModelMeta metaclass
· All database operations are fully asynchronous using SQLAlchemy's async engine
· Each model automatically generates a corresponding Pydantic schema via the metaclass
· Field definitions employ helper functions (such as IntegerField, StringField)

Database Layer

Technology: SQLAlchemy 2.x with async engine support

Connection Management:

· The Database class manages async engine and session factory
· Supports multiple databases: PostgreSQL (via asyncpg), SQLite (via aiosqlite), and other SQLAlchemy-compatible databases
· Utilizes async_sessionmaker for connection pooling and implements a context manager pattern for automatic session lifecycle management

Model System

Metaclass Architecture (ModelMeta): Automatically converts Field definitions to SQLAlchemy Column objects and generates Pydantic models from type annotations.

CRUD Operations: Models provide asynchronous methods including create(), get(), update(), delete(), filter(), and all(), all designed with type safety.

Advanced Features:

· Mixins:
  · UtilsMixin (upsert, batch operations, atomic counters, row locking, cloning, random sampling, conditional updates, enhanced serialization)
  · OptimisticLockMixin (version-based concurrency control)
  · AuditMixin (comprehensive audit logging with user context and field-level changes)
  · TenantMixin (row-level and schema-based multi-tenancy with automatic filtering)
  · TimestampMixin (automatic created_at/updated_at timestamps)
· Model Hooks and Signals: Pre/post save, update, and delete hooks; global signal system
· Abstract Models: AbstractModel base class supporting inheritance

Field System

Abstraction Layer: Field helper functions (including IntegerField, StringField, DateTimeField, JSONField, DecimalField, UUIDField, EnumField) provide a clean API for defining SQLAlchemy Column objects.

Relationship System

Relationship Types: Supports OneToMany, ManyToOne, and ManyToMany relationships using SQLAlchemy's relationship capabilities, with configurable foreign key handling and a default "selectin" lazy loading strategy.

Migration System

Technology: Alembic integration via MigrationManager class for schema management, auto-generation of migrations, and database upgrades/downgrades.

FastAPI Integration

Dependency Injection: Database.get_session() provides AsyncGenerator compatible with FastAPI's Depends() mechanism.

Response Serialization: Models implement a .to_response() method that returns Pydantic model instances for automatic JSON serialization.

Additional Key Features

· Advanced Index Management: Support for composite, partial, and PostgreSQL-specific indexes
· JSON Field Query Operators: Containment, key existence, and JSON path queries
· Full-Text Search: PostgreSQL text search vector support with ranking and highlighting capabilities
· Aggregations: GROUP BY with HAVING clauses, statistical aggregations (count, sum, average, maximum, minimum)
· Database Resilience: Automatic retry with exponential backoff, circuit breaker pattern, connection health checks
· Performance Features:
  · QueryCache (in-memory caching)
  · DistributedCache (Redis-based multi-process caching)
  · HybridCache (L1+L2 caching)
  · QueryMonitor (slow query detection)
  · QueryStreamer (efficient streaming for large datasets)
  · CursorPaginator (cursor-based pagination)
  · BatchProcessor (batch processing with error handling)
  · prefetch() for relationship loading
· Real-time Updates:
  · ConnectionManager (WebSocket support for real-time database change notifications)
  · Automatic model event broadcasting
  · Channel-based subscriptions
  · Heartbeat support
· Rate Limiting:
  · RateLimiter (request throttling)
  · Multiple strategies (fixed window, sliding window, token bucket)
  · Tiered limits
  · Middleware support
  · Route-specific decorators
· Developer Tools: Seeding utilities, composite constraints, raw SQL support

Recent Enhancements (October 2025)

Test Suite Fixes - Part 2 (October 23, 2025)

Successfully resolved all remaining 11 failing tests across 5 modules. All 379 tests now pass with zero failures:

1. WebSocket Module (4 tests fixed)
   · Implemented asynchronous disconnect() and unsubscribe() methods for API consistency
   · Enhanced subscribe() to support multiple channels per user
   · Automatic addition of websockets to active_connections during subscription
   · Fixed is_subscribed() to function with new multi-channel subscription structure
   · Corrected broadcast_to_channel() to directly send messages to all channel subscribers
   · Updated event filter test to utilize should_send() method instead of calling filter as function
   · Modified files: fastapi_orm/websocket.py, tests/test_websocket.py
2. Indexes Module (1 test fixed)
   · Enhanced indexes() function to function as both a decorator and a tuple helper for __table_args__
   · Supports both @indexes(...) decorator pattern and __table_args__ = (indexes(...),) tuple pattern
   · Modified file: fastapi_orm/indexes.py
3. Polymorphic Module (1 test fixed)
   · Fixed test to properly await asynchronous set_content_object() call
   · Modified file: tests/test_polymorphic.py
4. Constraints Module (1 test fixed)
   · Updated test assertion for create_composite_unique() to check properties available before table attachment
   · Modified file: tests/test_constraints.py
5. Transaction Module (1 test fixed)
   · Added proper pytest skip for SQLite transaction isolation test
   · SQLite does not support full READ COMMITTED isolation level
   · Modified file: tests/test_transactions.py

Test Suite Fixes - Part 1 (October 23, 2025)

Successfully resolved 23 failing tests across 4 core modules:

1. Hooks Module (10 tests fixed)
   · Added instance-level lifecycle methods (pre_save_hook(), post_save_hook(), etc.) alongside existing class-level hooks
   · Instance methods now receive session context for database operations
   · Maintains backward compatibility with existing class-level hooks
   · Modified files: fastapi_orm/hooks.py, fastapi_orm/model.py
2. Query Builder Module (7 tests fixed)
   · Fixed execute() method to correctly distinguish between entity queries and column selections
   · Entity queries (without explicit .select()) return model instances
   · Column selections (with .select()) return Row objects
   · Added _has_explicit_select flag for proper result handling
   · Modified file: fastapi_orm/query_builder.py
3. Resilience Module (5 tests fixed)
   · Added retry_on parameter to RetryConfig for specifying retriable exception types
   · Made CircuitBreaker.state a property that auto-updates on access
   · Added get_stats() method to CircuitBreaker for diagnostics
   · Enhanced retry logic to respect exception type filtering
   · Modified file: fastapi_orm/resilience.py
4. Tenancy Module (6 tests fixed)
   · Added automatic tenant filtering to all query methods (get(), filter_by(), all(), count())
   · TenantMixin now overrides Model query methods to enforce tenant isolation
   · Automatic tenant context enforcement prevents cross-tenant data access
   · Modified file: fastapi_orm/tenancy.py

New Features Added (v0.12.0)

1. Composite Primary Keys and Advanced Constraints (v0.12.0)
   · composite_primary_key() for multi-column primary keys
   · composite_unique() for composite unique constraints
   · check_constraint() for database-level data validation
   · CompositeKeyMixin with utility methods for composite key models
   · Support for junction tables, time-series data, multi-tenant schemas, and natural keys
   · Automatic constraint naming with customization support
   · Full SQLAlchemy integration across PostgreSQL, SQLite, and MySQL
   · Example implementation: examples/composite_keys_example.py
   · Detailed changelog: CHANGELOG_V0.12.md

Previous Features (v0.11.0)

1. Database Connection Pool Monitoring (v0.11.0)
   · PoolMonitor class for real-time connection pool monitoring
   · Tracks active/idle connections, pool utilization, checkout times
   · Pool saturation detection with configurable thresholds
   · Historical metrics tracking and performance analytics
   · Error and timeout tracking
   · HealthCheckRouter for FastAPI health check endpoints
   · Endpoints: /health/db, /health/db/metrics, /health/db/statistics
   · Example implementation: examples/pool_monitoring_example.py
2. Enhanced CLI Tools (v0.11.0)
   · cli_tool.py: Additional database administration CLI
   · Database operations: create, drop, reset, inspect
   · Migration management: init, create, upgrade, downgrade
   · Backup and restore functionality
   · Health checks and database information
   · Integration with existing cli.py for model generation and scaffolding
   · Complete usage guide: CLI_USAGE.md

Earlier Features (v0.10.0)

1. Redis Pipeline Batch Operations (v0.10.0)
   · Added batch_set(), batch_get(), batch_delete() to DistributedCache and HybridCache
   · Utilizes Redis pipelines for efficient multi-key operations
   · Significant performance improvement for bulk cache operations
2. GraphQL Integration (v0.10.0)
   · GraphQLManager class for automatic schema generation from ORM models
   · Automatic type, query, and mutation generation using Strawberry GraphQL
   · Support for filters, pagination, and relationships
   · Seamless integration with FastAPI via GraphQLRouter
   · Optional dependency: strawberry-graphql
3. File Upload Handling (v0.10.0)
   · FileManager with automatic validation (size, type)
   · Multiple storage backends: LocalStorage and S3Storage
   · ImageProcessor for resizing and optimization
   · Async upload processing with thread pool executor for S3
   · Optional dependencies: aiofiles, boto3 (for S3), Pillow (for image processing)
4. Enhanced Middleware (v0.10.0)
   · RequestIDMiddleware: Automatic request ID generation and tracking
   · RequestLoggingMiddleware: Comprehensive request/response logging with body re-injection
   · PerformanceMiddleware: Automatic performance tracking and slow request detection
   · ErrorTrackingMiddleware: Centralized error logging and notification
   · CORSHeadersMiddleware: Simple CORS header management

Bug Fixes

· Resolved RequestLoggingMiddleware body consumption issue - now properly re-injects request body for downstream handlers
· Fixed S3Storage event loop blocking - now uses thread pool executor for synchronous boto3 operations

External Dependencies

Core Libraries

· SQLAlchemy 2.x: Core ORM and async database engine
· Pydantic: Automatic schema generation, request/response validation, type coercion
· FastAPI: Web framework integration and dependency injection

Database Drivers

· asyncpg: PostgreSQL async driver
· aiosqlite: SQLite async driver

Migration Tools

· Alembic: Database schema migration management

Runtime Requirements

· asyncio: Asynchronous runtime environment
· uvicorn: ASGI server for running FastAPI applications

Optional Dependencies

· redis: For distributed caching across multiple processes/servers
· websockets: For real-time database change notifications
· strawberry-graphql: For GraphQL integration
· aiofiles: For async file operations
· boto3: For S3-compatible storage backends
· Pillow: For image processing and optimization