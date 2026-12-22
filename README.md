# LocaçãoPronta — Gerador de Contrato de Locação Residencial (Lei nº 8.245/1991)

MVP completo e enxuto para venda por pagamento único via Pix (**R$ 19,90**, sem cadastro e sem assinatura) de **Contrato de Locação Residencial + Termo de Vistoria Inicial + Recibo de Aluguel Mensal** em PDF A4 pronto para assinatura.

---

## 1. Como rodar localmente (Modo Mock)

### Opção A — Docker Compose (recomendado)
```bash
docker compose up --build
```
Acesse `http://localhost:8000`.

### Opção B — Python 3.12 local
```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
uvicorn app.main:app --reload --port 8000
```
Em `PAYMENT_MODE=mock`, após preencher as 4 etapas e clicar em **Gerar Pacote Completo**, o modal Pix exibe o botão discreto **Simular pagamento aprovado (modo teste)** para liberar os PDFs reais imediatamente.

---

## 2. Como rodar os testes automatizados (`pytest`)

```bash
pytest -v
```
A suíte valida:
- Saúde do SQLite (`GET /health`), `robots.txt`, `sitemap.xml` e cabeçalhos de segurança (`CSP`, `X-Frame-Options`, `nosniff`);
- Validação algorítmica de CPF/CNPJ, CEP, valor por extenso e limite legal de caução (≤ 3× aluguel, Art. 38, § 2º);
- Paywall server-side na prévia (apenas cláusulas 1ª a 3ª) e bloqueio `403` em downloads de pedidos não aprovados;
- Aprovação em modo mock, geração real de PDFs A4 via WeasyPrint (`bundle`, `contract`, `inspection`, `receipt`);
- Hardening anti-SSRF/anti-LFI no `url_fetcher` do WeasyPrint, validação HMAC-SHA256 do Mercado Pago, dedupe de conversão Google Ads e purga automática LGPD (48h para `pending`/`expired` e 30 dias para `approved`).

---

## 3. Passo a passo de Deploy no Coolify (VPS Hetzner)

### Pré-requisito no Mercado Pago
Antes de ativar `PAYMENT_MODE=mercadopago`, verifique se a conta do Mercado Pago possui **ao menos uma Chave Pix ativa cadastrada** (sem chave Pix cadastrada, a API `/v1/payments` recusa a criação de cobranças Pix).

### Passo a passo no Coolify
1. **DNS:** no seu provedor de domínio, crie um **registro DNS tipo `A`** apontando o subdomínio escolhido (ex.: `contratos.seudominio.com.br`) para o IP público do seu VPS Hetzner.
2. **Novo recurso no Coolify:** crie uma nova Application conectada ao repositório Git deste projeto e selecione **Build Pack: Dockerfile**.
3. **Domínio e Porta:**
   - Configure o domínio com HTTPS: `https://contratos.seudominio.com.br`
   - Porta exposta (`Ports Exposes`): `8000`
4. **Volume Persistente (obrigatório para SQLite):**
   - Em **Storages**, adicione um Persistent Storage montado em `/app/data` (onde ficará `/app/data/app.db`).
5. **Healthcheck:**
   - Path: `/health` (verifica `SELECT 1` no SQLite e retorna `{"status":"ok"}` HTTP `200`).
6. **Variáveis de Ambiente (Environment Variables):**
   - `BRAND_NAME=LocaçãoPronta`
   - `SITE_URL=https://contratos.seudominio.com.br`
   - `SUPPORT_EMAIL=contato@seudominio.com.br`
   - `PRICE_BRL=19.90`
   - `PAYMENT_MODE=mercadopago`
   - `MP_ACCESS_TOKEN=<seu_access_token_de_producao>`
   - `MP_WEBHOOK_SECRET=<chave_secreta_do_webhook>`
   - `DATABASE_PATH=/app/data/app.db`
   - `DATA_RETENTION_DAYS=30`
   - `PORT=8000`
   - *(Opcional)* `GOOGLE_ADS_TAG_ID=AW-XXXXXXXXX`
   - *(Opcional)* `GOOGLE_ADS_CONVERSION_LABEL=XXXXXXXX`
7. **Webhook no Mercado Pago:**
   - No Painel de Desenvolvedores do Mercado Pago → **Webhooks**, cadastre:
     - URL de produção: `https://contratos.seudominio.com.br/api/webhooks/mercadopago`
     - Eventos: **Pagamentos (`payment`)**
   - Copie a assinatura secreta gerada e cole em `MP_WEBHOOK_SECRET` no Coolify.
8. **Deploy:** clique em **Deploy** e valide `https://contratos.seudominio.com.br/health`.
