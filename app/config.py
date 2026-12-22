from __future__ import annotations

import os
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from functools import lru_cache


def _parse_bool(value: str | None, default: bool = False) -> bool:
    if value is None:
        return default
    return value.strip().lower() in {"1", "true", "yes", "on"}


def _parse_price_cents() -> int:
    price_brl_raw = os.getenv("PRICE_BRL", "").strip()
    if price_brl_raw:
        try:
            dec = Decimal(price_brl_raw.replace(",", ".")).quantize(
                Decimal("0.01"), rounding=ROUND_HALF_UP
            )
            cents = int(dec * 100)
            if cents >= 100:
                return cents
        except InvalidOperation:
            pass
    try:
        cents = int(os.getenv("PRICE_CENTS", "1990"))
        return cents if cents >= 100 else 1990
    except ValueError:
        return 1990


@dataclass(frozen=True)
class Settings:
    app_name: str
    app_base_url: str
    database_path: str
    price_cents: int
    payment_mode: str
    mercadopago_access_token: str
    mercadopago_webhook_secret: str
    lgpd_retention_days: int
    rate_limit_per_minute: int
    google_ads_id: str
    google_ads_conversion_label: str
    support_email: str
    trust_proxy_headers: bool

    @property
    def brand_name(self) -> str:
        return self.app_name

    @property
    def site_url(self) -> str:
        return self.app_base_url

    @property
    def price_brl(self) -> float:
        return round(self.price_cents / 100.0, 2)

    @property
    def price_formatted(self) -> str:
        reais = self.price_cents // 100
        centavos = self.price_cents % 100
        return f"R$ {reais:,}".replace(",", ".") + f",{centavos:02d}"

    @property
    def is_mock_payment(self) -> bool:
        return self.payment_mode == "mock"


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    mp_token = (
        os.getenv("MP_ACCESS_TOKEN")
        or os.getenv("MERCADOPAGO_ACCESS_TOKEN")
        or ""
    ).strip()
    mp_secret = (
        os.getenv("MP_WEBHOOK_SECRET")
        or os.getenv("MERCADOPAGO_WEBHOOK_SECRET")
        or ""
    ).strip()

    raw_mode = os.getenv("PAYMENT_MODE", "").strip().lower()
    if raw_mode in {"mock", "mercadopago"}:
        payment_mode = raw_mode
    else:
        payment_mode = "mercadopago" if mp_token else "mock"

    price_cents = _parse_price_cents()

    retention_days = int(
        os.getenv("DATA_RETENTION_DAYS")
        or os.getenv("LGPD_RETENTION_DAYS")
        or "30"
    )
    if retention_days < 1:
        retention_days = 30

    rate_limit = int(os.getenv("RATE_LIMIT_PER_MINUTE", "40"))
    if rate_limit < 5:
        rate_limit = 40

    site_url = (
        os.getenv("SITE_URL")
        or os.getenv("APP_BASE_URL")
        or "http://localhost:8000"
    ).strip().rstrip("/")

    return Settings(
        app_name=(
            os.getenv("BRAND_NAME")
            or os.getenv("APP_NAME")
            or "LocaçãoPronta"
        ).strip() or "LocaçãoPronta",
        app_base_url=site_url,
        database_path=os.getenv("DATABASE_PATH", "./data/app.db").strip() or "./data/app.db",
        price_cents=price_cents,
        payment_mode=payment_mode,
        mercadopago_access_token=mp_token,
        mercadopago_webhook_secret=mp_secret,
        lgpd_retention_days=retention_days,
        rate_limit_per_minute=rate_limit,
        google_ads_id=(
            os.getenv("GOOGLE_ADS_TAG_ID")
            or os.getenv("GOOGLE_ADS_ID")
            or ""
        ).strip(),
        google_ads_conversion_label=os.getenv("GOOGLE_ADS_CONVERSION_LABEL", "").strip(),
        support_email=os.getenv("SUPPORT_EMAIL", "contato@seudominio.com.br").strip(),
        trust_proxy_headers=_parse_bool(os.getenv("TRUST_PROXY_HEADERS"), default=True),
    )
