from __future__ import annotations

import json
import secrets
import sqlite3
import uuid
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Iterator


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _ensure_parent_dir(db_path: str) -> None:
    if db_path != ":memory:":
        Path(db_path).parent.mkdir(parents=True, exist_ok=True)


@contextmanager
def get_connection(db_path: str) -> Iterator[sqlite3.Connection]:
    _ensure_parent_dir(db_path)
    conn = sqlite3.connect(db_path, timeout=5.0)
    conn.row_factory = sqlite3.Row
    try:
        conn.execute("PRAGMA journal_mode=WAL;")
        conn.execute("PRAGMA busy_timeout=5000;")
        conn.execute("PRAGMA foreign_keys=ON;")
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def init_db(db_path: str) -> None:
    with get_connection(db_path) as conn:
        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS orders (
                id TEXT PRIMARY KEY,
                access_token TEXT UNIQUE NOT NULL,
                status TEXT NOT NULL DEFAULT 'pending',
                amount_cents INTEGER NOT NULL,
                payment_provider TEXT NOT NULL,
                provider_payment_id TEXT,
                pix_qr_code TEXT,
                pix_qr_code_base64 TEXT,
                pix_expires_at TEXT,
                payload_json TEXT NOT NULL,
                created_at TEXT NOT NULL,
                paid_at TEXT,
                last_checked_at TEXT,
                conversion_fired INTEGER NOT NULL DEFAULT 0,
                download_count INTEGER NOT NULL DEFAULT 0
            );

            CREATE INDEX IF NOT EXISTS idx_orders_token ON orders(access_token);
            CREATE INDEX IF NOT EXISTS idx_orders_provider_id ON orders(provider_payment_id);
            CREATE INDEX IF NOT EXISTS idx_orders_created_at ON orders(created_at);
            CREATE INDEX IF NOT EXISTS idx_orders_status ON orders(status);
            """
        )
        cols = {row["name"] for row in conn.execute("PRAGMA table_info(orders)").fetchall()}
        if "last_checked_at" not in cols:
            conn.execute("ALTER TABLE orders ADD COLUMN last_checked_at TEXT")
        if "conversion_fired" not in cols:
            conn.execute("ALTER TABLE orders ADD COLUMN conversion_fired INTEGER NOT NULL DEFAULT 0")


def check_db_health(db_path: str) -> bool:
    with get_connection(db_path) as conn:
        row = conn.execute("SELECT 1").fetchone()
    return row is not None and row[0] == 1


def _row_to_dict(row: sqlite3.Row | None) -> dict[str, Any] | None:
    if row is None:
        return None
    data = dict(row)
    data["payload"] = json.loads(data["payload_json"])
    return data


def create_order(
    db_path: str,
    *,
    amount_cents: int,
    payment_provider: str,
    payload: dict[str, Any],
    provider_payment_id: str | None = None,
    pix_qr_code: str | None = None,
    pix_qr_code_base64: str | None = None,
    pix_expires_at: str | None = None,
    order_id: str | None = None,
) -> dict[str, Any]:
    oid = order_id or str(uuid.uuid4())
    token = secrets.token_urlsafe(32)
    now = utc_now_iso()
    payload_json = json.dumps(payload, ensure_ascii=False, default=str)

    with get_connection(db_path) as conn:
        conn.execute(
            """
            INSERT INTO orders (
                id, access_token, status, amount_cents, payment_provider,
                provider_payment_id, pix_qr_code, pix_qr_code_base64,
                pix_expires_at, payload_json, created_at
            ) VALUES (?, ?, 'pending', ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                oid,
                token,
                amount_cents,
                payment_provider,
                provider_payment_id,
                pix_qr_code,
                pix_qr_code_base64,
                pix_expires_at,
                payload_json,
                now,
            ),
        )
        row = conn.execute("SELECT * FROM orders WHERE id = ?", (oid,)).fetchone()
    result = _row_to_dict(row)
    assert result is not None
    return result


def update_order_payment_info(
    db_path: str,
    order_id: str,
    *,
    provider_payment_id: str,
    pix_qr_code: str,
    pix_qr_code_base64: str | None,
    pix_expires_at: str | None,
) -> dict[str, Any] | None:
    with get_connection(db_path) as conn:
        conn.execute(
            """
            UPDATE orders
            SET provider_payment_id = ?,
                pix_qr_code = ?,
                pix_qr_code_base64 = ?,
                pix_expires_at = ?
            WHERE id = ?
            """,
            (provider_payment_id, pix_qr_code, pix_qr_code_base64, pix_expires_at, order_id),
        )
        row = conn.execute("SELECT * FROM orders WHERE id = ?", (order_id,)).fetchone()
    return _row_to_dict(row)


def get_order_by_token(db_path: str, access_token: str) -> dict[str, Any] | None:
    with get_connection(db_path) as conn:
        row = conn.execute(
            "SELECT * FROM orders WHERE access_token = ?", (access_token,)
        ).fetchone()
    return _row_to_dict(row)


def get_order_by_id(db_path: str, order_id: str) -> dict[str, Any] | None:
    with get_connection(db_path) as conn:
        row = conn.execute("SELECT * FROM orders WHERE id = ?", (order_id,)).fetchone()
    return _row_to_dict(row)


def get_order_by_provider_payment_id(
    db_path: str, provider_payment_id: str
) -> dict[str, Any] | None:
    with get_connection(db_path) as conn:
        row = conn.execute(
            "SELECT * FROM orders WHERE provider_payment_id = ?",
            (str(provider_payment_id),),
        ).fetchone()
    return _row_to_dict(row)


def mark_order_approved(db_path: str, order_id: str) -> dict[str, Any] | None:
    now = utc_now_iso()
    with get_connection(db_path) as conn:
        conn.execute(
            """
            UPDATE orders
            SET status = 'approved',
                paid_at = COALESCE(paid_at, ?)
            WHERE id = ? AND status != 'approved'
            """,
            (now, order_id),
        )
        row = conn.execute("SELECT * FROM orders WHERE id = ?", (order_id,)).fetchone()
    return _row_to_dict(row)


mark_order_paid = mark_order_approved


def mark_conversion_fired(db_path: str, order_id: str) -> bool:
    with get_connection(db_path) as conn:
        cursor = conn.execute(
            "UPDATE orders SET conversion_fired = 1 WHERE id = ? AND conversion_fired = 0",
            (order_id,),
        )
        return cursor.rowcount > 0


def touch_order_checked_at(db_path: str, order_id: str) -> None:
    now = utc_now_iso()
    with get_connection(db_path) as conn:
        conn.execute(
            "UPDATE orders SET last_checked_at = ? WHERE id = ?",
            (now, order_id),
        )


def increment_download_count(db_path: str, order_id: str) -> None:
    with get_connection(db_path) as conn:
        conn.execute(
            "UPDATE orders SET download_count = download_count + 1 WHERE id = ?",
            (order_id,),
        )


def purge_old_orders(db_path: str, retention_days: int) -> int:
    """
    Purga LGPD:
    - Pedidos pending/expired com mais de 48h são removidos.
    - Pedidos approved (ou demais) com mais de retention_days (padrão 30 dias) são removidos.
    """
    now = datetime.now(timezone.utc)
    cutoff_pending = (now - timedelta(hours=48)).isoformat()
    cutoff_approved = (now - timedelta(days=retention_days)).isoformat()
    with get_connection(db_path) as conn:
        c1 = conn.execute(
            "DELETE FROM orders WHERE status IN ('pending', 'expired') AND created_at < ?",
            (cutoff_pending,),
        )
        c2 = conn.execute(
            "DELETE FROM orders WHERE created_at < ?",
            (cutoff_approved,),
        )
        return c1.rowcount + c2.rowcount
