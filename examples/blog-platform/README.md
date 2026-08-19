# Blog Platform — Real-World Example for FastAPI ORM

A small but complete REST API for a blog, built on top of
[FastAPI ORM](https://github.com/Alqudimi/FastApiOrm). It demonstrates the
library's core features in a realistic, production-style codebase: model
definitions with field types and relationships, mixins, query helpers,
pagination and soft delete — wired together with FastAPI, JWT
authentication and a proper request lifecycle.

## What it demonstrates

| FastAPI ORM feature | Where |
| --- | --- |
| Field types (`IntegerField`, `StringField`, `TextField`, `BooleanField`, `DateTimeField`) | `models.py` |
| Relationships (`OneToMany`, `ManyToOne`, `ManyToMany` with an association table) | `models.py` |
| Mixins (`TimestampMixin`, `SoftDeleteMixin`) | `models.py` |
| Query helpers (`Q` objects for OR conditions, `filter_by`, `paginate`) | `main.py` — search and listing endpoints |
| Soft delete + restore (`soft_delete`, `restore`, `all_with_deleted`) | `main.py` — delete / restore endpoints |
| Database lifecycle (`Database.create_tables`, async sessions) | `main.py` — FastAPI lifespan |

## Run it

```bash
# From the repo root
pip install -e .                                   # install FastAPI ORM itself
pip install -r examples/blog-platform/requirements.txt

cd examples/blog-platform
uvicorn main:app --reload
```

Once the server is up, the interactive API docs are available at
<http://127.0.0.1:8000/docs>.

A quick walk-through with `curl`:

```bash
# Register and log in
curl -X POST http://127.0.0.1:8000/register \
  -H "Content-Type: application/json" \
  -d '{"username":"alice","email":"alice@example.com","password":"supersecret"}'

TOKEN=$(curl -s -X POST http://127.0.0.1:8000/login \
  -H "Content-Type: application/json" \
  -d '{"username":"alice","password":"supersecret"}' | python3 -c "import sys,json;print(json.load(sys.stdin)['access_token'])")

# Create a tag and a post
curl -X POST http://127.0.0.1:8000/tags \
  -H "Authorization: Bearer $TOKEN" \
  -H "Content-Type: application/json" \
  -d '{"name":"python"}'

curl -X POST http://127.0.0.1:8000/posts \
  -H "Authorization: Bearer $TOKEN" \
  -H "Content-Type: application/json" \
  -d '{"title":"Hello FastAPI ORM","content":"Body of the post","published":true,"tag_ids":[1]}'

# Search, soft-delete and restore
curl "http://127.0.0.1:8000/posts?search=fastapi"
curl -X DELETE http://127.0.0.1:8000/posts/1 -H "Authorization: Bearer $TOKEN"   # 204, soft delete
curl -X POST http://127.0.0.1:8000/posts/1/restore -H "Authorization: Bearer $TOKEN"  # restores it
```

## Test it

```bash
cd examples/blog-platform
python3 -m pytest tests/ -v
```

All 12 tests drive the application through Starlette's `TestClient` and cover
registration / login, CRUD for posts, comments and tags, search and filtering,
authorisation checks between users, soft delete / restore and duplicate
rejection.

## API reference

| Method | Path | Auth | Description |
| --- | --- | --- | --- |
| POST | `/register` | No | Register a new user, returns a JWT |
| POST | `/login` | No | Log in, returns a JWT |
| GET | `/posts` | No | List published posts; `?search=`, `?page=`, `?page_size=` |
| GET | `/posts/{id}` | No | Get a published post (404 if draft or deleted) |
| POST | `/posts` | Yes | Create a post (`title`, `content`, `published`, `tag_ids`) |
| PATCH | `/posts/{id}` | Yes | Update a post — only the author may edit |
| DELETE | `/posts/{id}` | Yes | Soft-delete a post (204) |
| POST | `/posts/{id}/restore` | Yes | Restore a soft-deleted post |
| GET | `/posts/{id}/comments` | No | List comments on a post |
| POST | `/posts/{id}/comments` | Yes | Add a comment |
| DELETE | `/comments/{id}` | Yes | Soft-delete a comment |
| GET | `/tags` | No | List tags |
| POST | `/tags` | Yes | Create a tag |

## Notes for maintainers

**ForeignKeyField workaround.** `Post.author_id` and `Comment.post_id` /
`Comment.author_id` are defined as plain
`Column(Integer, ForeignKey(...), nullable=False)` rather than through the
library's `ForeignKeyField()` helper. The helper currently attaches
`onupdate="CASCADE"` as a plain string to the SQLAlchemy `Column`; SQLAlchemy
then interprets that string as a server-side update expression during the
`session.refresh()` call made by `SoftDeleteMixin.soft_delete()` /
`restore()`, which corrupts the attribute value (it becomes the literal
string `"CASCADE"`) and breaks ownership checks right after a soft delete.
A raw `Column` keeps the database-level foreign-key constraint and the
relationship resolution intact while avoiding the corruption. See
[`fastapi_orm/relations.py`](../../fastapi_orm/relations.py) and issue #8 for
context.

**Dependencies.** Authentication uses `python-jose[cryptography]` and
`passlib[bcrypt]` — both are pinned in `requirements.txt` (a pinned
`bcrypt==4.0.1` is required because newer `bcrypt` releases broke the legacy
`passlib` hashing API). The `SECRET_KEY` is read from the `SECRET_KEY`
environment variable; default to a placeholder that must be changed in
production.

**Testing.** Tests share a single `blog.db` file inside this directory, which
is recreated at the start of each pytest session via the session-scoped
`_prepare_database` fixture in `tests/conftest.py`. Run tests from this
directory so the relative SQLite path resolves correctly.
