from __future__ import annotations

import base64
import hashlib
import hmac
import uuid
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Any

import httpx

from app.config import Settings

PIX_DESCRIPTION = "Pacote Contrato de Aluguel Residencial + Vistoria + Recibo"


@dataclass(frozen=True)
class PixChargeResult:
    provider: str
    provider_payment_id: str
    qr_code: str
    qr_code_base64: str
    expires_at: str


def _build_mock_qr_svg_base64(seed_text: str) -> str:
    """Gera um QR visual determinístico em SVG (data URI base64) apenas para modo mock."""
    digest = hashlib.sha256(seed_text.encode("utf-8")).digest()
    grid_size = 21
    cell = 10
    margin = 20
    size = grid_size * cell + margin * 2

    rects: list[str] = [
        f'<rect width="{size}" height="{size}" fill="#ffffff"/>',
    ]

    def draw_finder(ox: int, oy: int) -> None:
        x = margin + ox * cell
        y = margin + oy * cell
        rects.append(f'<rect x="{x}" y="{y}" width="{7 * cell}" height="{7 * cell}" fill="#0f172a"/>')
        rects.append(f'<rect x="{x + cell}" y="{y + cell}" width="{5 * cell}" height="{5 * cell}" fill="#ffffff"/>')
        rects.append(f'<rect x="{x + 2 * cell}" y="{y + 2 * cell}" width="{3 * cell}" height="{3 * cell}" fill="#0f172a"/>')

    draw_finder(0, 0)
    draw_finder(grid_size - 7, 0)
    draw_finder(0, grid_size - 7)

    bit_index = 0
    for row in range(grid_size):
        for col in range(grid_size):
            in_tl = row < 8 and col < 8
            in_tr = row < 8 and col >= grid_size - 8
            in_bl = row >= grid_size - 8 and col < 8
            if in_tl or in_tr or in_bl:
                continue
            byte_val = digest[(bit_index // 8) % len(digest)]
            bit = (byte_val >> (bit_index % 8)) & 1
            bit_index += 1
            if bit:
                x = margin + col * cell
                y = margin + row * cell
                rects.append(f'<rect x="{x}" y="{y}" width="{cell}" height="{cell}" fill="#0f172a"/>')

    svg = (
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {size} {size}" '
        f'width="{size}" height="{size}" role="img" aria-label="QR Code Pix de teste">'
        + "".join(rects)
        + "</svg>"
    )
    encoded = base64.b64encode(svg.encode("utf-8")).decode("ascii")
    return f"data:image/svg+xml;base64,{encoded}"


def _build_mock_pix_payload(order_id: str, amount_cents: int) -> str:
    amount_str = f"{amount_cents / 100:.2f}"
    short_ref = order_id.replace("-", "")[:16].upper()
    return (
        f"00020126580014br.gov.bcb.pix0136mock-{short_ref}"
        f"5204000053039865405{amount_str}5802BR5913LOCACAOPRONTA"
        f"6009SAO PAULO62200516{short_ref}6304MOCK"
    )


async def create_pix_payment(
    settings: Settings,
    *,
    order_id: str,
    payer_email: str = "",
) -> PixChargeResult:
    """
    Cria cobrança Pix usando SEMPRE o preço configurado no servidor (settings.price_brl).
    Nunca aceita valor vindo do frontend.
    """
    expires_dt = datetime.now(timezone.utc) + timedelta(minutes=60)
    expires_iso = expires_dt.strftime("%Y-%m-%dT%H:%M:%S.000+00:00")

    if settings.is_mock_payment:
        qr_code = _build_mock_pix_payload(order_id, settings.price_cents)
        return PixChargeResult(
            provider="mock",
            provider_payment_id=f"mock_{order_id[:12]}",
            qr_code=qr_code,
            qr_code_base64=_build_mock_qr_svg_base64(qr_code),
            expires_at=expires_iso,
        )

    if not settings.mercadopago_access_token:
        raise RuntimeError("MP_ACCESS_TOKEN não configurado.")

    email_to_use = payer_email or f"pedido+{order_id[:8]}@pagador.invalid"
    payload: dict[str, Any] = {
        "transaction_amount": settings.price_brl,
        "description": PIX_DESCRIPTION,
        "payment_method_id": "pix",
        "external_reference": order_id,
        "date_of_expiration": expires_iso,
        "payer": {
            "email": email_to_use,
        },
    }
    if settings.site_url.startswith("https://"):
        payload["notification_url"] = f"{settings.site_url}/api/webhooks/mercadopago"

    headers = {
        "Authorization": f"Bearer {settings.mercadopago_access_token}",
        "Content-Type": "application/json",
        "X-Idempotency-Key": str(uuid.uuid4()),
    }

    async with httpx.AsyncClient(timeout=15.0) as client:
        resp = await client.post(
            "https://api.mercadopago.com/v1/payments",
            json=payload,
            headers=headers,
        )
        resp.raise_for_status()
        data = resp.json()

    tx_data = data.get("point_of_interaction", {}).get("transaction_data", {})
    qr_code = tx_data.get("qr_code", "")
    qr_b64_raw = tx_data.get("qr_code_base64", "")
    qr_b64 = f"data:image/png;base64,{qr_b64_raw}" if qr_b64_raw else ""

    if not qr_code:
        raise RuntimeError("Mercado Pago não retornou código Pix válido.")

    return PixChargeResult(
        provider="mercadopago",
        provider_payment_id=str(data["id"]),
        qr_code=qr_code,
        qr_code_base64=qr_b64,
        expires_at=data.get("date_of_expiration") or expires_iso,
    )


async def fetch_mercadopago_payment(settings: Settings, payment_id: str) -> dict[str, Any]:
    if not settings.mercadopago_access_token:
        raise RuntimeError("MP_ACCESS_TOKEN não configurado.")

    headers = {
        "Authorization": f"Bearer {settings.mercadopago_access_token}",
    }
    async with httpx.AsyncClient(timeout=15.0) as client:
        resp = await client.get(
            f"https://api.mercadopago.com/v1/payments/{payment_id}",
            headers=headers,
        )
        resp.raise_for_status()
        return resp.json()


def is_valid_mp_approval(
    mp_payment: dict[str, Any],
    *,
    order_id: str,
    expected_price_brl: float,
) -> bool:
    """Valida prova ativa da API do Mercado Pago: status, external_reference e valor exato."""
    if mp_payment.get("status") != "approved":
        return False
    if str(mp_payment.get("external_reference") or "") != str(order_id):
        return False
    try:
        paid_amount = float(mp_payment.get("transaction_amount", 0))
    except (TypeError, ValueError):
        return False
    return abs(paid_amount - expected_price_brl) < 0.01


def verify_mercadopago_signature(
    *,
    secret: str,
    x_signature: str | None,
    x_request_id: str | None,
    data_id: str | None,
) -> bool:
    """
    Valida assinatura HMAC-SHA256 do header x-signature do Mercado Pago.
    Formato x-signature: "ts=1704908010,v1=618c85345248dd82..."
    Manifesto: "id:{data_id};request-id:{x_request_id};ts:{ts};" omitindo pares ausentes.
    """
    if not secret or not x_signature:
        return False

    parts: dict[str, str] = {}
    for item in x_signature.split(","):
        if "=" in item:
            k, v = item.split("=", 1)
            parts[k.strip().lower()] = v.strip()

    ts = parts.get("ts")
    v1 = parts.get("v1")
    if not v1:
        return False

    manifest_parts: list[str] = []
    if data_id:
        manifest_parts.append(f"id:{data_id.lower()};")
    if x_request_id:
        manifest_parts.append(f"request-id:{x_request_id};")
    if ts:
        manifest_parts.append(f"ts:{ts};")

    if not manifest_parts:
        return False

    manifest = "".join(manifest_parts)
    expected = hmac.new(
        secret.encode("utf-8"),
        manifest.encode("utf-8"),
        hashlib.sha256,
    ).hexdigest()
    return hmac.compare_digest(expected, v1.lower())
