"""Small, isolated cross-version restore fixtures for WSIQ-09."""

import pytest
from sqlalchemy import create_engine, event, text
from sqlalchemy.orm import Session


@pytest.fixture
def restore_case(tmp_path, monkeypatch):
    from app.models import BackupJob, Organization
    from app.services import backup, storage_quota

    engine = create_engine("sqlite:///" + str(tmp_path / "historical.db"))
    Organization.__table__.create(engine)
    monkeypatch.setattr(backup.get_settings(), "backup_directory", str(tmp_path / "archives"))
    monkeypatch.setattr(storage_quota, "reconcile", lambda *args, **kwargs: None)
    with Session(engine) as db:
        db.add(Organization(id="one", slug="one", name="Example"))
        db.execute(text("CREATE TABLE cost_reconciliations (id TEXT PRIMARY KEY, organization_id TEXT)"))
        db.execute(text("INSERT INTO cost_reconciliations VALUES ('r', 'one')"))
        db.execute(text("CREATE TABLE ops_plan_items (id TEXT PRIMARY KEY, organization_id TEXT)"))
        db.execute(text("INSERT INTO ops_plan_items VALUES ('p', 'one')"))
        db.commit()
        job = BackupJob(scope="workspace", compression="gzip", file_path=str(backup.backup_root() / "old.jsonl.gz"))
        backup.write_archive(db, job, backup.backup_plan(db, job.scope, "one"), "one")
        db.commit()
        deletes = []

        @event.listens_for(engine, "before_cursor_execute")
        def capture_delete(conn, cursor, statement, parameters, context, executemany):
            if statement.lstrip().upper().startswith("DELETE FROM"):
                deletes.append(statement)

        def restore(dry_run, **kwargs):
            return backup.restore_archive(db, job, "one", dry_run=dry_run, **kwargs)

        yield db, backup.BackupError, restore, deletes
    engine.dispose()


def test_live_only_child_checked_again_after_dry_run(restore_case):
    db, error, restore, deletes = restore_case
    db.execute(text("CREATE TABLE mud_settlement_sources (reconciliation_id TEXT REFERENCES "
                    "cost_reconciliations(id) ON DELETE CASCADE, line_id TEXT)"))
    db.commit()
    expected = {"mud_settlement_sources"}
    assert restore(True, expected_live_only=expected)["dry_run"]
    db.rollback()
    deletes.clear()
    with pytest.raises(error, match="live-only table list changed"):
        restore(False, expected_live_only=set())
    db.rollback()
    db.execute(text("INSERT INTO mud_settlement_sources VALUES ('r','source')"))
    db.commit()
    for dry_run in (False, True):
        with pytest.raises(error, match="mud_settlement_sources"):
            restore(dry_run, expected_live_only=expected)
        db.rollback()
        assert not deletes
        assert db.scalar(text("SELECT line_id FROM mud_settlement_sources")) == "source"


def test_live_columns_are_reported_before_delete(restore_case):
    db, error, restore, deletes = restore_case
    db.execute(text("ALTER TABLE ops_plan_items ADD COLUMN progress_target NUMERIC"))
    db.execute(text("ALTER TABLE ops_plan_items ADD COLUMN progress_unit TEXT"))
    db.execute(text("UPDATE ops_plan_items SET progress_target=500, progress_unit='m'"))
    db.commit()
    for dry_run in (True, False):
        with pytest.raises(error, match="ops_plan_items.*progress_target.*progress_unit"):
            restore(dry_run)
        assert not deletes
        assert db.scalar(text("SELECT progress_target FROM ops_plan_items")) == 500


def test_current_archive_roundtrip(restore_case):
    db, _, restore, _deletes = restore_case
    db.execute(text("INSERT INTO ops_plan_items VALUES ('new', 'one'), ('other', 'two')"))
    db.commit()
    assert restore(True)["dry_run"]
    assert db.scalar(text("SELECT COUNT(*) FROM ops_plan_items")) == 3
    assert restore(False)["applied"]["rows"] == 2
    db.commit()
    assert set(db.scalars(text("SELECT id FROM ops_plan_items"))) == {"p", "other"}


def test_backdated_json_roundtrip_retains_structure_and_decimal_text(restore_case):
    from app.models import BackupJob
    from app.services import backup

    db, _, _, _ = restore_case
    db.execute(text("CREATE TABLE custom_dataset_rows (id TEXT PRIMARY KEY, organization_id TEXT, data JSON)"))
    db.execute(text("CREATE TABLE custom_dataset_imports (id TEXT PRIMARY KEY, organization_id TEXT, mapping JSON, error_snapshot JSON)"))
    source = '{"code":"00002","amount":123456789012345.12345678,"closed":false,"missing":null}'
    db.execute(text("INSERT INTO custom_dataset_rows VALUES ('row','one',:source)"), {"source": source})
    db.execute(text("INSERT INTO custom_dataset_imports VALUES ('batch','one',:mapping,NULL)"),
               {"mapping": '["code","amount"]'})
    db.commit()
    job = BackupJob(scope="workspace", compression="gzip", file_path=str(backup.backup_root() / "register.jsonl.gz"))
    backup.write_archive(db, job, backup.backup_plan(db, job.scope, "one"), "one")
    db.commit()
    db.execute(text("UPDATE custom_dataset_rows SET data='{}'"))
    assert backup.restore_archive(db, job, "one", dry_run=True)["dry_run"]
    assert db.scalar(text("SELECT data FROM custom_dataset_rows")) == "{}"
    backup.restore_archive(db, job, "one", dry_run=False)
    db.commit()
    assert db.scalar(text("SELECT data FROM custom_dataset_rows")) == source
    assert db.execute(text("SELECT mapping, error_snapshot FROM custom_dataset_imports")).one() == (
        '["code","amount"]', None,
    )


def test_legacy_python_mapping_text_cannot_be_restored_as_a_json_string(restore_case):
    from app.models import BackupJob
    from app.services import backup

    db, error, _, _ = restore_case
    # Reproduce the scalar text written to old archives by str(dict).
    db.execute(text("CREATE TABLE custom_dataset_rows (id TEXT PRIMARY KEY, organization_id TEXT, data JSON)"))
    db.execute(text("INSERT INTO custom_dataset_rows VALUES ('row','one',:data)"), {"data": "{'flag': False}"})
    db.commit()
    job = BackupJob(scope="workspace", compression="gzip", file_path=str(backup.backup_root() / "invalid.jsonl.gz"))
    backup.write_archive(db, job, backup.backup_plan(db, job.scope, "one"), "one")
    db.execute(text("UPDATE custom_dataset_rows SET data='{}'"))
    db.commit()
    with pytest.raises(error, match="Invalid JSON in custom_dataset_rows.data"):
        backup.restore_archive(db, job, "one", dry_run=True)
    assert db.scalar(text("SELECT data FROM custom_dataset_rows")) == "{}"
