"""Stage 3 historical actor attribution and grant review on synthetic records."""
from pathlib import Path
from runpy import run_path

import sqlalchemy as sa
from alembic.migration import MigrationContext
from alembic.operations import Operations
from sqlalchemy.orm import Session


def test_historical_decision_evidence():
    from app.invoice_grant_inventory import inventory

    revision = Path(__file__).parents[1] / "alembic/versions/b53a78f42e1d_independent_review.py"
    upgrade = run_path(str(revision))["upgrade"]
    with sa.create_engine("sqlite://").begin() as db:
        sql = db.exec_driver_sql
        sql("CREATE TABLE organizations(id TEXT)")
        sql("INSERT INTO organizations VALUES ('one')")
        sql("CREATE TABLE roles(id TEXT, organization_id TEXT, is_owner BOOLEAN)")
        sql("INSERT INTO roles VALUES ('owner','one',1), ('preparer','one',0)")
        sql("CREATE TABLE permissions(id TEXT, organization_id TEXT, key TEXT, description TEXT, created_at TEXT)")
        sql("INSERT INTO permissions VALUES ('a','one','invoice-processing:prepare','',''),"
            "('b','one','invoice-processing:verify-approval','','')")
        sql("CREATE TABLE role_permissions(role_id TEXT, permission_id TEXT)")
        sql("INSERT INTO role_permissions VALUES ('preparer','a'), ('preparer','b')")
        sql("CREATE TABLE users(id TEXT, organization_id TEXT)")
        sql("INSERT INTO users VALUES ('u','one')")
        sql("CREATE TABLE user_roles(user_id TEXT, role_id TEXT)")
        sql("INSERT INTO user_roles VALUES ('u','preparer')")
        sql("CREATE TABLE invoice_signoff_members(organization_id TEXT, user_id TEXT, signoff_role TEXT,"
            " is_active BOOLEAN, is_deleted BOOLEAN)")
        sql("CREATE TABLE invoice_idvs_approvals(organization_id TEXT, invoice_id TEXT, user_id TEXT,"
            " signoff_role TEXT, status TEXT, sort_order INTEGER)")
        sql("INSERT INTO invoice_idvs_approvals VALUES ('one','i','u','prepared','pending',1)")
        sql("CREATE TABLE audit_logs(organization_id TEXT, entity_type TEXT, entity_id TEXT, action TEXT,"
            " actor_user_id TEXT, actor_email TEXT, created_at INTEGER)")
        sql("INSERT INTO audit_logs VALUES ('one','ops_report','r','submit','u','old',2),"
            "('two','ops_report','r','submit','foreign','old',2),"
            "('one','invoice_adjustment','a','create','u','old',2),"
            "('one','cost_reconciliation','c','create','u','old',2),"
            "('one','cost_reconciliation','c','update','v','new',3)")
        sql("CREATE TABLE ops_daily_reports(id TEXT, organization_id TEXT, submitted_by TEXT,"
            " submitted_at INTEGER, approved_by TEXT, approved_at INTEGER)")
        sql("INSERT INTO ops_daily_reports VALUES ('r','one','old',1,NULL,NULL)")
        sql("CREATE TABLE ops_report_revisions AS SELECT *, id AS report_id, 1 AS captured_at FROM ops_daily_reports")
        sql("CREATE TABLE invoice_adjustments(id TEXT, organization_id TEXT)")
        sql("INSERT INTO invoice_adjustments VALUES ('a','one'), ('b','one')")
        sql("CREATE TABLE cost_reconciliations(id TEXT, organization_id TEXT, status TEXT)")
        sql("INSERT INTO cost_reconciliations VALUES ('c','one','draft')")
        sql("CREATE TABLE cost_reconciliation_events(id TEXT, organization_id TEXT, reconciliation_id TEXT,"
            " action TEXT, revision INTEGER, actor_email TEXT, acted_at INTEGER)")
        sql("INSERT INTO cost_reconciliation_events VALUES ('1','one','c','create',1,'old',1),"
            "('2','one','c','update',2,'new',2)")
        with Operations.context(MigrationContext.configure(db)):
            upgrade()
        assert sql("SELECT submitted_by_user_id FROM ops_daily_reports").scalar() == "u"
        assert sql("SELECT submitted_by_user_id FROM ops_report_revisions").scalar() is None
        assert dict(sql("SELECT id,created_by_user_id FROM invoice_adjustments").all()) == {"a":"u", "b":None}
        assert sql("SELECT created_by_user_id,prepared_by_user_id FROM cost_reconciliations").one() == ("u", "v")
        assert sql("SELECT role_id FROM role_permissions WHERE permission_id NOT IN ('a','b')").all() == [("owner",)]
        with Session(db) as session:
            records = list(inventory(session))
        assert any(r.get("role_id") == "preparer" and r["multiple_stages"] for r in records)
        assert records[-1]["currently_granted"] and not records[-1]["currently_eligible"]
