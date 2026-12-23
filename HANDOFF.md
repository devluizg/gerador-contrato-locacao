# Handoff Consolidado: Sistema + Google Ads — LocaçãoPronta

**Data:** 22 de dezembro de 2026  
**URL de Produção:** `https://contratos.simuladoapp.com.br`  
**Repositório:** `/home/luiz/gerador-contrato-locacao` (`https://github.com/devluizg/gerador-contrato-locacao`)  
**Status Atual:** Aplicação em produção no Coolify (Hetzner), tag Google Ads + CSP corrigidos, campanha publicada no Google Ads com palavras-chave negativas aplicadas, aguardando aprovação/entrega inicial nas próximas horas.

---

## 1. O que foi construído no Site e Infraestrutura

### 1.1 Stack e Arquitetura
- **Backend:** Python 3.12 + FastAPI + Uvicorn + Pydantic v2 + Jinja2 (`autoescape=True`) + `httpx` (REST direto para Mercado Pago).
- **Banco de Dados:** SQLite (`WAL`, `busy_timeout=5000`) persistido em `/app/data/app.db`.
- **Geração de PDF:** WeasyPrint com `Liberation Serif`, layout A4 (`18mm`), numeração `Página X de Y`, `safe_url_fetcher` anti-SSRF/anti-LFI e zero marca d'água promocional.
- **Frontend:** HTML5 semântico + CSS3 editorial legal-tech (`#F8FAFC`, `#0F172A`, `#1E3A5F`, `#059669`) + JavaScript vanilla (sem build step), split-screen `52% / 48%` no desktop e barra flutuante fixa no mobile (`< 1024px`), com autosave em `localStorage`.
- **Deploy:** `Dockerfile` (`python:3.12-slim`, usuário não-root `appuser`, `HEALTHCHECK` em `/health`, `--proxy-headers`) no Coolify (VPS Hetzner).

### 1.2 Fluxo Funcional e Jurídico (Lei nº 8.245/1991)
1. **Etapa 1 — Partes (Locador e Locatário):** seletor PF (CPF) / PJ (CNPJ) com máscara e validação real de dígitos verificadores.
2. **Etapa 2 — Imóvel:** busca automática de CEP via ViaCEP (timeout de 3s, sem travar preenchimento manual), garagem, mobília (`Não mobiliado` / `Semimobiliado` / `Mobiliado`) e política de pets (`Permitido` / `Permitido com regras` / `Não permitido`).
3. **Etapa 3 — Valores, Prazo e Regras:** cálculo imediato de valor por extenso e data de término, dia de vencimento (1–31), forma de pagamento + Chave Pix opcional, prazo padrão de 30 meses (art. 46), índice de reajuste (`IPCA`, `IGP-M`, `INPC`), responsabilidade de IPTU e Condomínio ordinário (ressalva expressa de despesas extraordinárias pelo Locador, art. 22, X), multa/juros no padrão BR (`10%`, `1%`) e foro pré-preenchido com `Cidade/UF`.
4. **Etapa 4 — Garantia (Art. 37) e Vistoria:** seleção exclusiva entre *Sem garantia*, *Caução em dinheiro* (validada no frontend e Pydantic até 3× o aluguel, art. 38, § 2º), *Fiador* (com cônjuge opcional, matrícula sanitizada e regra de 120 dias do art. 40, X), *Seguro-fiança* e *Título de capitalização*, além do modo do Termo de Vistoria (*em branco* ou *com observações iniciais* + medidores) e aceite obrigatório dos Termos/LGPD + `payer_email`.

### 1.3 Pacote de PDFs Gerado (5 Páginas A4)
- **Contrato de Locação Residencial (3 páginas):** 12 cláusulas completas conforme Lei nº 8.245/1991 (incluindo art. 4º, parágrafo único; arts. 27 e 28; assinatura eletrônica MP nº 2.200-2/2001 e Lei nº 14.063/2020) + bloco de assinaturas e 2 testemunhas.
- **Termo de Vistoria Inicial (1 página):** checklist por ambiente (Sala, Cozinha, Dormitório 1, Dormitório 2, Banheiro(s), Área de Serviço, Área Externa/Garagem), medidores (Energia, Água, Gás), entrega de chaves e assinaturas.
- **Recibo de Aluguel Mensal (1 página):** pré-preenchido com partes, CPF/CNPJ, endereço, valor base em R$ e por extenso, discriminação de aluguel/condomínio/IPTU/outros e assinatura do Locador.

### 1.4 Pagamento Pix (Mercado Pago), Segurança e LGPD
- **Mercado Pago (`PAYMENT_MODE=mercadopago`):** usa `/v1/payments` (`POST` com `X-Idempotency-Key` e preço fixo `PRICE_BRL=19.90` lido exclusivamente do servidor).
- **Confirmação:** webhook `POST /api/webhooks/mercadopago` com validação HMAC-SHA256 (`MP_WEBHOOK_SECRET`) + consulta ativa `GET /v1/payments/{id}` validando `status == "approved"`, `external_reference` e valor exato, além de polling fallback em `GET /api/orders/{token}/status` (intervalo mínimo de 5s).
- **Paywall:** `POST /api/preview` retorna apenas cabeçalho, partes e Cláusulas 1ª a 3ª (anti-XSS); `GET /api/orders/{token}/pdf/{doc_type}` retorna `403` enquanto `status != "approved"`.
- **Modo Mock:** rota `POST /api/mock/orders/{token}/approve` retorna `404` quando `PAYMENT_MODE != "mock"`.
- **LGPD e Observabilidade:** rate limit em memória por IP, headers de segurança (`CSP`, `X-Frame-Options: DENY`, `nosniff`), `robots.txt` bloqueando `/pedido/` e `/api/`, `sitemap.xml`, `/health` (`SELECT 1`), e purga automática de pedidos (`48h` para `pending`/`expired` e `30 dias` para `approved`).
- **Testes:** suíte `tests/test_app.py` com **15/15 testes passando**.

---

## 2. Rastreamento Google Ads Implementado no Site

- **Variáveis de runtime no Coolify:**
  - `GOOGLE_ADS_TAG_ID=AW-18649485958`
  - `GOOGLE_ADS_CONVERSION_LABEL=p_ygCKC6tNIdEIal4rxF`
  - `PRICE_BRL=19.90`
- **Tag Base (`gtag.js`):** injetada no `<head>` de todas as páginas HTML (`/`, `/termos`, `/privacidade`, `/pedido/{token}`) via `app/templates/partials/google_tag.html` com validação regex em `app/config.py`.
- **Evento de Conversão (Pix Aprovado):** disparado exclusivamente na página `/pedido/{token}` quando `order.status == "approved"` e `order.conversion_fired == 0`, enviando `send_to: AW-18649485958/p_ygCKC6tNIdEIal4rxF`, `value: 19.90`, `currency: 'BRL'` e `transaction_id`, com trava dupla contra duplicação (`localStorage` + `POST /api/orders/{token}/conversion-tracked`).
- **CSP (`app/main.py`):** atualizado para liberar `https://www.googletagmanager.com`, `https://www.googleadservices.com`, `https://googleads.g.doubleclick.net`, `https://www.google.com`, `https://www.google.com.br` em `script-src`/`script-src-elem`, `https://bid.g.doubleclick.net` em `frame-src`, e domínios de mensuração em `img-src` e `connect-src` (sem `unsafe-eval`).

---

## 3. Conta e Estrutura da Campanha (Google Ads)

- **Conta Google Ads:** SimuladoApp (`750-156-5337`)
- **Nome da Campanha:** `LocacaoPronta - Pesquisa - Teste`
- **Tipo:** Rede de Pesquisa (apenas Pesquisa Google).
- **Redes Desativadas:** Parceiros de pesquisa e Rede de Display (ambas desmarcadas).
- **Objetivo:** Vendas.
- **Meta Principal:** Compras (`Compra Contrato LocacaoPronta` — valor R$ 19,90). *(Obs.: "Leads de chamada" ainda consta como padrão na conta, mas não impacta o lance atual por cliques; remover futuramente).*
- **Localização:** Brasil (Opção: *Presença: pessoas que estão nos locais incluídos ou que frequentam a área*).
- **Estratégia de Lances:** Maximizar cliques com **Limite de lance máximo de CPC em R$ 1,00**.
- **Orçamento Diário:** R$ 15,00/dia.
- **IA Max:** Desativada (Personalização de texto e Expansão de URL final desligadas).

---

## 4. Palavras-Chave e Anúncio Configurados

### Palavras-Chave Ativas (Correspondência de Frase)
```text
"gerar contrato de aluguel"
"fazer contrato de aluguel"
"gerador de contrato de aluguel"
"contrato de aluguel pronto"
"contrato de aluguel residencial"
"contrato de locação residencial"
"contrato de aluguel pdf"
"contrato de aluguel simples"
"fazer contrato de locação"
"gerar contrato de locação"
```

### Palavras-Chave Negativas (Nível da Campanha)
Bloqueadas para evitar cliques sem intenção de compra ou fora do escopo residencial:
```text
gratis, grátis, gratuito, gratuita, de graça, word, doc, docx, comercial, temporada, carro, veiculo, veículo, moto, garagem, salao, salão, festa, festas, equipamento, equipamentos, terreno, rural, loja, galpao, galpão, sublocacao, sublocação, rescisao, rescisão, distrato, cancelamento, quebra, reajuste, lei, inquilinato
```

### Anúncio Configurado
- **URL Final:** `https://contratos.simuladoapp.com.br`
- **Caminho de Exibição:** `/contrato/aluguel-pdf`
- **Títulos:**
  - `Contrato de Aluguel em PDF`
  - `Apenas R$ 19,90 via Pix`
  - `Gere seu Contrato em Minutos`
  - `Contrato + Vistoria + Recibo`
  - `Contrato Residencial Pronto`
  - `Preencha Online e Baixe PDF`
  - `Contrato de Locação em PDF`
  - `Contrato de Aluguel Simples`
- **Descrições:**
  - `Gere seu contrato de aluguel residencial em PDF pronto para imprimir. Apenas R$ 19,90.`
  - `Inclui contrato residencial, termo de vistoria e recibo. Pague via Pix e baixe na hora.`
  - `Preencha os dados online e receba o documento formatado em minutos. Sem mensalidade.`

---

## 5. Próximos Passos (Checklist para Retomada em Algumas Horas / 24h–48h)

- [ ] **Validar Checkout (Teste Rápido):** Acessar `https://contratos.simuladoapp.com.br` em aba anônima, conferir console sem bloqueios de CSP e gerar um QR Code Pix (sem pagar) para garantir R$ 19,90 e resposta da API do Mercado Pago.
- [ ] **Verificar Aprovação do Anúncio:** Em *Campanhas > Anúncios*, checar se o status mudou de *Em análise* para *Elegível* e se começou a gerar impressões.
- [ ] **Auditar Termos de Pesquisa (Prioridade Máxima):** Assim que houver os primeiros cliques, ir em *Insights e relatórios > Termos de pesquisa* e negativar imediatamente qualquer busca fora do perfil de compra.
- [ ] **Ajustar Teto de CPC (Apenas se necessário):** Se após 24h–48h de aprovação a campanha continuar com 0 impressões ou 0 cliques, aumentar o limite de CPC máximo de R$ 1,00 para R$ 1,30 ou R$ 1,50.
- [ ] **Limpar Metas da Conta (Sem urgência):** Acessar *Metas > Resumo* e remover *Leads de chamada* como meta padrão da conta, mantendo apenas *Compras* (R$ 19,90) para quando a campanha migrar para lances de conversão no futuro.
- [ ] **Acompanhar Crédito Promocional:** Conferir na aba de promoções do Google Ads o progresso do gasto inicial para desbloqueio do bônus.
