"""
Test suite for SoftDeleteMixin recovery and permanent deletion features (Issue #6).

Covers:
- Audit tracking: deleted_by / restored_by on soft_delete() / restore()
- Recovery workflow: soft_delete -> restore (with audit) -> re-delete
- Permanent deletion: lifecycle guard, row removal, query exclusion
- Bulk cleanup: cleanup_deleted() with and without older_than threshold
- Query filtering correctness after purge (all/get/filter/count/exists/paginate/
  all_with_deleted/only_deleted must stay consistent)
"""
import pytest
import pytest_asyncio
from datetime import datetime, timedelta

from fastapi_orm import Database, Model, IntegerField, StringField
from fastapi_orm.mixins import SoftDeleteMixin


class AuditedUser(Model, SoftDeleteMixin):
    __tablename__ = "audited_users"

    id: int = IntegerField(primary_key=True)
    username: str = StringField(max_length=100, nullable=False)


@pytest_asyncio.fixture
async def db():
    database = Database("sqlite+aiosqlite:///:memory:", echo=False)
    await database.create_tables()
    yield database
    await database.close()


# ---------------------------------------------------------------- audit fields

@pytest.mark.asyncio
async def test_soft_delete_records_deleted_by(db):
    """deleted_by is persisted when soft-deleting with an operator identifier."""
    async with db.session() as session:
        user = await AuditedUser.create(session, username="alice")
        await user.soft_delete(session, deleted_by="admin")
        assert user.deleted_by == "admin"
        assert user.deleted_at is not None


@pytest.mark.asyncio
async def test_soft_delete_without_operator_leaves_deleted_by_null(db):
    """Calling soft_delete() without deleted_by does not touch the audit column."""
    async with db.session() as session:
        user = await AuditedUser.create(session, username="bob")
        await user.soft_delete(session)
        assert user.deleted_by is None


@pytest.mark.asyncio
async def test_restore_records_restored_by(db):
    """Restore keeps deleted_by intact and records who performed the recovery."""
    async with db.session() as session:
        user = await AuditedUser.create(session, username="carol")
        await user.soft_delete(session, deleted_by="admin")
        await user.restore(session, restored_by="support")
        assert user.restored_by == "support"
        assert user.deleted_by == "admin"
        assert user.is_deleted is False


@pytest.mark.asyncio
async def test_soft_delete_double_delete_raises(db):
    """Soft-deleting an already deleted record raises instead of silent overwrite."""
    async with db.session() as session:
        user = await AuditedUser.create(session, username="dave")
        await user.soft_delete(session)
        with pytest.raises(ValueError, match="already soft-deleted"):
            await user.soft_delete(session)
        # Audit trail is untouched after the failed call
        assert user.is_deleted is True


@pytest.mark.asyncio
async def test_restore_of_active_record_raises(db):
    """Restoring a record that is not deleted raises instead of a no-op."""
    async with db.session() as session:
        user = await AuditedUser.create(session, username="eve")
        with pytest.raises(ValueError, match="not soft-deleted"):
            await user.restore(session)
        assert user.is_deleted is False


# ------------------------------------------------------------ lifecycle round trips

@pytest.mark.asyncio
async def test_delete_restore_reredelete_lifecycle(db):
    """Full lifecycle: create -> soft delete -> restore -> soft delete keeps audit."""
    async with db.session() as session:
        user = await AuditedUser.create(session, username="frank")
        await user.soft_delete(session, deleted_by="admin")
        await user.restore(session, restored_by="support")
        await user.soft_delete(session, deleted_by="cleanup_job")
        assert user.deleted_by == "cleanup_job"
        assert user.restored_by == "support"


@pytest.mark.asyncio
async def test_all_round_trips_include_restored_records(db):
    """A restored record is indistinguishable from a never-deleted one in queries."""
    async with db.session() as session:
        user = await AuditedUser.create(session, username="grace")
        await user.soft_delete(session)
        assert await AuditedUser.count(session) == 0
        await user.restore(session)
        assert await AuditedUser.count(session) == 1
        assert await AuditedUser.get(session, user.id) is not None
        assert user in await AuditedUser.all(session)


# ---------------------------------------------------------------- hard delete

@pytest.mark.asyncio
async def test_permanent_delete_on_active_record_raises(db):
    """Purging an active record is forbidden to preserve the audit trail."""
    async with db.session() as session:
        user = await AuditedUser.create(session, username="heidi")
        with pytest.raises(ValueError, match="not soft-deleted"):
            await user.permanent_delete(session)
        # The record still exists and is visible
        assert await AuditedUser.count(session) == 1


@pytest.mark.asyncio
async def test_permanent_delete_removes_row(db):
    """A purged record is gone: not in any query result, count drops."""
    async with db.session() as session:
        user = await AuditedUser.create(session, username="ivan")
        await user.soft_delete(session)
        await user.permanent_delete(session)

        assert await AuditedUser.count(session) == 0
        assert await AuditedUser.get(session, user.id) is None
        assert await AuditedUser.all_with_deleted(session) == []
        assert await AuditedUser.only_deleted(session) == []
        exists = await AuditedUser.exists(session, username="ivan")
        assert exists is False


@pytest.mark.asyncio
async def test_permanent_delete_records_operator(db):
    """The purge operator is recorded in deleted_by and purged_at is set."""
    async with db.session() as session:
        user = await AuditedUser.create(session, username="judy")
        await user.soft_delete(session, deleted_by="admin")
        await user.permanent_delete(session, deleted_by="gdpr_job")
        assert user.deleted_by == "gdpr_job"
        assert user.purged_at is not None


@pytest.mark.asyncio
async def test_permanent_delete_instance_expunged(db):
    """After purging, the instance is expunged and cannot be reused blindly."""
    async with db.session() as session:
        user = await AuditedUser.create(session, username="karl")
        await user.soft_delete(session)
        await user.permanent_delete(session)
        from sqlalchemy import inspect
        assert inspect(user).detached is True


@pytest.mark.asyncio
async def test_active_records_still_visible_after_purge_of_deleted(db):
    """Purging deleted records never affects active ones."""
    async with db.session() as session:
        active = await AuditedUser.create(session, username="laura")
        doomed = await AuditedUser.create(session, username="mallory")
        await doomed.soft_delete(session)
        await doomed.permanent_delete(session)
        assert await AuditedUser.count(session) == 1
        assert (await AuditedUser.all(session))[0].username == "laura"


# ---------------------------------------------------------------- bulk cleanup

@pytest.mark.asyncio
async def test_cleanup_deleted_purges_all_soft_deleted(db):
    """cleanup_deleted() without a threshold purges every soft-deleted record."""
    async with db.session() as session:
        await AuditedUser.create(session, username="a1")
        await AuditedUser.create(session, username="a2")
        doomed1 = await AuditedUser.create(session, username="a3")
        doomed2 = await AuditedUser.create(session, username="a4")
        await doomed1.soft_delete(session)
        await doomed2.soft_delete(session)
        count = await AuditedUser.cleanup_deleted(session, deleted_by="housekeeping")
        assert count == 2
        assert await AuditedUser.count(session) == 2


@pytest.mark.asyncio
async def test_cleanup_deleted_respects_older_than_threshold(db):
    """Only records soft-deleted earlier than the threshold are purged."""
    async with db.session() as session:
        fresh = await AuditedUser.create(session, username="fresh")
        stale = await AuditedUser.create(session, username="stale")
        await fresh.soft_delete(session)
        await stale.soft_delete(session)
        # Artificially age the stale record past the threshold
        stale.deleted_at = datetime.utcnow() - timedelta(days=31)
        await session.flush()
        count = await AuditedUser.cleanup_deleted(
            session, older_than=timedelta(days=30), deleted_by="retention_job"
        )
        assert count == 1
        # Only the aged-out record was purged; 'fresh' remains soft-deleted
        assert await AuditedUser.get_by(session, username="stale") is None
        assert (await AuditedUser.only_deleted(session))[0].username == "fresh"


@pytest.mark.asyncio
async def test_cleanup_deleted_skips_active_records(db):
    """cleanup_deleted() never purges records that were never soft-deleted."""
    async with db.session() as session:
        await AuditedUser.create(session, username="keeper")
        count = await AuditedUser.cleanup_deleted(session)
        assert count == 0
        assert await AuditedUser.count(session) == 1


@pytest.mark.asyncio
async def test_cleanup_deleted_records_operator_on_all_purged_rows(db):
    """The operator argument is written to deleted_by of every purged row."""
    async with db.session() as session:
        doomed = await AuditedUser.create(session, username="purged_me")
        await doomed.soft_delete(session, deleted_by="original_admin")
        await AuditedUser.cleanup_deleted(session, deleted_by="gdpr")
        assert doomed.deleted_by == "gdpr"
        assert doomed.purged_at is not None


# ------------------------------------------------------------ query consistency

@pytest.mark.asyncio
async def test_all_with_deleted_excludes_purged_but_keeps_soft_deleted(db):
    """all_with_deleted() returns soft-deleted rows but never purged ones."""
    async with db.session() as session:
        active = await AuditedUser.create(session, username="x1")
        soft = await AuditedUser.create(session, username="x2")
        purged = await AuditedUser.create(session, username="x3")
        await soft.soft_delete(session)
        await purged.soft_delete(session)
        await purged.permanent_delete(session)
        rows = await AuditedUser.all_with_deleted(session)
        assert {r.username for r in rows} == {"x1", "x2"}


@pytest.mark.asyncio
async def test_only_deleted_excludes_purged_records(db):
    """only_deleted() returns only currently soft-deleted records."""
    async with db.session() as session:
        purged = await AuditedUser.create(session, username="y1")
        kept = await AuditedUser.create(session, username="y2")
        await purged.soft_delete(session)
        await kept.soft_delete(session)
        await purged.permanent_delete(session)
        rows = await AuditedUser.only_deleted(session)
        assert len(rows) == 1
        assert rows[0].username == "y2"


@pytest.mark.asyncio
async def test_filter_by_excludes_purged_records(db):
    """_filter_by still works after purges and excludes purged rows."""
    async with db.session() as session:
        await AuditedUser.create(session, username="z1")
        purged = await AuditedUser.create(session, username="z2")
        await purged.soft_delete(session)
        await purged.permanent_delete(session)
        rows = await AuditedUser.filter_by(session, username="z2")
        assert rows == []
        rows_all = await AuditedUser.filter_by(session)
        assert len(rows_all) == 1


@pytest.mark.asyncio
async def test_count_and_exists_exclude_purged_records(db):
    """count() / exists() do not count purged records."""
    async with db.session() as session:
        purged = await AuditedUser.create(session, username="w1")
        await purged.soft_delete(session)
        await purged.permanent_delete(session)
        assert await AuditedUser.count(session) == 0
        assert await AuditedUser.exists(session, username="w1") is False


@pytest.mark.asyncio
async def test_paginate_excludes_purged_records(db):
    """Pagination total does not include purged records."""
    async with db.session() as session:
        for i in range(5):
            await AuditedUser.create(session, username=f"p{i}")
        purged = await AuditedUser.create(session, username="gone")
        await purged.soft_delete(session)
        await purged.permanent_delete(session)
        # The purged row is excluded from pagination (total 5, not 6)
        page = await AuditedUser.paginate(session, page=1, page_size=10)
        assert page["total"] == 5
        assert len(page["items"]) == 5
        assert all(item.username != "gone" for item in page["items"])
        # A soft-deleted record is also excluded, confirming the two filters compose
        soft = await AuditedUser.create(session, username="soft")
        await soft.soft_delete(session)
        page = await AuditedUser.paginate(session, page=1, page_size=10)
        assert page["total"] == 5
        assert all(item.username != "soft" for item in page["items"])
