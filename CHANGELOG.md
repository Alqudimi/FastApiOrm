FastAPI ORM - Comprehensive Changelog & Feature Documentation

Version Overview

Version Release Focus Key Features
v0.13.0 MySQL/MariaDB Support mysql+asyncmy and mariadb+asyncmy URLs, URL validation, driver availability checks
v0.4.0 Field Types & Aggregations Date/Time fields, ArrayField, TimestampMixin, aggregation functions
v0.5.0 Advanced Features Hooks, indexes, JSON queries, full-text search, resilience
v0.8.0 Development Tools CLI, factories, validation, read replicas, polymorphic relations
v0.10.0 Query & Performance Query builder, constraints, pool management, performance tools
v0.11.0 Monitoring & CLI Pool monitoring, health checks, enhanced CLI tools
v0.12.0 Data Modeling Composite keys, advanced constraints

## v0.13.0 — MySQL/MariaDB Support

FastAPI ORM now supports **MySQL and MariaDB** through the ``asyncmy`` and
``aiomysql`` async drivers. The core ``Database`` class already handled
these URLs natively via SQLAlchemy once the driver was installed; this
release adds the missing pieces that make MySQL a first-class citizen:

- ``fastapi_orm.mysql_support`` module with four helpers:
  ``is_mysql_url()``, ``get_mysql_driver()``, ``validate_mysql_url()``, and
  ``check_mysql_driver_available()``.
- URL validation that rejects malformed MySQL URLs, unknown driver suffixes
  (e.g. ``mysql+unknown://``), and socket-only URLs missing a host.
- A runtime driver-availability check that tells users exactly which package
  to install (``pip install asyncmy``) when the driver is missing.
- Documentation, a runnable example (``examples/mysql_example.py``), and
  exports through the top-level ``fastapi_orm`` namespace.

Drivers supported: ``mysql+asyncmy``, ``mariadb+asyncmy``, ``mysql+aiomysql``.
All are **optional** dependencies — SQLite and PostgreSQL users pay no
installation cost.

---

🎯 Core Features by Category

1. Field Types & Data Modeling

Basic Field Types

```python
from fastapi_orm import (
    Model, IntegerField, StringField, DateField, 
    TimeField, ArrayField, JSONField, DateTimeField,
    BooleanField, TextField, DecimalField, FloatField
)

class User(Model):
    __tablename__ = "users"
    
    # Basic fields
    id: int = IntegerField(primary_key=True)
    username: str = StringField(max_length=50)
    email: str = StringField(max_length=255)
    
    # Specialized fields
    birth_date: date = DateField(nullable=False)
    opening_time: time = TimeField(nullable=False)
    tags: List[str] = ArrayField(String(50), default=[])
    metadata: dict = JSONField(nullable=True)
    created_at: datetime = DateTimeField(auto_now_add=True)
    updated_at: datetime = DateTimeField(auto_now=True)
```

Composite Primary Keys & Constraints

```python
from fastapi_orm.composite_keys import (
    composite_primary_key, composite_unique, check_constraint,
    CompositeKeyMixin, constraints
)

class OrderItem(Model, CompositeKeyMixin):
    __tablename__ = "order_items"
    
    order_id: int = IntegerField()
    product_id: int = IntegerField()
    quantity: int = IntegerField()
    unit_price: Decimal = DecimalField(precision=10, scale=2)
    
    __table_args__ = (
        composite_primary_key("order_id", "product_id"),
        check_constraint("quantity > 0", name="ck_positive_quantity"),
        check_constraint("unit_price > 0", name="ck_positive_price"),
    )
    
    @classmethod
    def _composite_key_fields(cls):
        return ("order_id", "product_id")

# Query by composite key
item = await OrderItem.get_by_composite_key(
    session, order_id=123, product_id=456
)
```

Abstract Models & Mixins

```python
from fastapi_orm import AbstractModel, TimestampMixin, FullTextSearchMixin

class TimestampedModel(AbstractModel):
    __abstract__ = True
    created_at = DateTimeField(auto_now_add=True)
    updated_at = DateTimeField(auto_now=True)

class Article(Model, TimestampMixin, FullTextSearchMixin):
    __tablename__ = "articles"
    title: str = StringField(max_length=200)
    content: str = TextField()
    search_vector = create_search_vector('title', 'content')
```

---

2. Advanced Query Building

Query Builder with CTEs and Window Functions

```python
from fastapi_orm import QueryBuilder, WindowFunction, CaseBuilder, SubqueryBuilder
from fastapi_orm import cte, build_case

# Common Table Expressions (CTEs)
qb = QueryBuilder(Employee)
high_earners_cte = cte(
    select(Employee).where(Employee.salary > 75000),
    name="high_earners"
)
results = await qb.with_cte(high_earners_cte).execute(session)

# Window Functions
ranked = await WindowFunction.rank_over(
    session, Employee,
    partition_by=[Employee.department_id],
    order_by=[Employee.salary.desc()],
    dense=True
)

# CASE/WHEN Statements
salary_band = build_case(
    (Employee.salary < 50000, "Entry Level"),
    (Employee.salary < 75000, "Mid Level"),
    (Employee.salary < 100000, "Senior Level"),
    else_="Executive"
)

# Subqueries
post_count_subq = SubqueryBuilder.scalar_subquery(
    select(func.count(Post.id)).where(Post.author_id == User.id)
)
query = select(User).where(post_count_subq > 5)
```

Aggregations and Group By

```python
from fastapi_orm import AggregationMixin

class Post(Model, AggregationMixin):
    __tablename__ = "posts"
    author_id: int = IntegerField()
    views: int = IntegerField(default=0)

# Group by with aggregates
results = await Post.group_by(
    session,
    'author_id',
    aggregates={
        'post_count': 'count',
        'total_views': ('sum', 'views'),
        'avg_views': ('avg', 'views')
    },
    having={'post_count__gt': 10},
    order_by=['-total_views']
)
```

Full-Text Search

```python
from fastapi_orm import create_search_vector, FullTextSearchMixin

class Article(Model, FullTextSearchMixin):
    __tablename__ = "articles"
    title: str = StringField(max_length=200)
    content: str = TextField()
    search_vector = create_search_vector('title', 'content')
    
    __table_args__ = (
        Index('idx_article_search', search_vector, postgresql_using='gin'),
    )

# Search articles
results = await Article.search(
    session, "python & (fastapi | django)", rank_threshold=0.1, limit=10
)
```

JSON Field Operations

```python
from fastapi_orm import json_contains, json_has_key, json_path

# JSON query operations
users = await User.filter_by(
    session,
    metadata=json_contains({"subscription": "premium"})
)

users = await User.filter_by(
    session,
    metadata=json_has_key("profile_picture")
)
```

---

3. Validation & Constraints

Field-Level Validation

```python
from fastapi_orm import (
    email_validator, length_range, min_value, max_value,
    strong_password, cross_field_validator
)

class User(Model):
    __tablename__ = "users"
    
    email: str = StringField(
        max_length=255,
        validators=[email_validator()]
    )
    
    age: int = IntegerField(
        validators=[min_value(18), max_value(120)]
    )
    
    password: str = StringField(
        max_length=255,
        validators=[length_range(8, 128), strong_password(min_length=8)]
    )

# Cross-field validation
@cross_field_validator('end_date', 'start_date')
def validate_date_range(end_date, start_date):
    if end_date < start_date:
        raise ValidationError("End date must be after start date")
```

Advanced Constraint Management

```python
from fastapi_orm import (
    CheckConstraintValidator, UniqueTogetherValidator, 
    ForeignKeyHelper, ConstraintBuilder, create_constraint_set
)

# CHECK constraints
validator = CheckConstraintValidator()
validator.add_range("price", min_value=0, max_value=10000)
validator.add_regex("sku", r'^[A-Z]{3}-\d{4}$', "SKU format: ABC-1234")
await validator.validate({"sku": "ABC-1234", "price": 99.99})

# Unique together
class Product(Model):
    __tablename__ = "products"
    sku: str = StringField(max_length=50)
    company_id: int = IntegerField()
    __unique_together__ = [("sku", "company_id")]

# Foreign key validation
await ForeignKeyHelper.validate_fk(session, Company, "id", company_id)
can_delete, reasons = await ForeignKeyHelper.can_delete(
    session, Company, company_id, [(Product, "company_id")]
)
```

---

4. Performance & Optimization

Connection Pool Management

```python
from fastapi_orm import PoolMonitor, ConnectionLeakDetector, PoolOptimizer

# Pool monitoring
monitor = PoolMonitor(db.engine, enable_tracking=True)
stats = await monitor.get_stats()
health = await monitor.check_health()

# Leak detection
leaks = await monitor.detect_leaks(threshold_seconds=300)
detector = ConnectionLeakDetector(monitor)
await detector.start_monitoring()

# Optimization
optimizer = PoolOptimizer(monitor)
recommendations = await optimizer.get_recommendations()
analysis = await optimizer.analyze_patterns(duration_seconds=60)
```

N+1 Query Detection

```python
from fastapi_orm import N1Detector

detector = N1Detector(threshold=3, time_window=1.0)
detector.start()

# Your code that might have N+1
users = await User.all(session)
for user in users:
    posts = await Post.filter(session, user_id=user.id)  # N+1 detected!

warnings = detector.get_warnings()
report = detector.get_report()
```

Query Analysis & Index Recommendations

```python
from fastapi_orm import QueryAnalyzer, IndexRecommender, PerformanceProfiler

# Query analysis
analyzer = QueryAnalyzer(session)
analysis = await analyzer.analyze(
    select(User).where(User.age > 18).order_by(User.created_at)
)

# Index recommendations
recommender = IndexRecommender(min_frequency=3)
recommender.record_query("users", ["age", "is_active"])
recommendations = recommender.get_recommendations()

# Performance profiling
profiler = PerformanceProfiler()
async with profiler.profile("user_queries"):
    users = await User.all(session)
stats = profiler.get_stats()
```

---

5. Database Scaling & Resilience

Read Replica Support

```python
from fastapi_orm import create_replica_manager, with_read_session, with_write_session

# Configure primary and replicas
manager = create_replica_manager(
    primary_url="postgresql+asyncpg://user:pass@primary:5432/db",
    replica_urls=[
        "postgresql+asyncpg://user:pass@replica1:5432/db",
        "postgresql+asyncpg://user:pass@replica2:5432/db",
    ],
    strategy="round_robin",
    health_check_interval=30
)

await manager.connect()

# Read operations use replicas
async with with_read_session(manager) as session:
    users = await User.all(session)  # Uses replica

# Write operations use primary
async with with_write_session(manager) as session:
    user = await User.create(session, username="john")  # Uses primary
```

Database Resilience

```python
from fastapi_orm import with_retry, resilient_connect, wait_for_database

# Automatic retry with exponential backoff
@with_retry(max_attempts=3)
async def create_user(session, username, email):
    return await User.create(session, username=username, email=email)

# Wait for database readiness
db = Database("postgresql+asyncpg://...")
if await wait_for_database(db, timeout=30):
    print("Database ready!")

# Resilient connection
await resilient_connect(db, max_attempts=5)
```

---

6. Development Tools & CLI

Command-Line Interface

```bash
# Database lifecycle
python -m fastapi_orm db-create --database-url "sqlite+aiosqlite:///./app.db"
python -m fastapi_orm db-drop --database-url "sqlite+aiosqlite:///./app.db"
python -m fastapi_orm db-reset --database-url "sqlite+aiosqlite:///./app.db"

# Health checks
python -m fastapi_orm health --database-url "postgresql://..." --verbose

# Schema inspection
python -m fastapi_orm inspect --database-url "sqlite+aiosqlite:///./app.db"

# Model generation
python -m fastapi_orm generate-models --database-url "postgresql://..." --output models.py

# CRUD scaffolding
python -m fastapi_orm scaffold User --fields "name:str,email:str,age:int" --output api/users.py

# Migration management
python -m fastapi_orm create-migration "Add users" --database-url "sqlite+aiosqlite:///./app.db"
python -m fastapi_orm upgrade --database-url "sqlite+aiosqlite:///./app.db"
```

Model Factory System

```python
from fastapi_orm import ModelFactory, Faker, Sequence, SubFactory

class UserFactory(ModelFactory):
    class Meta:
        model = User
    
    username = Faker('user_name')
    email = Faker('email')
    age = Faker('random_int', min=18, max=80)
    is_active = True

# Generate test data
user = await UserFactory.create(session)
users = await UserFactory.create_batch(session, 10)
admin = await UserFactory.create(session, username="admin", is_active=True)
```

---

7. Monitoring & Health Checks

Pool Monitoring & Health Endpoints

```python
from fastapi import FastAPI
from fastapi_orm import Database, PoolMonitor, HealthCheckRouter

app = FastAPI()
db = Database("postgresql+asyncpg://user:pass@localhost/db", pool_size=10)
monitor = PoolMonitor(db, saturation_threshold=0.8)

health_router = HealthCheckRouter(monitor)
app.include_router(health_router.router, prefix="/health", tags=["health"])

@app.on_event("startup")
async def startup():
    await monitor.start_monitoring()

@app.on_event("shutdown")
async def shutdown():
    await monitor.stop_monitoring()
```

Health Endpoints:

· /health/db - Overall database health status
· /health/db/metrics - Detailed connection pool metrics
· /health/db/statistics - Historical statistics
· /health/db/saturation - Pool saturation check

---

8. Advanced Relationships & Patterns

Polymorphic Relationships

```python
from fastapi_orm import PolymorphicMixin, GenericForeignKey

class Comment(Model, PolymorphicMixin):
    __tablename__ = "comments"
    
    id: int = IntegerField(primary_key=True)
    content: str = StringField(max_length=500)
    
    # Polymorphic fields
    content_type: str = StringField(max_length=50)
    content_id: int = IntegerField()
    
    # Generic relationship
    content_object = GenericForeignKey('content_type', 'content_id')

# Usage
post = await Post.get(session, 1)
comment = await Comment.create(
    session, content="Great post!", content_object=post
)
related_object = await comment.get_content_object(session)
```

Model Hooks and Signals

```python
from fastapi_orm import get_signals, receiver

class User(Model):
    __tablename__ = "users"
    username: str = StringField(max_length=100)
    
    @classmethod
    async def pre_save_hook(cls, instance, **kwargs):
        print(f"About to save: {instance.username}")
    
    @classmethod
    async def post_save_hook(cls, instance, created, **kwargs):
        if created:
            print(f"New user created: {instance.username}")

# Global signals
signals = get_signals()

@receiver(signals.post_save, sender=User)
async def on_user_saved(sender, instance, created, **kwargs):
    if created:
        await send_welcome_email(instance.email)
```

---

9. Index Management

Advanced Indexing

```python
from fastapi_orm import create_index, create_partial_index, create_gin_index

class User(Model):
    __tablename__ = "users"
    
    email: str = StringField(max_length=255)
    username: str = StringField(max_length=100)
    is_active: bool = BooleanField(default=True)
    tags = ArrayField(nullable=True)
    
    __table_args__ = (
        # Composite index
        create_index("idx_email_username", email, username),
        
        # Partial index - only active users
        create_partial_index(
            "idx_active_username", username,
            condition=is_active == True, unique=True
        ),
        
        # GIN index for array operations
        create_gin_index("idx_user_tags", tags),
    )
```

---

10. Database Views

Regular and Materialized Views

```python
from fastapi_orm import ViewManager, MaterializedViewRefresher

view_mgr = ViewManager(engine)

# Create regular view
await view_mgr.create_view(
    "active_users",
    "SELECT * FROM users WHERE is_active = true",
    or_replace=True
)

# Create materialized view (PostgreSQL)
await view_mgr.create_materialized_view(
    "user_stats",
    '''
    SELECT department_id, COUNT(*) as user_count, AVG(salary) as avg_salary
    FROM users GROUP BY department_id
    ''',
    with_data=True,
    indexes=["CREATE INDEX idx_user_stats_dept ON user_stats (department_id)"]
)

# Automated refresh
refresher = MaterializedViewRefresher(view_mgr)
refresher.schedule("user_stats", interval_seconds=3600)
await refresher.start()
```

---

🚀 Migration & Upgrade Guide

Installation

All versions are backward compatible. No breaking changes between releases.

```bash
pip install --upgrade fastapi-orm
```

Import Structure

```python
# Core functionality
from fastapi_orm import Model, Database, Field types

# Advanced features (v0.5.0+)
from fastapi_orm import (
    # Hooks & signals
    get_signals, receiver, HooksMixin,
    
    # Indexes
    create_index, create_partial_index, create_gin_index,
    
    # JSON operations
    json_contains, json_has_key, json_path,
    
    # Full-text search
    create_search_vector, FullTextSearchMixin,
    
    # Aggregations
    AggregationMixin,
    
    # Resilience
    with_retry, resilient_connect,
    
    # Abstract models
    AbstractModel
)

# Query building (v0.10.0+)
from fastapi_orm import (
    QueryBuilder, WindowFunction, CaseBuilder, SubqueryBuilder,
    cte, build_case
)

# Constraints (v0.10.0+)
from fastapi_orm import (
    CheckConstraintValidator, UniqueTogetherValidator,
    ForeignKeyHelper, ConstraintBuilder
)

# Performance tools (v0.10.0+)
from fastapi_orm import (
    PoolMonitor, N1Detector, QueryAnalyzer,
    IndexRecommender, PerformanceProfiler
)

# Composite keys (v0.12.0+)
from fastapi_orm.composite_keys import (
    composite_primary_key, composite_unique, check_constraint,
    CompositeKeyMixin, constraints
)

# Development tools (v0.8.0+)
from fastapi_orm import ModelFactory, Faker
```

---

📊 Feature Availability Matrix

Feature v0.4 v0.5 v0.8 v0.10 v0.11 v0.12
Basic Field Types ✅ ✅ ✅ ✅ ✅ ✅
Aggregations ✅ ✅ ✅ ✅ ✅ ✅
Model Hooks ❌ ✅ ✅ ✅ ✅ ✅
Advanced Indexes ❌ ✅ ✅ ✅ ✅ ✅
JSON Operations ❌ ✅ ✅ ✅ ✅ ✅
Full-Text Search ❌ ✅ ✅ ✅ ✅ ✅
CLI Tools ❌ ❌ ✅ ✅ ✅ ✅
Model Factories ❌ ❌ ✅ ✅ ✅ ✅
Advanced Validation ❌ ❌ ✅ ✅ ✅ ✅
Read Replicas ❌ ❌ ✅ ✅ ✅ ✅
Polymorphic Relations ❌ ❌ ✅ ✅ ✅ ✅
Query Builder ❌ ❌ ❌ ✅ ✅ ✅
Advanced Constraints ❌ ❌ ❌ ✅ ✅ ✅
Pool Monitoring ❌ ❌ ❌ ✅ ✅ ✅
Performance Tools ❌ ❌ ❌ ✅ ✅ ✅
Health Checks ❌ ❌ ❌ ❌ ✅ ✅
Composite Keys ❌ ❌ ❌ ❌ ❌ ✅

---

🎯 Best Practices & Production Readiness

Performance Optimization

1. Use connection pooling with proper monitoring
2. Enable N+1 query detection in development
3. Implement read replicas for high-traffic applications
4. Use materialized views for complex reporting queries
5. Apply index recommendations from the IndexRecommender

Data Integrity

1. Use database constraints for critical business rules
2. Implement application-level validation for user input
3. Use composite unique constraints for business logic
4. Enable foreign key validation for data consistency

Development Efficiency

1. Use CLI tools for rapid prototyping
2. Leverage model factories for testing
3. Implement comprehensive validation with built-in validators
4. Use the query builder for complex queries

Monitoring & Operations

1. Enable health checks for load balancers
2. Monitor connection pool metrics
3. Set up performance profiling in production
4. Use the migration tools for safe schema changes

