"""Recuperação do último pedido neste navegador. Nenhum dado do contrato na resposta."""
from datetime import datetime, timezone
from decimal import Decimal
from typing import Any

from fastapi import Request, Response
from fastapi.responses import JSONResponse

from app import db
from app.config import Settings
from app.validators import format_brl

COOKIE_NAME = "lp_last_order"
COOKIE_PATH = "/api"
RECOVERY_SECONDS = 48 * 60 * 60


def recovery_order(request: Request, settings: Settings) -> dict[str, Any] | None:
    token = request.cookies.get(COOKIE_NAME)
    if not token or len(token) > 128:
        return None
    return db.get_order_by_token(settings.database_path, token)


def forget_recovery(response: Response) -> None:
    response.delete_cookie(COOKIE_NAME, path=COOKIE_PATH, httponly=True, samesite="strict")


def display_status(order: dict[str, Any]) -> str:
    # A expiração só desativa o QR. Uma confirmação tardia continua válida.
    if order["status"] == "pending" and order.get("pix_expires_at"):
        try:
            expires = datetime.fromisoformat(order["pix_expires_at"])
            if expires <= datetime.now(timezone.utc):
                return "expired"
        except (TypeError, ValueError):
            pass
    return order["status"]


def checkout_response(
    order: dict[str, Any], settings: Settings, *, remember: bool = False, created: bool = False
) -> JSONResponse:
    token = order["access_token"]
    status = display_status(order)
    amount = Decimal(order["amount_cents"]) / Decimal(100)
    data = {
        "token": token,
        "order_id": order["id"],
        "order_url": f"/pedido/{token}",
        "status": status,
        "qr_code": order["pix_qr_code"] if status == "pending" else None,
        "qr_code_base64": order["pix_qr_code_base64"] if status == "pending" else None,
        "expires_at": order["pix_expires_at"],
        "amount_brl": float(amount),
        "amount_formatted": format_brl(amount),
        "payment_mode": order["payment_provider"],
    }
    if status == "approved" and not order["conversion_fired"] and settings.google_ads_send_to:
        data["conversion"] = {
            "sendTo": settings.google_ads_send_to,
            "transactionId": order["provider_payment_id"] or order["id"],
            "value": float(amount),
        }
    response = JSONResponse(content=data, status_code=201 if created else 200)
    if remember:
        response.set_cookie(
            COOKIE_NAME, token, max_age=RECOVERY_SECONDS, path=COOKIE_PATH,
            secure=settings.site_url.startswith("https://") or not settings.is_mock_payment,
            httponly=True, samesite="strict",
        )
    return response
