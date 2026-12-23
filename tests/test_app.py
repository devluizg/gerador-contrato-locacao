from __future__ import annotations

import hashlib
import hmac
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app import db
from app.config import get_settings
from app.main import create_app, rate_limiter
from app.payments import is_valid_mp_approval, verify_mercadopago_signature
from app.pdf_service import _pdf_jinja, build_document_context, safe_url_fetcher
from app.validators import (
    format_multa_rescisao_texto,
    format_percent_br,
    int_to_words_pt,
    is_valid_cnpj,
    is_valid_cpf,
    sanitize_matricula,
    valor_por_extenso_brl,
)


def _valid_order_payload() -> dict:
    return {
        "locador": {
            "nome": "Maria Aparecida Silva",
            "documento": "52998224725",
            "rg": "12.345.678-9 SSP/SP",
            "nacionalidade": "brasileira",
            "estado_civil": "casado(a)",
            "profissao": "Engenheira Civil",
            "email": "maria@exemplo.com",
            "telefone": "(11) 99999-1111",
            "endereco": "Rua Vergueiro, 1000, Vila Mariana, São Paulo/SP",
        },
        "locatario": {
            "nome": "João Carlos Pereira",
            "documento": "11144477735",
            "rg": "98.765.432-1 SSP/SP",
            "nacionalidade": "brasileiro",
            "estado_civil": "solteiro(a)",
            "profissao": "Analista de Sistemas",
            "email": "joao@exemplo.com",
            "telefone": "(11) 98888-2222",
            "endereco": "Av. Paulista, 500, Bela Vista, São Paulo/SP",
        },
        "imovel": {
            "tipo_imovel": "Apartamento",
            "cep": "01415-000",
            "logradouro": "Rua Bela Cintra",
            "numero": "750",
            "complemento": "Apto 42",
            "bairro": "Consolação",
            "cidade": "São Paulo",
            "uf": "SP",
            "matricula": "Matrícula 55.321 - 4º CRI",
            "vagas_garagem": 1,
            "mobiliado": True,
            "descricao_mobilia": "Armários planejados, fogão embutido e geladeira",
            "permite_pets": True,
            "permite_sublocacao": False,
        },
        "condicoes": {
            "valor_aluguel": "2500.00",
            "valor_condominio": "650.00",
            "valor_iptu": "180.50",
            "dia_vencimento": 5,
            "prazo_meses": 30,
            "data_inicio": date(2027, 2, 1).isoformat(),
            "indice_reajuste": "IPCA",
            "multa_atraso_percent": "10.0",
            "juros_mora_mensal_percent": "1.0",
            "multa_rescisao_meses": "3.0",
            "isencao_multa_apos_meses": 12,
            "forma_pagamento": "Pix",
            "dados_pagamento": "Chave Pix CPF 529.982.247-25",
            "clausulas_extras": "O locatário deverá contratar seguro contra incêndio em até 15 dias.",
        },
        "garantia": {
            "tipo": "caucao",
            "valor_caucao": "7500.00",
        },
        "vistoria": {
            "estado_geral": "Bom estado de conservação",
            "pintura_estado": "Pintura nova na cor branca",
            "leitura_agua": "00245 m³",
            "leitura_luz": "10450 kWh",
            "chaves_entregues": "2 jogos de chaves + 1 controle de garagem",
            "observacoes_vistoria": "Pequeno risco no rodapé da sala.",
        },
        "payer_email": "pagador@exemplo.com",
        "accepted_terms": True,
    }


@pytest.fixture()
def client(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    db_file = tmp_path / "test.db"
    monkeypatch.setenv("DATABASE_PATH", str(db_file))
    monkeypatch.setenv("PAYMENT_MODE", "mock")
    monkeypatch.setenv("PRICE_BRL", "19.90")
    monkeypatch.setenv("MP_WEBHOOK_SECRET", "segredo_teste_123")
    get_settings.cache_clear()
    rate_limiter.reset()

    app = create_app()
    with TestClient(app) as c:
        yield c
    get_settings.cache_clear()


def test_validators_and_extenso():
    # CPF válido, dígitos repetidos e dígito verificador inválido
    assert is_valid_cpf("52998224725") is True
    assert is_valid_cpf("11111111111") is False
    assert is_valid_cpf("52998224726") is False

    # CNPJ válido, dígitos repetidos e dígito verificador inválido
    assert is_valid_cnpj("11222333000181") is True
    assert is_valid_cnpj("11111111111111") is False
    assert is_valid_cnpj("11222333000182") is False

    # Valor por extenso em reais (inteiros, centavos, milhares)
    assert valor_por_extenso_brl(Decimal("1.00")) == "um real"
    assert valor_por_extenso_brl(Decimal("0.50")) == "cinquenta centavos"
    assert valor_por_extenso_brl(Decimal("19.90")) == "dezenove reais e noventa centavos"
    assert valor_por_extenso_brl(Decimal("100.00")) == "cem reais"
    assert valor_por_extenso_brl(Decimal("1000.00")) == "mil reais"
    assert valor_por_extenso_brl(Decimal("1500.50")) == "mil e quinhentos reais e cinquenta centavos"
    assert valor_por_extenso_brl(Decimal("2000.00")) == "dois mil reais"
    assert valor_por_extenso_brl(Decimal("2500.50")) == "dois mil e quinhentos reais e cinquenta centavos"

    # Extenso de inteiros, percentuais BR, matrícula e concordância da multa rescisória
    assert int_to_words_pt(30) == "trinta"
    assert int_to_words_pt(12) == "doze"
    assert format_multa_rescisao_texto(Decimal("1")) == "1 (um) aluguel vigente"
    assert format_multa_rescisao_texto(Decimal("3")) == "3 (três) aluguéis vigentes"
    assert format_percent_br(Decimal("10.0")) == "10%"
    assert format_percent_br(Decimal("1.0")) == "1%"
    assert format_percent_br(Decimal("1.50")) == "1,5%"
    assert sanitize_matricula("Matrícula nº 99.123 - 4º CRI") == "99.123 - 4º CRI"
    assert sanitize_matricula("Matrícula 55.321") == "55.321"


def test_pages_and_security_headers(client: TestClient):
    resp = client.get("/health")
    assert resp.status_code == 200
    assert resp.json()["status"] == "ok"
    assert resp.headers["x-content-type-options"] == "nosniff"
    assert resp.headers["x-frame-options"] == "DENY"
    assert "content-security-policy" in resp.headers

    for path in ["/", "/termos", "/privacidade"]:
        r = client.get(path)
        assert r.status_code == 200
        assert "LocaçãoPronta" in r.text

    robots = client.get("/robots.txt")
    assert robots.status_code == 200
    assert "Disallow: /pedido/" in robots.text
    assert "Sitemap:" in robots.text

    sitemap = client.get("/sitemap.xml")
    assert sitemap.status_code == 200
    assert "<urlset" in sitemap.text


def test_preview_exposes_only_clauses_1_to_3_and_escapes_xss(client: TestClient):
    resp = client.post(
        "/api/preview",
        json={
            "locador_nome": "Maria Silva <script>alert('xss')</script>",
            "locatario_nome": "João Pereira",
            "imovel_logradouro": "Rua das Flores",
            "imovel_numero": "100",
            "valor_aluguel": "2.500,00",
        },
    )
    assert resp.status_code == 200
    html = resp.text
    assert "CLÁUSULA 1ª" in html
    assert "CLÁUSULA 2ª" in html
    assert "CLÁUSULA 3ª" in html
    assert "CLÁUSULA 4ª" not in html
    assert "CLÁUSULA 5ª" not in html
    assert "Leitura Inicial de Medidores" not in html
    assert "Recibo de Pagamento de Aluguel Mensal" not in html
    # Anti-XSS: tag <script> deve ser escapada
    assert "<script>alert('xss')</script>" not in html
    assert "&lt;script&gt;alert(&#39;xss&#39;)&lt;/script&gt;" in html


def test_legal_validations_reject_illegal_caucao_and_bad_cpf(client: TestClient):
    # Caução > 3x aluguel (Art. 38, § 2º, Lei 8.245/91)
    payload = _valid_order_payload()
    payload["garantia"]["valor_caucao"] = "8000.00"  # 3x de 2500 = 7500
    resp = client.post("/api/orders", json=payload)
    assert resp.status_code == 422
    assert "3 (três) meses" in resp.text

    # CPF inválido
    payload_bad_cpf = _valid_order_payload()
    payload_bad_cpf["locador"]["documento"] = "12345678900"
    resp2 = client.post("/api/orders", json=payload_bad_cpf)
    assert resp2.status_code == 422

    # Locador e locatário com mesmo CPF
    payload_same = _valid_order_payload()
    payload_same["locatario"]["documento"] = payload_same["locador"]["documento"]
    resp3 = client.post("/api/orders", json=payload_same)
    assert resp3.status_code == 422


    # Termos não aceitos deve falhar com 422
    payload_no_terms = _valid_order_payload()
    payload_no_terms["accepted_terms"] = False
    resp4 = client.post("/api/orders", json=payload_no_terms)
    assert resp4.status_code == 422


def test_order_paywall_mock_approval_and_pdf_generation(client: TestClient):
    payload = _valid_order_payload()
    # Tentativa de adulterar preço pelo cliente deve ser ignorada
    payload["amount"] = 0.01
    payload["amount_brl"] = 0.01
    payload["price_cents"] = 1
    create_resp = client.post("/api/orders", json=payload)
    assert create_resp.status_code == 201
    data = create_resp.json()
    token = data["token"]
    assert data["status"] == "pending"
    assert data["qr_code"]
    assert data["qr_code_base64"].startswith("data:image/svg+xml;base64,")
    assert data["amount_brl"] == 19.9

    # 1. Bloqueia downloads enquanto não aprovado (403 Forbidden)
    for doc_type in ("bundle", "contract", "inspection", "receipt"):
        blocked = client.get(f"/api/orders/{token}/pdf/{doc_type}")
        assert blocked.status_code == 403

    # 2. Aprova em modo mock
    approve = client.post(f"/api/mock/orders/{token}/approve")
    assert approve.status_code == 200
    assert approve.json()["status"] == "approved"

    # 3. Página /pedido/{token} exibe downloads e conversão dedupe funciona
    order_page = client.get(f"/pedido/{token}")
    assert order_page.status_code == 200
    assert "Pagamento Pix confirmado" in order_page.text
    assert "private, no-store" in order_page.headers["cache-control"]

    conv1 = client.post(f"/api/orders/{token}/conversion-tracked")
    assert conv1.status_code == 200
    assert conv1.json()["newly_marked"] is True
    conv2 = client.post(f"/api/orders/{token}/conversion-tracked")
    assert conv2.status_code == 200
    assert conv2.json()["newly_marked"] is False

    # 4. Gera PDFs válidos via WeasyPrint para os 4 tipos
    for doc_type in ("bundle", "contract", "inspection", "receipt"):
        pdf_resp = client.get(f"/api/orders/{token}/pdf/{doc_type}")
        assert pdf_resp.status_code == 200
        assert pdf_resp.headers["content-type"] == "application/pdf"
        assert pdf_resp.headers["cache-control"] == "private, no-store"
        assert pdf_resp.content.startswith(b"%PDF-")
        assert len(pdf_resp.content) > 5000


def test_pdf_url_fetcher_blocks_ssrf_and_lfi():
    for malicious_url in (
        "http://169.254.169.254/latest/meta-data/",
        "https://evil.example.com/pixel.png",
        "file:///etc/passwd",
        "ftp://internal.host/secret",
    ):
        with pytest.raises(ValueError):
            safe_url_fetcher(malicious_url)


def test_mercadopago_hmac_verification():
    secret = "whsec_super_secret"
    data_id = "123456789"
    req_id = "req-abc-999"
    ts = "1704908010"
    manifest = f"id:{data_id};request-id:{req_id};ts:{ts};"
    sig = hmac.new(secret.encode(), manifest.encode(), hashlib.sha256).hexdigest()

    assert verify_mercadopago_signature(
        secret=secret,
        x_signature=f"ts={ts},v1={sig}",
        x_request_id=req_id,
        data_id=data_id,
    ) is True

    assert verify_mercadopago_signature(
        secret=secret,
        x_signature=f"ts={ts},v1=0000deadbeef",
        x_request_id=req_id,
        data_id=data_id,
    ) is False

    # Manifesto omitindo request-id ausente
    manifest_no_req = f"id:{data_id};ts:{ts};"
    sig_no_req = hmac.new(secret.encode(), manifest_no_req.encode(), hashlib.sha256).hexdigest()
    assert verify_mercadopago_signature(
        secret=secret,
        x_signature=f"ts={ts},v1={sig_no_req}",
        x_request_id=None,
        data_id=data_id,
    ) is True

    # Validação ativa de pagamento aprovado + valor exato (< 0.01)
    assert is_valid_mp_approval(
        {"status": "approved", "external_reference": "ord-1", "transaction_amount": 19.90},
        order_id="ord-1",
        expected_price_brl=19.90,
    ) is True
    assert is_valid_mp_approval(
        {"status": "approved", "external_reference": "ord-1", "transaction_amount": 10.00},
        order_id="ord-1",
        expected_price_brl=19.90,
    ) is False
    assert is_valid_mp_approval(
        {"status": "pending", "external_reference": "ord-1", "transaction_amount": 19.90},
        order_id="ord-1",
        expected_price_brl=19.90,
    ) is False


def test_mercadopago_webhook_http_hmac(client: TestClient):
    secret = "segredo_teste_123"
    data_id = "987654321"
    req_id = "req-webhook-01"
    ts = "1704908010"
    manifest = f"id:{data_id};request-id:{req_id};ts:{ts};"
    valid_sig = hmac.new(secret.encode(), manifest.encode(), hashlib.sha256).hexdigest()

    # Assinatura válida passa (200 OK)
    ok_resp = client.post(
        f"/api/webhooks/mercadopago?data.id={data_id}&type=payment",
        json={"data": {"id": data_id}, "type": "payment"},
        headers={"x-signature": f"ts={ts},v1={valid_sig}", "x-request-id": req_id},
    )
    assert ok_resp.status_code == 200

    # Assinatura adulterada falha com 401
    bad_resp = client.post(
        f"/api/webhooks/mercadopago?data.id={data_id}&type=payment",
        json={"data": {"id": data_id}, "type": "payment"},
        headers={"x-signature": f"ts={ts},v1=deadbeef0000", "x-request-id": req_id},
    )
    assert bad_resp.status_code == 401


def test_mock_approve_disabled_in_mercadopago_mode(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("DATABASE_PATH", str(tmp_path / "prod.db"))
    monkeypatch.setenv("PAYMENT_MODE", "mercadopago")
    monkeypatch.setenv("MP_ACCESS_TOKEN", "APP_USR-fake")
    get_settings.cache_clear()

    app = create_app()
    with TestClient(app) as prod_client:
        resp = prod_client.post("/api/mock/orders/qualquer-token/approve")
        assert resp.status_code == 404
    get_settings.cache_clear()


def test_lgpd_purge_old_orders(tmp_path: Path):
    db_file = str(tmp_path / "lgpd.db")
    db.init_db(db_file)

    old_pending = db.create_order(
        db_file, amount_cents=1990, payment_provider="mock", payload=_valid_order_payload()
    )
    old_approved = db.create_order(
        db_file, amount_cents=1990, payment_provider="mock", payload=_valid_order_payload()
    )
    db.mark_order_approved(db_file, old_approved["id"])
    recent_approved = db.create_order(
        db_file, amount_cents=1990, payment_provider="mock", payload=_valid_order_payload()
    )
    db.mark_order_approved(db_file, recent_approved["id"])

    ts_60h = (datetime.now(timezone.utc) - timedelta(hours=60)).isoformat()
    ts_45d = (datetime.now(timezone.utc) - timedelta(days=45)).isoformat()
    with db.get_connection(db_file) as conn:
        conn.execute("UPDATE orders SET created_at = ? WHERE id = ?", (ts_60h, old_pending["id"]))
        conn.execute("UPDATE orders SET created_at = ? WHERE id = ?", (ts_45d, old_approved["id"]))

    removed = db.purge_old_orders(db_file, retention_days=30)
    assert removed == 2
    assert db.get_order_by_id(db_file, old_pending["id"]) is None
    assert db.get_order_by_id(db_file, old_approved["id"]) is None
    assert db.get_order_by_id(db_file, recent_approved["id"]) is not None


def test_pj_titulo_capitalizacao_and_blank_inspection_pdf(client: TestClient):
    payload = _valid_order_payload()
    payload["locador"]["tipo_pessoa"] = "PJ"
    payload["locador"]["nome"] = "Horizonte Imóveis Ltda"
    payload["locador"]["documento"] = "11222333000181"
    payload["imovel"]["mobilia_tipo"] = "Semimobiliado"
    payload["imovel"]["pets_politica"] = "Permitido com regras"
    payload["imovel"]["pets_observacao"] = "Até 1 animal de pequeno porte"
    payload["condicoes"]["dia_vencimento"] = 31
    payload["condicoes"]["iptu_responsavel"] = "Locador"
    payload["condicoes"]["condominio_responsavel"] = "Locatário"
    payload["condicoes"]["chave_pix"] = "11222333000181"
    payload["garantia"] = {
        "tipo": "titulo_capitalizacao",
        "titulo_emissor": "Brasilcap",
        "titulo_valor": "12000.00",
    }
    payload["vistoria"] = {"modo": "em_branco"}

    resp = client.post("/api/orders", json=payload)
    assert resp.status_code == 201
    token = resp.json()["token"]
    assert client.post(f"/api/mock/orders/{token}/approve").status_code == 200

    pdf_resp = client.get(f"/api/orders/{token}/pdf/bundle")
    assert pdf_resp.status_code == 200
    assert pdf_resp.content.startswith(b"%PDF-")
    assert len(pdf_resp.content) > 6000


def test_pdf_legal_wording_and_exact_5_page_pagination():
    from weasyprint import HTML

    payload = _valid_order_payload()
    payload["imovel"]["mobiliado"] = False
    payload["imovel"]["mobilia_tipo"] = "Não mobiliado"
    payload["imovel"]["descricao_mobilia"] = ""
    payload["condicoes"]["valor_condominio"] = "0.00"
    payload["condicoes"]["valor_iptu"] = "0.00"
    payload["condicoes"]["condominio_responsavel"] = "Não há"
    payload["vistoria"] = {"modo": "em_branco"}

    ctx = build_document_context(payload, order_ref="TESTE005")
    contract_html = _pdf_jinja.get_template("pdf/contract.html").render(**ctx)
    bundle_html = _pdf_jinja.get_template("pdf/bundle.html").render(**ctx)
    inspection_html = _pdf_jinja.get_template("pdf/inspection.html").render(**ctx)
    receipt_html = _pdf_jinja.get_template("pdf/receipt.html").render(**ctx)

    # Verifica redação jurídica corrigida e formatação brasileira
    assert "30 (trinta) meses" in contract_html
    assert "3 (três) aluguéis vigentes" in contract_html
    assert "art. 4º, parágrafo único" in contract_html
    assert "arts. 27 e 28 da Lei nº 8.245/1991" in contract_html
    assert "do(a) <strong>LOCATÁRIO(A)</strong>" in contract_html
    assert "Não há despesas condominiais vinculadas ao imóvel na data de celebração deste contrato." in contract_html
    assert "Lei nº 13.709/2018 — LGPD" in contract_html
    assert "multa moratória de 10%" in contract_html
    assert "juros moratórios de 1% ao mês" in contract_html
    assert "10.0%" not in contract_html
    assert "1.0%" not in contract_html
    assert "matrícula nº Matrícula" not in contract_html
    assert "(LOCADOR(A))" in inspection_html
    assert "some-os ao aluguel base no total efetivamente pago." in receipt_html

    # Testa singular (1 aluguel vigente)
    payload_1m = _valid_order_payload()
    payload_1m["condicoes"]["multa_rescisao_meses"] = "1"
    ctx_1m = build_document_context(payload_1m, order_ref="TESTE001")
    html_1m = _pdf_jinja.get_template("pdf/contract.html").render(**ctx_1m)
    assert "1 (um) aluguel vigente" in html_1m

    # Verifica paginação exata A4: 5 páginas (3 Contrato + 1 Vistoria + 1 Recibo)
    assert len(HTML(string=contract_html, url_fetcher=safe_url_fetcher).render().pages) == 3
    assert len(HTML(string=inspection_html, url_fetcher=safe_url_fetcher).render().pages) == 1
    assert len(HTML(string=receipt_html, url_fetcher=safe_url_fetcher).render().pages) == 1
    assert len(HTML(string=bundle_html, url_fetcher=safe_url_fetcher).render().pages) == 5


def test_pj_plus_fiador_pdf_generation(client: TestClient):
    payload = _valid_order_payload()
    payload["locador"]["tipo_pessoa"] = "PJ"
    payload["locador"]["nome"] = "Horizonte Imóveis Ltda"
    payload["locador"]["documento"] = "11222333000181"
    payload["garantia"] = {
        "tipo": "fiador",
        "fiador_nome": "Carlos Eduardo Mendes",
        "fiador_nacionalidade": "brasileiro",
        "fiador_estado_civil": "casado(a)",
        "fiador_profissao": "Médico",
        "fiador_rg": "33.444.555-6 SSP/SP",
        "fiador_cpf": "52998224725",
        "fiador_endereco": "Rua Oscar Freire, 300, Jardins, São Paulo/SP",
        "fiador_conjuge_nome": "Ana Paula Mendes",
        "fiador_conjuge_cpf": "11144477735",
        "fiador_imovel_matricula": "Matrícula 99.123 - 4º CRI",
    }
    ctx_fiador = build_document_context(payload, order_ref="FIAD0001")
    html_fiador = _pdf_jinja.get_template("pdf/contract.html").render(**ctx_fiador)
    assert "matrícula nº Matrícula" not in html_fiador
    assert "matrícula nº 99.123 - 4º CRI" in html_fiador
    assert "120 (cento e vinte) dias" in html_fiador

    resp = client.post("/api/orders", json=payload)
    assert resp.status_code == 201
    token = resp.json()["token"]
    assert client.post(f"/api/mock/orders/{token}/approve").status_code == 200

    pdf_resp = client.get(f"/api/orders/{token}/pdf/bundle")
    assert pdf_resp.status_code == 200
    assert pdf_resp.content.startswith(b"%PDF-")
    assert len(pdf_resp.content) > 6000


def test_google_ads_base_tag_conversion_csp_and_no_secret_leak(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    monkeypatch.setenv("DATABASE_PATH", str(tmp_path / "gads.db"))
    monkeypatch.setenv("PAYMENT_MODE", "mock")
    monkeypatch.setenv("PRICE_BRL", "19.90")
    monkeypatch.setenv("GOOGLE_ADS_TAG_ID", "AW-18649485958")
    monkeypatch.setenv("GOOGLE_ADS_CONVERSION_LABEL", "p_ygCKC6tNIdEIal4rxF")
    monkeypatch.setenv("MP_ACCESS_TOKEN", "SECRET_MP_TOKEN_DO_NOT_LEAK")
    monkeypatch.setenv("MP_WEBHOOK_SECRET", "SECRET_MP_WEBHOOK_DO_NOT_LEAK")
    get_settings.cache_clear()
    rate_limiter.reset()

    app = create_app()
    with TestClient(app) as c:
        # 1. Tag base no <head> de todas as páginas HTML sem duplicação
        for path in ("/", "/termos", "/privacidade"):
            r = c.get(path)
            assert r.status_code == 200
            head_html = r.text.split("</head>", 1)[0]
            assert (
                '<script async src="https://www.googletagmanager.com/gtag/js?id=AW-18649485958"></script>'
                in head_html
            )
            assert "gtag('config', 'AW-18649485958');" in head_html
            assert r.text.count("googletagmanager.com/gtag/js") == 1
            assert "data-gads-send-to" not in r.text
            assert "SECRET_MP_TOKEN_DO_NOT_LEAK" not in r.text
            assert "SECRET_MP_WEBHOOK_DO_NOT_LEAK" not in r.text

            csp = r.headers["content-security-policy"]
            assert "https://www.googletagmanager.com" in csp
            assert "https://www.googleadservices.com" in csp
            assert "https://googleads.g.doubleclick.net" in csp
            assert "https://pagead2.googlesyndication.com" in csp
            assert "https://ad.doubleclick.net" in csp
            assert "https://google.com " in csp
            assert "https://google.com.br" in csp
            assert "frame-src https://www.googletagmanager.com https://bid.g.doubleclick.net" in csp
            assert "unsafe-eval" not in csp
            assert "script-src-elem 'self' 'unsafe-inline' https://www.googletagmanager.com https://www.googleadservices.com https://googleads.g.doubleclick.net" in csp

        # 2. Pedido pending NÃO dispara conversão
        create_resp = c.post("/api/orders", json=_valid_order_payload())
        assert create_resp.status_code == 201
        token = create_resp.json()["token"]
        pending_page = c.get(f"/pedido/{token}")
        assert pending_page.status_code == 200
        assert pending_page.text.count("googletagmanager.com/gtag/js") == 1
        assert "data-gads-send-to" not in pending_page.text

        # 3. Pedido approved expõe dados públicos de conversão 1x e sem duplicar tag base
        assert c.post(f"/api/mock/orders/{token}/approve").status_code == 200
        paid_page = c.get(f"/pedido/{token}")
        assert paid_page.status_code == 200
        assert paid_page.text.count("googletagmanager.com/gtag/js") == 1
        assert 'data-gads-send-to="AW-18649485958/p_ygCKC6tNIdEIal4rxF"' in paid_page.text
        assert 'data-gads-value="19.90"' in paid_page.text
        assert 'data-gads-transaction-id="mock_' in paid_page.text
        assert "SECRET_MP_TOKEN_DO_NOT_LEAK" not in paid_page.text

        # 4. Após conversion-tracked (simulando F5), não renderiza novamente
        assert c.post(f"/api/orders/{token}/conversion-tracked").status_code == 200
        reloaded_page = c.get(f"/pedido/{token}")
        assert "data-gads-send-to" not in reloaded_page.text

    get_settings.cache_clear()


def test_google_ads_empty_or_invalid_tag_renders_nothing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    for bad_val in ("", 'AW-123"><script>alert(1)</script>', "GTM-INVALID"):
        monkeypatch.setenv("DATABASE_PATH", str(tmp_path / "empty_gads.db"))
        monkeypatch.setenv("PAYMENT_MODE", "mock")
        monkeypatch.setenv("GOOGLE_ADS_TAG_ID", bad_val)
        monkeypatch.setenv("GOOGLE_ADS_CONVERSION_LABEL", "p_ygCKC6tNIdEIal4rxF")
        get_settings.cache_clear()

        app = create_app()
        with TestClient(app) as c:
            r = c.get("/")
            assert r.status_code == 200
            assert "googletagmanager.com" not in r.text
            assert "gtag(" not in r.text
            assert "alert(1)" not in r.text
    get_settings.cache_clear()





def test_recover_last_pix_same_browser_and_forget(client: TestClient):
    assert client.get("/api/recovery").status_code == 204
    body = _valid_order_payload()
    response = client.post("/api/orders", json=body)
    assert response.status_code == 201
    created = response.json()
    cookie = response.headers["set-cookie"].lower()
    for flag in ("httponly", "samesite=strict", "max-age=172800", "path=/api"):
        assert flag in cookie
    recovery = client.get("/api/recovery")
    assert recovery.headers["cache-control"] == "private, no-store"
    assert recovery.json()["qr_code"] == created["qr_code"]
    assert recovery.json()["order_url"] == created["order_url"]
    for private in (body["payer_email"], body["locador"]["documento"], body["locador"]["nome"]):
        assert private not in recovery.text
    assert "conversion" not in recovery.json()
    repeated = client.post("/api/orders", json=body)
    assert repeated.status_code == 200
    assert repeated.json()["token"] == created["token"]
    token = created["token"]
    assert client.post(f"/api/orders/{token}/conversion-tracked").status_code == 403
    client.post(f"/api/mock/orders/{token}/approve").raise_for_status()
    assert client.get("/api/recovery").json()["status"] == "approved"
    assert client.get("/api/recovery").json()["qr_code"] is None
    assert client.post("/api/orders", json=body).json()["token"] == token
    assert client.delete("/api/recovery").status_code == 204
    assert client.get("/api/recovery").status_code == 204
    # Esquecer o atalho local não invalida o link individual que o comprador guardou.
    assert "Pagamento Pix confirmado" in client.get(created["order_url"]).text


def test_recovery_is_scoped_to_browser_and_uses_last_contract(client: TestClient):
    from uuid import uuid4

    body = _valid_order_payload()
    headers = {"X-Funnel-ID": str(uuid4())}
    first = client.post("/api/orders", json=body, headers=headers).json()
    client.cookies.clear()
    assert client.get("/api/recovery", headers=headers).status_code == 204
    client.cookies.set("lp_last_order", "desconhecido")
    assert client.get("/api/recovery").status_code == 204
    client.cookies.clear()
    other = client.post("/api/orders", json=body, headers=headers).json()
    assert first["token"] != other["token"]
    body["imovel"]["numero"] = "902"
    changed = client.post("/api/orders", json=body).json()
    assert changed["token"] != other["token"]
    assert client.get("/api/recovery").json()["token"] == changed["token"]


def test_expired_charge_hidden_late_confirmation_and_new_charge(client: TestClient):
    body = _valid_order_payload()
    created = client.post("/api/orders", json=body).json()
    token = created["token"]
    with db.get_connection(get_settings().database_path) as conn:
        conn.execute("UPDATE orders SET pix_expires_at = ?", (
            (datetime.now(timezone.utc) - timedelta(minutes=1)).isoformat(),
        ))
    recovered = client.get("/api/recovery").json()
    assert recovered["status"] == "expired"
    assert recovered["qr_code"] is None and recovered["qr_code_base64"] is None
    assert client.get(f"/api/orders/{token}/status").json()["status"] == "expired"
    expired_page = client.get(created["order_url"]).text
    assert "Pix expirado" in expired_page
    assert created["qr_code"] not in expired_page
    new_charge = client.post("/api/orders", json=body)
    assert new_charge.status_code == 201 and new_charge.json()["token"] != token
    # A confirmação tardia do Pix anterior continua vinculada ao pedido correto.
    client.post(f"/api/mock/orders/{token}/approve").raise_for_status()
    assert client.get(f"/api/orders/{token}/status").json()["status"] == "approved"
    assert client.get("/api/recovery").json()["status"] == "pending"


def test_funnel_rejects_private_data_and_payment_events(client: TestClient):
    from uuid import uuid4
    from app.funnel import event_counts

    fid = str(uuid4())
    url = "/api/funnel/events"
    for name in db.FUNNEL_CLIENT_EVENTS:
        for _ in range(2):
            assert client.post(url, json={"funnel_id": fid, "event": name}).status_code == 204
    for name in ("payment_approved", "pix_generated", "pdf_downloaded", "pix_failed", "outro"):
        assert client.post(url, json={"funnel_id": fid, "event": name}).status_code == 422
    assert client.post(url, json={"funnel_id": fid, "event": "form_started",
                                  "email": "teste@example.com"}).status_code == 422
    assert client.post(url, json={"funnel_id": "abc", "event": "form_started"}).status_code == 422
    created = client.post("/api/orders", json=_valid_order_payload(), headers={"X-Funnel-ID": fid}).json()
    path = get_settings().database_path
    assert db.get_order_by_token(path, created["token"])["funnel_id"] == fid
    counts = event_counts(path)
    assert all(counts[name] == 1 for name in db.FUNNEL_CLIENT_EVENTS)
    assert counts["pix_generated"] == 1
    assert counts["payment_approved"] == counts["pdf_downloaded"] == counts["pix_failed"] == 0


def test_failed_pix_does_not_generate_sale(client: TestClient, monkeypatch: pytest.MonkeyPatch):
    from app.funnel import event_counts

    async def unavailable(*args, **kwargs):
        raise RuntimeError("serviço indisponível")

    monkeypatch.setattr("app.main.create_pix_payment", unavailable)
    failed = client.post("/api/orders", json=_valid_order_payload())
    assert failed.status_code == 502
    assert client.get("/api/recovery").status_code == 204
    counts = event_counts(get_settings().database_path)
    assert counts["checkout_started"] == counts["pix_failed"] == 1
    assert counts["payment_approved"] == counts["pix_generated"] == 0


def test_webhook_approved_without_return_and_google_retry(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    from app.funnel import event_counts
    from app.payments import PixChargeResult

    db_path = str(tmp_path / "webhook.db")
    for key, value in {
        "DATABASE_PATH": db_path, "PAYMENT_MODE": "mercadopago", "PRICE_BRL": "19.90",
        "GOOGLE_ADS_TAG_ID": "AW-12345", "GOOGLE_ADS_CONVERSION_LABEL": "conversion_test",
        "MP_WEBHOOK_SECRET": "test_webhook", "SITE_URL": "https://checkout.example",
    }.items():
        monkeypatch.setenv(key, value)
    get_settings.cache_clear()
    rate_limiter.reset()
    payment = {"id": "987654", "status": "approved", "transaction_amount": 19.90}

    async def charge(settings, *, order_id, payer_email):
        payment["external_reference"] = order_id
        return PixChargeResult("mercadopago", "987654", "codigo-pix", "",
                               (datetime.now(timezone.utc) + timedelta(hours=1)).isoformat())

    async def fetch(settings, payment_id):
        assert payment_id == "987654"
        return payment

    monkeypatch.setattr("app.main.create_pix_payment", charge)
    monkeypatch.setattr("app.main.fetch_mercadopago_payment", fetch)
    try:
        with TestClient(create_app(), base_url="https://checkout.example") as site:
            response = site.post("/api/orders", json=_valid_order_payload())
            assert "Secure" in response.headers["set-cookie"]
            token = response.json()["token"]
            sig = hmac.new(b"test_webhook", b"id:987654;request-id:req;ts:100;", hashlib.sha256).hexdigest()
            for _ in range(2):
                result = site.post("/api/webhooks/mercadopago?type=payment&data.id=987654",
                                   headers={"x-signature": f"ts=100,v1={sig}", "x-request-id": "req"})
                assert result.json()["status"] == "ok"
            assert event_counts(db_path)["payment_approved"] == 1
            order = db.get_order_by_token(db_path, token)
            assert order["conversion_fired"] == 0 and order["download_count"] == 0
            recovery = site.get("/api/recovery").json()
            assert recovery["conversion"] == {"sendTo": "AW-12345/conversion_test",
                                                "transactionId": "987654", "value": 19.9}
            page = site.get(response.json()["order_url"])
            assert page.headers["referrer-policy"] == "no-referrer"
            assert token not in page.text.split("</head>")[0]
            assert "send_page_view: false" in page.text
            site.post(f"/api/orders/{token}/conversion-tracked").raise_for_status()
            assert "conversion" not in site.get("/api/recovery").json()
            assert event_counts(db_path)["payment_approved"] == 1
    finally:
        get_settings.cache_clear()
