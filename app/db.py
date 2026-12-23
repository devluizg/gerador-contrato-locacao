from __future__ import annotations

import json
import logging
import secrets
import sqlite3
import uuid
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Iterator


logger = logging.getLogger(__name__)

_CLIENT_STEPS = (
    "form_started", "step_1_completed", "step_2_completed",
    "step_3_completed", "checkout_started",
)
FUNNEL_CLIENT_EVENTS = frozenset(_CLIENT_STEPS)
FUNNEL_EVENTS = (
    *_CLIENT_STEPS, "pix_generated", "payment_approved", "pdf_downloaded", "pix_failed",
)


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
                download_count INTEGER NOT NULL DEFAULT 0,
                funnel_id TEXT
            );

            CREATE INDEX IF NOT EXISTS idx_orders_token ON orders(access_token);
            CREATE INDEX IF NOT EXISTS idx_orders_provider_id ON orders(provider_payment_id);
            CREATE INDEX IF NOT EXISTS idx_orders_created_at ON orders(created_at);
            CREATE INDEX IF NOT EXISTS idx_orders_status ON orders(status);

            CREATE TABLE IF NOT EXISTS funnel_events (
                funnel_id TEXT NOT NULL,
                event TEXT NOT NULL,
                created_at TEXT NOT NULL,
                PRIMARY KEY (funnel_id, event)
            ) WITHOUT ROWID;
            CREATE INDEX IF NOT EXISTS idx_funnel_created_at ON funnel_events(created_at);
            """
        )
        conn.execute("BEGIN IMMEDIATE")
        cols = {row["name"] for row in conn.execute("PRAGMA table_info(orders)").fetchall()}
        if "last_checked_at" not in cols:
            conn.execute("ALTER TABLE orders ADD COLUMN last_checked_at TEXT")
        if "conversion_fired" not in cols:
            conn.execute("ALTER TABLE orders ADD COLUMN conversion_fired INTEGER NOT NULL DEFAULT 0")
        if "funnel_id" not in cols:
            conn.execute("ALTER TABLE orders ADD COLUMN funnel_id TEXT")


def _funnel_uuid(value: str | uuid.UUID) -> str:
    parsed = uuid.UUID(str(value))
    if parsed.version != 4:
        raise ValueError("O identificador do funil deve ser um UUIDv4.")
    return str(parsed)


def _insert_event(conn: sqlite3.Connection, funnel_id: str, event: str) -> bool:
    # A chave composta preserva a primeira ocorrência, inclusive sob requisições simultâneas.
    try:
        cursor = conn.execute(
            """
            INSERT INTO funnel_events (funnel_id, event, created_at) VALUES (?, ?, ?)
            ON CONFLICT (funnel_id, event) DO NOTHING
            """,
            (funnel_id, event, utc_now_iso()),
        )
        return cursor.rowcount > 0
    except sqlite3.Error:
        # Uma falha isolada na telemetria não deve bloquear a entrega de um pedido.
        # Se o SQLite desfez a transação inteira, a operação do pedido também falhou.
        if not conn.in_transaction:
            raise
        logger.warning("Registro de evento do funil indisponível: %s", event)
        return False


def record_funnel_event(db_path: str, funnel_id: str | uuid.UUID, event: str) -> bool:
    """Registra etapas anteriores à cobrança. O servidor registra compras junto ao pedido."""
    if event not in FUNNEL_CLIENT_EVENTS and event != "pix_failed":
        raise ValueError("Evento inválido para registro avulso.")
    fid = _funnel_uuid(funnel_id)
    with get_connection(db_path) as conn:
        return _insert_event(conn, fid, event)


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
    funnel_id: str | uuid.UUID | None = None,
) -> dict[str, Any]:
    oid = order_id or str(uuid.uuid4())
    try:
        fid = _funnel_uuid(funnel_id) if funnel_id is not None else str(uuid.uuid4())
    except ValueError:
        fid = str(uuid.uuid4())
    token = secrets.token_urlsafe(32)
    now = utc_now_iso()
    payload_json = json.dumps(payload, ensure_ascii=False, default=str)

    with get_connection(db_path) as conn:
        conn.execute(
            """
            INSERT INTO orders (
                id, access_token, status, amount_cents, payment_provider,
                provider_payment_id, pix_qr_code, pix_qr_code_base64,
                pix_expires_at, payload_json, created_at, funnel_id
            ) VALUES (?, ?, 'pending', ?, ?, ?, ?, ?, ?, ?, ?, ?)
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
                fid,
            ),
        )
        _insert_event(conn, fid, "checkout_started")
        if pix_qr_code:
            _insert_event(conn, fid, "pix_generated")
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
                pix_expires_at = ?,
                funnel_id = COALESCE(funnel_id, ?)
            WHERE id = ?
            """,
            (provider_payment_id, pix_qr_code, pix_qr_code_base64, pix_expires_at, str(uuid.uuid4()), order_id),
        )
        row = conn.execute("SELECT * FROM orders WHERE id = ?", (order_id,)).fetchone()
        if row and pix_qr_code:
            _insert_event(conn, row["funnel_id"], "pix_generated")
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
        cursor = conn.execute(
            """
            UPDATE orders
            SET status = 'approved',
                paid_at = COALESCE(paid_at, ?),
                funnel_id = COALESCE(funnel_id, ?)
            WHERE id = ? AND status != 'approved'
            """,
            (now, str(uuid.uuid4()), order_id),
        )
        row = conn.execute("SELECT * FROM orders WHERE id = ?", (order_id,)).fetchone()
        if cursor.rowcount and row:
            _insert_event(conn, row["funnel_id"], "payment_approved")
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
        cursor = conn.execute(
            """
            UPDATE orders SET download_count = download_count + 1,
                              funnel_id = COALESCE(funnel_id, ?)
            WHERE id = ? AND status = 'approved'
            """,
            (str(uuid.uuid4()), order_id),
        )
        if cursor.rowcount:
            row = conn.execute(
                "SELECT funnel_id, download_count FROM orders WHERE id = ?", (order_id,)
            ).fetchone()
            if row["download_count"] == 1:
                _insert_event(conn, row["funnel_id"], "pdf_downloaded")


def purge_old_orders(db_path: str, retention_days: int) -> int:
    """
    Purga LGPD:
    - Pedidos pending/expired com mais de 48h são removidos.
    - Os demais pedidos e os eventos do funil expiram após retention_days (padrão 30 dias).
    """
    now = datetime.now(timezone.utc)
    cutoff_pending = (now - timedelta(hours=48)).isoformat()
    cutoff_approved = (now - timedelta(days=retention_days)).isoformat()
    with get_connection(db_path) as conn:
        conn.execute("DELETE FROM funnel_events WHERE created_at < ?", (cutoff_approved,))
        c1 = conn.execute(
            "DELETE FROM orders WHERE status IN ('pending', 'expired') AND created_at < ?",
            (cutoff_pending,),
        )
        c2 = conn.execute(
            "DELETE FROM orders WHERE created_at < ?",
            (cutoff_approved,),
        )
        return c1.rowcount + c2.rowcount
