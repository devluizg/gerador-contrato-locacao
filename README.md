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

## 4. Retomada de pagamento

O último pedido criado pode ser retomado por até 48 horas no mesmo navegador. A aplicação guarda o acesso em um cookie restrito a `/api`, com `HttpOnly`, `SameSite=Strict` e `Secure` em produção. Mantenha HTTPS e o volume SQLite persistente. Esse prazo não amplia a validade do código Pix.

- Fechar o modal mantém a consulta de pagamento. Ao voltar do app do banco, a página consulta novamente o servidor. O botão **Já paguei** faz a mesma verificação, sem alterar o estado do pedido por conta própria.
- A opção **Retomar Pix** reabre a cobrança pendente. Reenviar os mesmos dados no mesmo navegador reutiliza o último pedido pendente válido ou aprovado. Um código expirado não é oferecido para pagamento. A confirmação tardia ainda pode ser reconhecida.
- Se o pagamento já tiver sido aprovado, a página inicial oferece acesso aos PDFs. **Esquecer neste dispositivo** remove o atalho. O link individual continua válido durante a retenção do pedido. Mantenha esse link privado. **Limpar campos** apaga o rascunho separadamente.
- Em outro aparelho, após remover os cookies ou para acessar pedidos mais antigos, é necessário o link original. A atualização não cria cookies retroativamente para pedidos anteriores.

## 5. Funil e conferência de conversões

A inicialização cria a tabela `funnel_events` e adiciona a coluna opcional `orders.funnel_id` ao SQLite existente. Não é necessário recriar o banco. Os eventos passam a ser coletados com a nova versão. As etapas anteriores de pedidos antigos não são inferidas.

Na raiz do projeto ou dentro do contêiner, com o mesmo `DATABASE_PATH` da aplicação, execute o relatório somente de leitura. Para obter todos os registros ainda disponíveis, omita as datas.

```bash
python -m app.funnel
python -m app.funnel --from 2026-12-22 --to 2026-12-23
```

As duas datas são inclusivas, no horário de Brasília. A primeira parte conta preenchimentos distintos por etapa ocorrida no período. Um preenchimento iniciado na véspera pode avançar hoje. A segunda parte considera pedidos aprovados no período e mostra a situação atual da marca da tag e dos downloads. Inclui todas as origens de tráfego e, em bancos de teste, pedidos simulados.

| Evento | Quando ocorre |
| --- | --- |
| `form_started` | Primeira edição ou avanço com dados válidos de um rascunho |
| `step_1_completed`, `step_2_completed`, `step_3_completed` | Avanço após validar partes, imóvel e valores, respectivamente |
| `checkout_started` | Área de pagamento visível na última etapa, interação com ela ou tentativa de envio |
| `pix_generated` | Servidor registra a cobrança com código Pix |
| `pix_failed` | Falha na criação da cobrança pelo provedor |
| `payment_approved` | Servidor confirma o pagamento, inclusive por webhook sem o navegador aberto |
| `pdf_downloaded` | Servidor gera e serve o primeiro PDF de um pedido pago. Não comprova que o cliente salvou o arquivo |

O navegador envia apenas a etapa e um UUID aleatório, sem cookies, referências de navegação ou dados do contrato. O banco guarda a primeira ocorrência por preenchimento e evento. O UUID é associado ao pedido, expira no navegador após 48 horas e é renovado ao limpar os campos ou iniciar uma edição após criar um pedido. Os eventos seguem a limpeza diária de `DATA_RETENTION_DAYS`. Um funil pode registrar uma falha e depois uma cobrança bem-sucedida.

Apenas a compra é comunicada à tag de conversão já configurada. O valor vem do pedido aprovado e o mesmo `transaction_id` é reutilizado nas tentativas. Desde esta versão, `conversion_fired = 1` indica o retorno de processamento da tag no navegador. Essa marca não garante atribuição pelo Google Ads. Se a tag for bloqueada, o pedido pago continua disponível e a conversão pode ser tentada na reabertura do pedido ou na recuperação pela página inicial. Se o comprador nunca voltar, a venda fica registrada internamente pelo webhook, sem envio da conversão por um servidor externo.

### Teste de navegador opcional

Com Playwright e Chromium já instalados no ambiente de desenvolvimento, execute o comando abaixo. A suíte usa um banco temporário, intercepta as requisições no próprio processo e simula tanto o Pix quanto o retorno da tag. Não exige credenciais reais.

```bash
RUN_BROWSER_TESTS=1 python -m pytest -q tests/test_mobile_checkout.py
```
