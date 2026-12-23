"""Relatório local e somente leitura. Exemplo: python -m app.funnel --from 2026-12-22."""
from __future__ import annotations

import argparse
import sqlite3
from contextlib import closing
from datetime import date, datetime, time, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from app.config import get_settings
from app.db import FUNNEL_EVENTS

try:
    BRASILIA = ZoneInfo("America/Sao_Paulo")
except ZoneInfoNotFoundError:  # Imagens mínimas sem base de fusos.
    BRASILIA = timezone(timedelta(hours=-3))


def _midnight_utc(day: date) -> str:
    return datetime.combine(day, time.min, BRASILIA).astimezone(timezone.utc).isoformat()


def _date_range(start: date | None, end: date | None, field: str) -> tuple[str, list[str]]:
    if field not in ("created_at", "paid_at"):
        raise ValueError("Campo de data inválido.")
    if start and end and end < start:
        raise ValueError("A data final deve ser igual ou posterior à inicial.")
    conditions: list[str] = []
    bounds: list[str] = []
    if start:
        conditions.append(f"{field} >= ?")
        bounds.append(_midnight_utc(start))
    if end:
        conditions.append(f"{field} < ?")
        bounds.append(_midnight_utc(end + timedelta(days=1)))
    return " AND ".join(conditions) or "1", bounds


def event_counts(
    db_path: str, start: date | None = None, end: date | None = None
) -> dict[str, int]:
    """Quantidade de funis por etapa realizada no período, sem listar identificadores."""
    condition, bounds = _date_range(start, end, "created_at")
    uri = Path(db_path).resolve().as_uri() + "?mode=ro"
    with closing(sqlite3.connect(uri, uri=True)) as conn:
        rows = conn.execute(
            "SELECT event, COUNT(*) FROM funnel_events WHERE " + condition + " GROUP BY event", bounds
        )
        counts = dict(rows)
    return {event: counts.get(event, 0) for event in FUNNEL_EVENTS}


def payment_counts(
    db_path: str, start: date | None = None, end: date | None = None
) -> dict[str, int]:
    """Pedidos por data de aprovação, independentemente do callback da tag."""
    condition, bounds = _date_range(start, end, "paid_at")
    uri = Path(db_path).resolve().as_uri() + "?mode=ro"
    with closing(sqlite3.connect(uri, uri=True)) as conn:
        row = conn.execute(
            """SELECT COUNT(*), COUNT(CASE WHEN conversion_fired = 1 THEN 1 END),
                      COUNT(CASE WHEN download_count = 0 THEN 1 END)
                 FROM orders WHERE status = 'approved' AND """ + condition, bounds
        ).fetchone()
    return {"approved": row[0], "tag_processed": row[1], "without_download": row[2]}


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Conta funis distintos por evento ocorrido no período, em horário de Brasília."
    )
    parser.add_argument("--from", dest="start", type=date.fromisoformat, metavar="AAAA-MM-DD",
                        help="Primeiro dia, inclusive")
    parser.add_argument("--to", dest="end", type=date.fromisoformat, metavar="AAAA-MM-DD",
                        help="Último dia, inclusive")
    parser.add_argument("--db", default=get_settings().database_path, help="Arquivo SQLite (padrão DATABASE_PATH)")
    args = parser.parse_args()
    try:
        counts = event_counts(args.db, args.start, args.end)
        payments = payment_counts(args.db, args.start, args.end)
    except (ValueError, OverflowError, sqlite3.Error) as exc:
        parser.error(f"Não foi possível consultar o funil. Confira as datas e o banco. {exc}")
    print("Funis distintos por evento, horário de Brasília")
    print(f"De {args.start or 'início dos dados'} até {args.end or 'fim dos dados'}")
    for event, count in counts.items():
        print(f"{event:<22} {count:>8}")
    print("\nPedidos aprovados no período (situação atual)")
    print(f"Pagamentos confirmados            {payments['approved']:>6}")
    print(f"Com marca de processamento da tag {payments['tag_processed']:>6}")
    print(f"Sem download registrado           {payments['without_download']:>6}")
    print("O processamento da tag não comprova atribuição no Google Ads.")


if __name__ == "__main__":
    main()
