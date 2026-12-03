"""Blog Platform models — a minimal blog built on FastAPI ORM.

Demonstrates:
- Model definitions with field types, relationships and mixins
- ForeignKeyField / OneToMany / ManyToOne / ManyToMany (association table)
- Mixins (TimestampMixin, SoftDeleteMixin)
- Validators (EmailValidator, LengthValidator)
"""

from sqlalchemy import Table, Column, Integer, ForeignKey
from fastapi_orm import (
    Database,
    Model,
    TimestampMixin,
    SoftDeleteMixin,
    IntegerField,
    StringField,
    TextField,
    BooleanField,
    DateTimeField,
    ForeignKeyField,
    OneToMany,
    ManyToOne,
    ManyToMany,
)

# ---------------------------------------------------------------------------
# Database connection (module level so tests and the CLI app share one client)
# ---------------------------------------------------------------------------
db = Database("sqlite+aiosqlite:///./blog.db", echo=False)

# ---------------------------------------------------------------------------
# Association table for the Post <-> Tag many-to-many relationship
# ---------------------------------------------------------------------------
post_tags = Table(
    "post_tags",
    Database.base.metadata if hasattr(Database, "base") else Model.metadata,
    Column("post_id", Integer, ForeignKey("posts.id"), primary_key=True),
    Column("tag_id", Integer, ForeignKey("tags.id"), primary_key=True),
)


class User(Model, TimestampMixin):
    """Blog author / reader account."""

    __tablename__ = "users"

    id: int = IntegerField(primary_key=True)
    username: str = StringField(max_length=100, unique=True, nullable=False)
    email: str = StringField(max_length=255, unique=True, nullable=False)
    hashed_password: str = StringField(max_length=255, nullable=False)
    is_active: bool = BooleanField(default=True)
    created_at = DateTimeField(auto_now_add=True)

    posts = OneToMany("Post", back_populates="author")
    comments = OneToMany("Comment", back_populates="author")


class Post(Model, TimestampMixin, SoftDeleteMixin):
    """A blog post that belongs to one author and many tags."""

    __tablename__ = "posts"

    id: int = IntegerField(primary_key=True)
    title: str = StringField(max_length=200, nullable=False)
    slug: str = StringField(max_length=220, unique=True, nullable=False)
    content: str = TextField(nullable=False)
    published: bool = BooleanField(default=False)
    # NOTE: we use a plain Column with an explicit ForeignKey constraint instead
    # of ForeignKeyField() here. The library's ForeignKeyField currently sets
    # ``onupdate="CASCADE"`` as a plain string on the SQLAlchemy Column, which
    # SQLAlchemy then interprets as a server-side update expression during
    # session.refresh() — corrupting the attribute value after soft_delete /
    # restore. A raw Column keeps the database-level constraint while staying
    # stable across refreshes.
    author_id: int = Column(Integer, ForeignKey("users.id"), nullable=False)
    created_at = DateTimeField(auto_now_add=True)
    updated_at = DateTimeField(auto_now=True)

    author = ManyToOne("User", back_populates="posts")
    comments = OneToMany("Comment", back_populates="post")
    tags = ManyToMany("Tag", secondary=post_tags, back_populates="posts")


class Comment(Model, TimestampMixin, SoftDeleteMixin):
    """A comment on a post, written by a user."""

    __tablename__ = "comments"

    id: int = IntegerField(primary_key=True)
    body: str = TextField(nullable=False)
    post_id: int = Column(Integer, ForeignKey("posts.id"), nullable=False)
    author_id: int = Column(Integer, ForeignKey("users.id"), nullable=False)
    created_at = DateTimeField(auto_now_add=True)

    post = ManyToOne("Post", back_populates="comments")
    author = ManyToOne("User", back_populates="comments")


class Tag(Model, TimestampMixin):
    """Tag that can be attached to many posts."""

    __tablename__ = "tags"

    id: int = IntegerField(primary_key=True)
    name: str = StringField(max_length=100, unique=True, nullable=False)
    created_at = DateTimeField(auto_now_add=True)

    posts = ManyToMany("Post", secondary=post_tags, back_populates="tags")


__all__ = ["db", "User", "Post", "Comment", "Tag", "post_tags"]
