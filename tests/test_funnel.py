from __future__ import annotations

import sqlite3
import sys
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import pytest

from app import db, funnel


@pytest.fixture
def database(tmp_path: Path) -> str:
    path = str(tmp_path / "events.db")
    db.init_db(path)
    return path


def _order(path: str, **kwargs):
    return db.create_order(
        path,
        amount_cents=1990,
        payment_provider="mock",
        payload={"payer_email": "teste@example.com"},
        **kwargs,
    )


def test_events_are_unique_and_contain_no_order_data(database: str):
    fid = uuid.uuid4()
    for event in db.FUNNEL_CLIENT_EVENTS:
        assert db.record_funnel_event(database, fid, event)
        assert not db.record_funnel_event(database, str(fid).upper(), event)
    assert db.record_funnel_event(database, fid, "pix_failed")
    order = _order(database, funnel_id=fid, pix_qr_code="PIX-TESTE")
    oid = order["id"]
    assert order["funnel_id"] == str(fid)
    db.increment_download_count(database, oid)
    assert funnel.event_counts(database)["pdf_downloaded"] == 0
    with ThreadPoolExecutor(max_workers=3) as pool:
        paid = list(pool.map(lambda _: db.mark_order_approved(database, oid), range(3)))
    assert len({p["paid_at"] for p in paid}) == 1
    for _ in range(3):
        db.increment_download_count(database, oid)
    assert db.get_order_by_id(database, oid)["download_count"] == 3
    assert funnel.event_counts(database) == dict.fromkeys(db.FUNNEL_EVENTS, 1)
    with db.get_connection(database) as conn:
        rows = conn.execute("SELECT * FROM funnel_events").fetchall()
        assert set(rows[0].keys()) == {"funnel_id", "event", "created_at"}
        assert all(row["funnel_id"] == str(fid) for row in rows)
        assert all(datetime.fromisoformat(row["created_at"]).tzinfo for row in rows)


def test_only_server_can_record_paid_steps(database: str):
    for event in ("payment_approved", "pix_generated", "pdf_downloaded", "teste@example.com"):
        with pytest.raises(ValueError):
            db.record_funnel_event(database, uuid.uuid4(), event)
    for value in ("teste@example.com", str(uuid.uuid1()), "123"):
        with pytest.raises(ValueError):
            db.record_funnel_event(database, value, "form_started")
    assert not any(funnel.event_counts(database).values())


def test_order_without_browser_telemetry_and_delayed_pix(database: str):
    first = _order(database)
    other = _order(database, funnel_id="inválido")
    assert uuid.UUID(first["funnel_id"]).version == 4
    assert other["funnel_id"] != first["funnel_id"]
    assert funnel.event_counts(database)["checkout_started"] == 2
    assert funnel.event_counts(database)["pix_generated"] == 0
    for _ in range(2):
        db.update_order_payment_info(
            database, first["id"], provider_payment_id="mock", pix_qr_code="PIX",
            pix_qr_code_base64=None, pix_expires_at=None,
        )
    assert funnel.event_counts(database)["pix_generated"] == 1


def test_legacy_order_can_be_approved_after_migration(database: str):
    order = _order(database, pix_qr_code="PIX")
    with db.get_connection(database) as conn:
        conn.execute("DROP TABLE funnel_events")
        conn.execute("ALTER TABLE orders DROP COLUMN funnel_id")
    db.init_db(database)
    db.init_db(database)
    assert not any(funnel.event_counts(database).values())
    restored = db.get_order_by_token(database, order["access_token"])
    assert restored["payload"] == order["payload"]
    assert restored["status"] == "pending"
    db.mark_order_approved(database, order["id"])
    db.increment_download_count(database, order["id"])
    counts = funnel.event_counts(database)
    assert counts["payment_approved"] == counts["pdf_downloaded"] == 1
    assert counts["pix_generated"] == 0  # Não simula retroativamente etapas anteriores.


def test_events_expire_even_without_orders(database: str):
    fid = uuid.uuid4()
    db.record_funnel_event(database, fid, "form_started")
    db.record_funnel_event(database, fid, "step_1_completed")
    old = datetime.now(timezone.utc) - timedelta(days=31)
    with db.get_connection(database) as conn:
        conn.execute("UPDATE funnel_events SET created_at=? WHERE event='form_started'", (old.isoformat(),))
    assert db.purge_old_orders(database, 30) == 0
    counts = funnel.event_counts(database)
    assert counts["form_started"] == 0
    assert counts["step_1_completed"] == 1


def test_report_uses_local_calendar_day_and_hides_ids(database: str, monkeypatch, capsys):
    ids = [str(uuid.uuid4()) for _ in range(4)]
    moments = [
        "2026-12-22T02:59:59+00:00", "2026-12-22T03:00:00+00:00",
        "2026-12-23T02:59:59+00:00", "2026-12-23T03:00:00+00:00",
    ]
    with db.get_connection(database) as conn:
        conn.executemany(
            "INSERT INTO funnel_events VALUES (?, 'form_started', ?)", zip(ids, moments)
        )
    day = date(2026, 12, 22)
    assert funnel.event_counts(database, day, day)["form_started"] == 2
    with pytest.raises(ValueError):
        funnel.event_counts(database, day, day - timedelta(days=1))
    monkeypatch.setattr(sys, "argv", ["app.funnel", "--db", database, "--from", str(day), "--to", str(day)])
    funnel.main()
    out = capsys.readouterr().out
    assert "form_started 2" in " ".join(out.split())
    assert all(fid not in out for fid in ids)


def test_report_never_creates_a_database(tmp_path: Path):
    path = tmp_path / "missing.db"
    with pytest.raises(sqlite3.OperationalError):
        funnel.event_counts(str(path))
    assert not path.exists()


def test_telemetry_failure_does_not_block_payment_or_download(database: str):
    with db.get_connection(database) as conn:
        conn.execute("DROP TABLE funnel_events")
    order = _order(database, pix_qr_code="PIX")
    db.mark_order_approved(database, order["id"])
    db.increment_download_count(database, order["id"])
    updated = db.get_order_by_id(database, order["id"])
    assert updated["status"] == "approved"
    assert updated["download_count"] == 1


def test_payment_summary_is_independent_of_tag_and_download(database: str):
    order = _order(database, pix_qr_code="PIX")
    assert funnel.payment_counts(database)["approved"] == 0
    paid = db.mark_order_approved(database, order["id"])
    when = datetime.fromisoformat(paid["paid_at"]).astimezone(funnel.BRASILIA).date()
    assert funnel.payment_counts(database, when, when) == {
        "approved": 1, "tag_processed": 0, "without_download": 1,
    }
    assert funnel.payment_counts(database, when + timedelta(days=1))["approved"] == 0
    db.mark_conversion_fired(database, order["id"])
    db.increment_download_count(database, order["id"])
    assert funnel.payment_counts(database, when, when) == {
        "approved": 1, "tag_processed": 1, "without_download": 0,
    }
