from __future__ import annotations

import asyncio
import logging
import time
import uuid
from collections import defaultdict, deque
from contextlib import asynccontextmanager, suppress
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any

from fastapi import FastAPI, HTTPException, Request, Response
from fastapi.responses import HTMLResponse, JSONResponse, PlainTextResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates

from app import db
from app.checkout import checkout_response, display_status, forget_recovery, recovery_order
from app.config import Settings, get_settings
from app.payments import (
    create_pix_payment,
    fetch_mercadopago_payment,
    is_valid_mp_approval,
    verify_mercadopago_signature,
)
from app.pdf_service import DOC_TYPE_TEMPLATES, render_pdf
from app.schemas import ContractRequest, FunnelEvent, PreviewRequest
from app.validators import (
    add_months,
    format_brl,
    format_date_br,
    int_to_words_pt,
    valor_por_extenso_brl,
)

logger = logging.getLogger("locacaopronta")
logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")

BASE_DIR = Path(__file__).resolve().parent
TEMPLATES_DIR = BASE_DIR / "templates"
STATIC_DIR = BASE_DIR / "static"


class SlidingWindowRateLimiter:
    """Rate limiter leve em memória por IP (sliding window de 60s)."""

    def __init__(self) -> None:
        self._hits: dict[str, deque[float]] = defaultdict(deque)

    def check(self, key: str, limit: int, window_seconds: float = 60.0) -> bool:
        now = time.monotonic()
        bucket = self._hits[key]
        cutoff = now - window_seconds
        while bucket and bucket[0] < cutoff:
            bucket.popleft()
        if len(bucket) >= limit:
            return False
        bucket.append(now)
        return True

    def reset(self) -> None:
        self._hits.clear()


rate_limiter = SlidingWindowRateLimiter()


def _client_ip(request: Request, settings: Settings) -> str:
    if settings.trust_proxy_headers:
        xff = request.headers.get("x-forwarded-for", "")
        if xff:
            return xff.split(",")[0].strip()
    return request.client.host if request.client else "unknown"


def _enforce_rate_limit(request: Request, settings: Settings, bucket: str, limit: int) -> None:
    ip = _client_ip(request, settings)
    if not rate_limiter.check(f"{bucket}:{ip}", limit):
        raise HTTPException(
            status_code=429,
            detail="Muitas requisições em pouco tempo. Aguarde alguns segundos e tente novamente.",
        )


def _parse_money_loose(raw: str) -> Decimal:
    cleaned = (raw or "").replace("R$", "").replace(" ", "").strip()
    if not cleaned:
        return Decimal("0")
    if "," in cleaned and "." in cleaned:
        cleaned = cleaned.replace(".", "").replace(",", ".")
    elif "," in cleaned:
        cleaned = cleaned.replace(",", ".")
    try:
        val = Decimal(cleaned)
        return val if val >= 0 else Decimal("0")
    except InvalidOperation:
        return Decimal("0")


def _parse_date_loose(raw: str) -> date:
    if raw:
        try:
            return date.fromisoformat(raw[:10])
        except ValueError:
            pass
    return date.today()


async def _daily_lgpd_purge_loop() -> None:
    while True:
        await asyncio.sleep(86400)
        try:
            settings = get_settings()
            purged = db.purge_old_orders(settings.database_path, settings.lgpd_retention_days)
            if purged:
                logger.info("Purga diária LGPD concluída: %d registros removidos.", purged)
        except Exception:
            logger.warning("Falha na purga diária LGPD.")


def create_app() -> FastAPI:
    @asynccontextmanager
    async def lifespan(_app: FastAPI):
        settings = get_settings()
        db.init_db(settings.database_path)
        purged = db.purge_old_orders(settings.database_path, settings.lgpd_retention_days)
        if purged:
            logger.info("Purga LGPD na inicialização: %d registros removidos.", purged)
        purge_task = asyncio.create_task(_daily_lgpd_purge_loop())
        try:
            yield
        finally:
            purge_task.cancel()
            with suppress(asyncio.CancelledError):
                await purge_task

    app = FastAPI(
        title="Gerador de Contrato de Locação Residencial",
        docs_url=None,
        redoc_url=None,
        openapi_url=None,
        lifespan=lifespan,
    )

    app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")
    templates = Jinja2Templates(directory=str(TEMPLATES_DIR))
    templates.env.autoescape = True

    @app.middleware("http")
    async def security_headers_middleware(request: Request, call_next):
        response: Response = await call_next(request)
        settings = get_settings()

        script_src = "'self'"
        connect_src = "'self' https://viacep.com.br"
        img_src = "'self' data:"
        frame_src = "'none'"
        if settings.google_ads_id:
            script_src += (
                " 'unsafe-inline'"
                " https://www.googletagmanager.com"
                " https://www.googleadservices.com"
                " https://googleads.g.doubleclick.net"
                " https://www.google.com"
                " https://www.google.com.br"
            )
            connect_src += (
                " https://www.google-analytics.com"
                " https://www.googleadservices.com"
                " https://www.googletagmanager.com"
                " https://googleads.g.doubleclick.net"
                " https://pagead2.googlesyndication.com"
                " https://ad.doubleclick.net"
                " https://www.google.com"
                " https://www.google.com.br"
            )
            img_src += (
                " https://www.google.com"
                " https://google.com"
                " https://www.google.com.br"
                " https://google.com.br"
                " https://www.googletagmanager.com"
                " https://googleads.g.doubleclick.net"
                " https://pagead2.googlesyndication.com"
                " https://ad.doubleclick.net"
            )
            frame_src = "https://www.googletagmanager.com https://bid.g.doubleclick.net"

        csp = (
            f"default-src 'self'; "
            f"script-src {script_src}; "
            f"script-src-elem {script_src}; "
            f"style-src 'self' 'unsafe-inline'; "
            f"img-src {img_src}; "
            f"font-src 'self' data:; "
            f"connect-src {connect_src}; "
            f"frame-src {frame_src}; "
            f"frame-ancestors 'none'; "
            f"base-uri 'self'; "
            f"form-action 'self';"
        )

        response.headers["Content-Security-Policy"] = csp
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Referrer-Policy"] = (
            "no-referrer" if request.url.path.startswith("/pedido/") else "strict-origin-when-cross-origin"
        )
        response.headers["Permissions-Policy"] = "camera=(), microphone=(), geolocation=()"

        if request.url.path.startswith("/api/") or request.url.path.startswith("/pedido/"):
            response.headers["Cache-Control"] = "private, no-store"
            response.headers["Pragma"] = "no-cache"

        return response

    @app.get("/health")
    async def health() -> JSONResponse:
        settings = get_settings()
        try:
            ok = db.check_db_health(settings.database_path)
            if not ok:
                return JSONResponse(status_code=503, content={"status": "error"})
        except Exception:
            return JSONResponse(status_code=503, content={"status": "error"})
        return JSONResponse(status_code=200, content={"status": "ok"})

    @app.get("/robots.txt", response_class=PlainTextResponse)
    async def robots_txt() -> PlainTextResponse:
        settings = get_settings()
        content = (
            "User-agent: *\n"
            "Allow: /\n"
            "Disallow: /pedido/\n"
            "Disallow: /api/\n"
            f"Sitemap: {settings.site_url}/sitemap.xml\n"
        )
        return PlainTextResponse(content=content)

    @app.get("/sitemap.xml")
    async def sitemap_xml() -> Response:
        settings = get_settings()
        base = settings.site_url
        xml = (
            '<?xml version="1.0" encoding="UTF-8"?>\n'
            '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n'
            f"  <url><loc>{base}/</loc><priority>1.0</priority></url>\n"
            f"  <url><loc>{base}/termos</loc><priority>0.3</priority></url>\n"
            f"  <url><loc>{base}/privacidade</loc><priority>0.3</priority></url>\n"
            "</urlset>\n"
        )
        return Response(content=xml, media_type="application/xml")

    @app.get("/", response_class=HTMLResponse)
    async def index(request: Request) -> HTMLResponse:
        settings = get_settings()
        return templates.TemplateResponse(
            request=request,
            name="index.html",
            context={
                "settings": settings,
                "today_iso": date.today().isoformat(),
            },
        )

    @app.get("/termos", response_class=HTMLResponse)
    async def legal_terms(request: Request) -> HTMLResponse:
        settings = get_settings()
        return templates.TemplateResponse(
            request=request,
            name="legal_terms.html",
            context={"settings": settings},
        )

    @app.get("/privacidade", response_class=HTMLResponse)
    async def legal_privacy(request: Request) -> HTMLResponse:
        settings = get_settings()
        return templates.TemplateResponse(
            request=request,
            name="legal_privacy.html",
            context={"settings": settings},
        )

    @app.get("/pedido/{token}", response_class=HTMLResponse)
    async def order_page(request: Request, token: str) -> HTMLResponse:
        settings = get_settings()
        order = db.get_order_by_token(settings.database_path, token)
        if not order:
            raise HTTPException(status_code=404, detail="Pedido não encontrado ou expirado.")

        order["status"] = display_status(order)
        payload = order["payload"]
        return templates.TemplateResponse(
            request=request,
            name="order.html",
            context={
                "settings": settings,
                "order": order,
                "locador_nome": payload.get("locador", {}).get("nome", ""),
                "locatario_nome": payload.get("locatario", {}).get("nome", ""),
                "imovel_cidade": payload.get("imovel", {}).get("cidade", ""),
                "imovel_uf": payload.get("imovel", {}).get("uf", ""),
                "amount_formatted": format_brl(Decimal(order["amount_cents"]) / Decimal("100")),
            },
        )

    @app.post("/api/preview", response_class=HTMLResponse)
    async def preview_contract(request: Request, body: PreviewRequest) -> HTMLResponse:
        settings = get_settings()
        _enforce_rate_limit(request, settings, bucket="preview", limit=30)

        aluguel = _parse_money_loose(body.valor_aluguel)
        condominio = _parse_money_loose(body.valor_condominio)
        iptu = _parse_money_loose(body.valor_iptu)
        data_inicio = _parse_date_loose(body.data_inicio)
        prazo = max(1, min(120, body.prazo_meses or 30))
        data_fim = add_months(data_inicio, prazo) - timedelta(days=1)

        endereco_partes = []
        if body.imovel_logradouro:
            num = f", nº {body.imovel_numero}" if body.imovel_numero else ""
            comp = f", {body.imovel_complemento}" if body.imovel_complemento else ""
            endereco_partes.append(f"{body.imovel_logradouro}{num}{comp}")
        if body.imovel_bairro:
            endereco_partes.append(f"Bairro {body.imovel_bairro}")
        if body.imovel_cidade:
            uf = f"/{body.imovel_uf.upper()}" if body.imovel_uf else ""
            endereco_partes.append(f"{body.imovel_cidade}{uf}")
        if body.imovel_cep:
            endereco_partes.append(f"CEP {body.imovel_cep}")

        context = {
            "p": body,
            "imovel_endereco": ", ".join(endereco_partes) or "[Endereço completo do imóvel]",
            "aluguel_brl": format_brl(aluguel) if aluguel > 0 else "R$ [valor]",
            "aluguel_extenso": valor_por_extenso_brl(aluguel) if aluguel > 0 else "valor por extenso",
            "condominio_brl": format_brl(condominio) if condominio > 0 else "",
            "iptu_brl": format_brl(iptu) if iptu > 0 else "",
            "data_inicio_br": format_date_br(data_inicio),
            "data_fim_br": format_date_br(data_fim),
            "prazo_meses": prazo,
            "prazo_meses_extenso": int_to_words_pt(prazo),
            "iptu_responsavel_upper": "LOCATÁRIO(A)" if body.iptu_responsavel == "Locatário" else "LOCADOR(A)",
            "dia_vencimento": max(1, min(31, body.dia_vencimento or 10)),
            "price_formatted": settings.price_formatted,
        }
        return templates.TemplateResponse(
            request=request,
            name="partials/preview.html",
            context=context,
        )

    @app.post("/api/funnel/events", status_code=204)
    async def funnel_event(request: Request, body: FunnelEvent) -> Response:
        settings = get_settings()
        _enforce_rate_limit(request, settings, bucket="funnel", limit=60)
        db.record_funnel_event(settings.database_path, str(body.funnel_id), body.event)
        return Response(status_code=204)

    @app.get("/api/recovery")
    async def recover_last_order(request: Request) -> Response:
        settings = get_settings()
        _enforce_rate_limit(request, settings, bucket="recovery", limit=30)
        order = recovery_order(request, settings)
        if not order:
            return Response(status_code=204)
        return checkout_response(order, settings)

    @app.delete("/api/recovery")
    async def forget_last_order() -> Response:
        response = Response(status_code=204)
        forget_recovery(response)
        return response

    @app.post("/api/orders")
    async def create_order_endpoint(request: Request, body: ContractRequest) -> JSONResponse:
        settings = get_settings()
        _enforce_rate_limit(request, settings, bucket="orders", limit=10)

        payload = body.model_dump(mode="json")
        previous = recovery_order(request, settings)
        if previous and previous["payload"] == payload:
            # Reenvio, inclusive depois de recarregar: nunca cobrar de novo por um PDF já pago.
            if display_status(previous) in ("approved", "pending"):
                return checkout_response(previous, settings)

        # Este identificador serve exclusivamente para medir o funil, nunca para abrir um pedido.
        try:
            funnel_id = uuid.UUID(request.headers.get("x-funnel-id", ""))
            if funnel_id.version != 4:
                raise ValueError
        except ValueError:
            funnel_id = uuid.uuid4()
        order_id = str(uuid.uuid4())
        try:
            charge = await create_pix_payment(
                settings,
                order_id=order_id,
                payer_email=body.payer_email,
            )
        except Exception as exc:
            logger.error("Erro ao gerar cobrança Pix para pedido %s", order_id[:8])
            with suppress(Exception):
                db.record_funnel_event(settings.database_path, str(funnel_id), "checkout_started")
                db.record_funnel_event(settings.database_path, str(funnel_id), "pix_failed")
            raise HTTPException(
                status_code=502,
                detail="O serviço de pagamentos Pix oscilou temporariamente. Tente novamente em instantes.",
            ) from exc

        order = db.create_order(
            settings.database_path,
            order_id=order_id,
            amount_cents=settings.price_cents,
            payment_provider=charge.provider,
            payload=payload,
            funnel_id=str(funnel_id),
            provider_payment_id=charge.provider_payment_id,
            pix_qr_code=charge.qr_code,
            pix_qr_code_base64=charge.qr_code_base64,
            pix_expires_at=charge.expires_at,
        )

        return checkout_response(order, settings, remember=True, created=True)

    @app.get("/api/orders/{token}/status")
    async def order_status_endpoint(request: Request, token: str) -> dict[str, Any]:
        settings = get_settings()
        _enforce_rate_limit(request, settings, bucket="status", limit=60)

        order = db.get_order_by_token(settings.database_path, token)
        if not order:
            raise HTTPException(status_code=404, detail="Pedido não encontrado.")

        if (
            order["status"] == "pending"
            and order["payment_provider"] == "mercadopago"
            and order.get("provider_payment_id")
            and not settings.is_mock_payment
        ):
            can_check = True
            last_checked = order.get("last_checked_at")
            if last_checked:
                try:
                    elapsed = (
                        datetime.now(timezone.utc) - datetime.fromisoformat(last_checked)
                    ).total_seconds()
                    can_check = elapsed >= 5.0
                except ValueError:
                    can_check = True

            if can_check:
                db.touch_order_checked_at(settings.database_path, order["id"])
                try:
                    mp_payment = await fetch_mercadopago_payment(
                        settings, order["provider_payment_id"]
                    )
                    expected_price = round(order["amount_cents"] / 100.0, 2)
                    if is_valid_mp_approval(
                        mp_payment,
                        order_id=order["id"],
                        expected_price_brl=expected_price,
                    ):
                        updated = db.mark_order_approved(settings.database_path, order["id"])
                        if updated:
                            order = updated
                except Exception:
                    logger.warning(
                        "Falha ao consultar status no Mercado Pago para pedido %s", order["id"][:8]
                    )

        download_urls = {}
        if order["status"] == "approved":
            download_urls = {
                doc_key: f"/api/orders/{token}/pdf/{doc_key}"
                for doc_key in DOC_TYPE_TEMPLATES
            }

        return {
            "status": display_status(order),
            "paid_at": order["paid_at"],
            "expires_at": order["pix_expires_at"],
            "order_url": f"/pedido/{token}",
            "download_urls": download_urls,
        }

    @app.post("/api/orders/{token}/conversion-tracked")
    async def mark_conversion_tracked_endpoint(token: str) -> dict[str, Any]:
        settings = get_settings()
        order = db.get_order_by_token(settings.database_path, token)
        if not order:
            raise HTTPException(status_code=404, detail="Pedido não encontrado.")
        if order["status"] != "approved":
            raise HTTPException(status_code=403, detail="Pedido ainda não aprovado.")
        changed = db.mark_conversion_fired(settings.database_path, order["id"])
        return {"conversion_fired": True, "newly_marked": changed}

    @app.post("/api/mock/orders/{token}/approve")
    async def mock_approve_endpoint(token: str) -> dict[str, Any]:
        settings = get_settings()
        if not settings.is_mock_payment:
            raise HTTPException(status_code=404, detail="Recurso indisponível.")

        order = db.get_order_by_token(settings.database_path, token)
        if not order:
            raise HTTPException(status_code=404, detail="Pedido não encontrado.")

        updated = db.mark_order_approved(settings.database_path, order["id"])
        assert updated is not None
        return {
            "order_id": updated["id"],
            "status": updated["status"],
            "paid_at": updated["paid_at"],
            "order_url": f"/pedido/{token}",
        }

    @app.post("/api/webhooks/mercadopago")
    async def mercadopago_webhook(request: Request) -> dict[str, str]:
        settings = get_settings()
        _enforce_rate_limit(request, settings, bucket="webhook", limit=120)

        try:
            body = await request.json()
        except Exception:
            body = {}

        data_id = (
            request.query_params.get("data.id")
            or request.query_params.get("id")
            or str((body.get("data") or {}).get("id", ""))
        )
        event_type = request.query_params.get("type") or body.get("type") or body.get("action", "")

        if settings.mercadopago_webhook_secret:
            valid_sig = verify_mercadopago_signature(
                secret=settings.mercadopago_webhook_secret,
                x_signature=request.headers.get("x-signature"),
                x_request_id=request.headers.get("x-request-id"),
                data_id=data_id,
            )
            if not valid_sig:
                raise HTTPException(status_code=401, detail="Assinatura do webhook inválida.")
        else:
            logger.warning(
                "MP_WEBHOOK_SECRET não configurado; prosseguindo apenas com confirmação ativa via API."
            )

        if not data_id or ("payment" not in str(event_type).lower() and not data_id.isdigit()):
            return {"status": "ignored"}

        if settings.is_mock_payment:
            return {"status": "ignored_in_mock_mode"}

        try:
            mp_payment = await fetch_mercadopago_payment(settings, data_id)
        except Exception:
            logger.warning("Erro ao consultar pagamento %s via API do Mercado Pago.", data_id)
            return {"status": "retry_later"}

        order_id = mp_payment.get("external_reference")
        order = (
            db.get_order_by_id(settings.database_path, order_id)
            if order_id
            else db.get_order_by_provider_payment_id(settings.database_path, data_id)
        )
        if not order or order["status"] == "approved":
            return {"status": "ok"}

        expected_price = round(order["amount_cents"] / 100.0, 2)
        if not is_valid_mp_approval(
            mp_payment,
            order_id=order["id"],
            expected_price_brl=expected_price,
        ):
            return {"status": "pending"}

        db.mark_order_approved(settings.database_path, order["id"])
        return {"status": "ok"}

    @app.get("/api/orders/{token}/pdf/{doc_type}")
    async def download_pdf_endpoint(request: Request, token: str, doc_type: str) -> Response:
        settings = get_settings()
        _enforce_rate_limit(request, settings, bucket="pdf", limit=30)

        if doc_type not in DOC_TYPE_TEMPLATES:
            raise HTTPException(status_code=404, detail="Documento não encontrado.")

        order = db.get_order_by_token(settings.database_path, token)
        if not order:
            raise HTTPException(status_code=404, detail="Pedido não encontrado.")

        if order["status"] != "approved":
            raise HTTPException(
                status_code=403,
                detail="Pagamento pendente. Conclua o Pix para liberar o download do PDF.",
            )

        pdf_bytes, filename = render_pdf(doc_type, order["payload"], order_ref=order["id"])
        db.increment_download_count(settings.database_path, order["id"])

        return Response(
            content=pdf_bytes,
            media_type="application/pdf",
            headers={
                "Content-Disposition": f'attachment; filename="{filename}"',
                "Cache-Control": "private, no-store",
                "X-Robots-Tag": "noindex, nofollow",
            },
        )

    return app


app = create_app()
