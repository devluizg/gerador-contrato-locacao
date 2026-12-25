"""Teste opcional. Requer Playwright e Chromium locais.

RUN_BROWSER_TESTS=1 python -m pytest -q tests/test_mobile_checkout.py
"""
import os
import sqlite3
from contextlib import closing
from urllib.parse import urlsplit

import pytest
from fastapi.testclient import TestClient

from app.config import get_settings
from app.main import create_app, rate_limiter

if os.environ.get("RUN_BROWSER_TESTS") != "1":
    pytest.skip("Teste opcional de navegador", allow_module_level=True)
pw = pytest.importorskip("playwright.sync_api")

ORIGIN = "https://locacao.test"
EVENTS = {
    "form_started", "step_1_completed", "step_2_completed", "step_3_completed",
    "checkout_started", "pix_generated", "payment_approved", "pdf_downloaded",
}


@pytest.fixture
def site(tmp_path, monkeypatch):
    db = tmp_path / "mobile.db"
    for key, value in {
        "DATABASE_PATH": str(db), "PAYMENT_MODE": "mock", "PRICE_BRL": "19.90",
        "SITE_URL": ORIGIN, "GOOGLE_ADS_TAG_ID": "AW-111111",
        "GOOGLE_ADS_CONVERSION_LABEL": "TEST_ONLY",
    }.items():
        monkeypatch.setenv(key, value)
    get_settings.cache_clear()
    rate_limiter.reset()
    try:
        with TestClient(create_app(), base_url=ORIGIN) as client, closing(sqlite3.connect(db)) as conn:
            yield client, conn
    finally:
        get_settings.cache_clear()
        rate_limiter.reset()


@pytest.mark.parametrize("width,height", [(320, 568), (390, 844)])
def test_pix_mobile(site, width, height):
    client, db = site
    acknowledgements = []
    errors = []

    def intercept(route):
        # Só o ASGI local atende as requisições. A tag, o ViaCEP e terceiros ficam bloqueados.
        req = route.request
        url = urlsplit(req.url)
        if url.hostname != "locacao.test":
            return route.abort("blockedbyclient")
        if url.path == "/api/funnel/events":
            assert set(req.post_data_json) == {"event", "funnel_id"}
        client.cookies.clear()  # Somente o navegador deve preservar o cookie HttpOnly.
        headers = {k: v for k, v in req.all_headers().items()
                   if k not in {"host", "connection", "accept-encoding", "content-length"}}
        res = client.request(req.method, req.url, headers=headers, content=req.post_data_buffer)
        if url.path.endswith("/conversion-tracked"):
            acknowledgements.append(res.status_code)
        route.fulfill(status=res.status_code, body=res.content, headers={
            k: v for k, v in res.headers.items()
            if k not in {"content-encoding", "content-length", "transfer-encoding"}
        })

    with pw.sync_playwright() as playwright:
        browser = playwright.chromium.launch()
        page = browser.new_page(
            viewport={"width": width, "height": height}, is_mobile=True, has_touch=True,
            locale="pt-BR", service_workers="block",
        )
        page.route("**/*", intercept)
        page.on("pageerror", lambda error: errors.append(str(error)))
        page.set_default_timeout(6000)
        page.goto(ORIGIN + "/")
        example = page.locator(".package-example summary")
        example.click()
        pw.expect(page.locator(".example-content dd")).to_have_count(3)
        assert db.execute("SELECT count(*) FROM funnel_events").fetchone() == (0,)
        example.click()
        cta = page.locator("#mobile-unlock-btn")
        pw.expect(cta).to_contain_text("Continuar")
        cta.click()
        pw.expect(page.locator("#form-error-banner")).to_be_in_viewport()
        pw.expect(page.locator("#valor_aluguel")).to_be_focused()
        pw.expect(page.locator("#valor_aluguel-error")).to_be_visible()

        for fields in [
            {"valor_aluguel": "250000"},
            {"imovel_cep": "01415000", "imovel_logradouro": "Rua Teste", "imovel_numero": "20",
             "imovel_bairro": "Exemplo", "imovel_cidade": "São Paulo"},
            {},
        ]:
            for field, value in fields.items():
                page.locator("#" + field).fill(value)
            if "imovel_cep" in fields:
                page.locator("#imovel_uf").select_option("SP")
            if not fields:
                page.locator('[name="garantia.tipo"][value="sem_garantia"]').evaluate("el=>el.click()")
            cta.click()
        for field, value in {
            "locador_nome": "Teste Locador", "locador_documento": "52998224725",
            "locador_endereco": "Rua A, 11", "locatario_nome": "Teste Locatario",
            "locatario_documento": "11144477735", "locatario_endereco": "Rua B, 22",
        }.items():
            page.locator("#" + field).fill(value)
        page.locator("#payer_email").fill("teste@example.com")
        page.locator("#accepted_terms").check()
        cta.click()
        pw.expect(page.locator("#pix-copy-btn")).to_be_in_viewport()
        code = page.locator("#pix-code-input").input_value()
        assert code
        page.locator("#pix-modal-close").click()
        reopen = page.locator("#recovery-reopen")
        pw.expect(reopen).to_be_in_viewport()
        if width == 390:
            page.reload()
            reopen.click()
            assert page.locator("#pix-code-input").input_value() == code
            page.locator("#pix-modal-close").click()

        [(token,)] = db.execute("SELECT access_token FROM orders").fetchall()
        assert client.post(f"/api/mock/orders/{token}/approve").is_success
        if width == 390:
            page.reload()
            page.locator("#recovery-link").click()
        else:
            page.evaluate("document.dispatchEvent(new Event('visibilitychange'))")
        pw.expect(page.locator(".order-card.paid")).to_be_visible(timeout=10000)
        assert not acknowledgements
        assert db.execute("SELECT conversion_fired FROM orders").fetchone() == (0,)

        # Na reabertura, simula o callback da tag. Nenhum evento é enviado ao Google.
        page.reload()
        with page.expect_response(lambda r: r.url.endswith("/conversion-tracked")):
            page.evaluate("""() => {
                const [event] = dataLayer.filter(a => a[1] === 'conversion');
                const params = event[2];
                if (!params.transaction_id || params.currency !== 'BRL' || params.value !== 19.9)
                    throw Error('Dados da compra incorretos');
                params.event_callback();
                params.event_callback();
            }""")
        page.reload()
        assert page.evaluate("dataLayer.filter(a=>a[1]==='conversion').length") == 0
        assert acknowledgements == [200]
        assert db.execute("SELECT conversion_fired FROM orders").fetchone() == (1,)

        for _ in range(2):
            assert page.evaluate("""async () => {
                const r = await fetch(document.querySelector('.download-primary a').href);
                return r.ok && r.headers.get('content-type') === 'application/pdf';
            }""")
        assert dict(db.execute("SELECT event, count(*) FROM funnel_events GROUP BY event")) == dict.fromkeys(EVENTS, 1)
        assert db.execute("SELECT count(DISTINCT funnel_id) FROM funnel_events").fetchone() == (1,)
        assert not errors
        browser.close()
