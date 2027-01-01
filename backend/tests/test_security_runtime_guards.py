"""Runtime invariants that must hold even when Python assertions are disabled."""
from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from fastapi import HTTPException
from pydantic import ValidationError
from sqlalchemy.exc import OperationalError

from app.core.config import Settings


def test_local_signing_key_is_ephemeral_and_configured_key_is_preserved():
    local = dict(environment="development", database_url="sqlite://", secret_key="")
    first = Settings(**local).secret_key
    assert len(first) >= 32
    assert first != Settings(**local).secret_key
    assert Settings(**{**local, "secret_key": first}).secret_key == first


@pytest.mark.parametrize("environment", ["staging", "production"])
def test_hosted_settings_never_use_local_signing_fallback(environment):
    with pytest.raises(ValidationError, match="SECRET_KEY"):
        Settings(environment=environment, database_url="sqlite://", secret_key="",
                 secure_cookies=True, cors_origins="https://app.example.com")


def test_mismatched_tool_arguments_stop_before_data_access():
    from app.services.ai import tools

    context = Mock()
    with pytest.raises(TypeError, match="arguments"):
        tools._daily_cost_summary(context, tools.InvoiceSearchArgs(query="example"))
    context.db.scalar.assert_not_called()


@pytest.mark.parametrize("missing", [False, True])
def test_correction_cannot_be_verified_without_locked_predecessor(monkeypatch, missing):
    from app.services import drilling_meterage as meterage

    monkeypatch.setattr(meterage, "require_enhanced_writes", lambda *_: None)
    pending = SimpleNamespace(verification_state="pending", supersedes_id="original")
    db = Mock()
    db.scalar.side_effect = [pending, None if missing else OperationalError("lock", {}, OSError())]
    with pytest.raises(HTTPException if missing else OperationalError) as exc:
        meterage.set_interval_verification(
            db, "workspace", SimpleNamespace(id="well"), "replacement",
            state="verified", reason="Log checked", actor=Mock(),
        )
    if missing:
        assert exc.value.status_code == 409
    assert pending.verification_state == "pending"
    db.commit.assert_not_called()


def test_study_pdf_worker_handles_a_closed_error_channel(monkeypatch, caplog):
    import logging
    resource = pytest.importorskip("resource")

    from app.core import study_pdf

    # The worker normally runs in its own child. Never change pytest's limits.
    monkeypatch.setattr(resource, "setrlimit", Mock())
    monkeypatch.setattr("pypdf.PdfReader", Mock(side_effect=RuntimeError("private content")))
    sender = Mock()
    sender.send.side_effect = BrokenPipeError()
    with caplog.at_level(logging.DEBUG, logger=study_pdf.__name__):
        study_pdf._worker(b"%PDF-", sender)
    sender.close.assert_called_once()
    assert "result channel closed" in caplog.text
    assert "private content" not in caplog.text
