(function () {
  "use strict";

  const byId = (id) => document.getElementById(id);
  const orderPath = (token) => "/pedido/" + encodeURIComponent(token);
  const apiPath = (token) => "/api/orders/" + encodeURIComponent(token);
  const pendingText = "Aguardando confirmação do pagamento…";
  const expiredText = "Este Pix expirou. Se já pagou, confira o pedido antes de gerar outro código.";

  // A aprovação é registrada no servidor. Aqui só confirmamos que a tag processou
  // o evento. O callback não comprova atribuição da compra pelo Google Ads.
  function trackPurchase(token, purchase) {
    if (!token || !purchase || !purchase.sendTo || !purchase.transactionId) return;
    const transaction = String(purchase.transactionId);
    const value = Number(purchase.value);
    if (!Number.isFinite(value) || value <= 0) return;
    const key = "lp_tag_processed";
    let processed = false;
    try { processed = sessionStorage.getItem(key) === transaction; } catch (_) {}
    let acknowledged = false;
    let sending = false;

    async function acknowledge() {
      if (!processed || acknowledged || sending) return;
      sending = true;
      try {
        const response = await fetch(apiPath(token) + "/conversion-tracked", {
          method: "POST", keepalive: true,
        });
        if (response.ok) acknowledged = true;
      } catch (_) {
        // Uma nova abertura do pedido recupera a confirmação pendente.
      } finally {
        sending = false;
      }
    }

    window.addEventListener("online", acknowledge);
    if (processed) {
      acknowledge();
      return;
    }
    if (typeof window.gtag !== "function") return;
    try {
      window.gtag("event", "conversion", {
        send_to: purchase.sendTo,
        transaction_id: transaction,
        value,
        currency: "BRL",
        page_location: location.origin + "/pedido/confirmado",
        page_referrer: location.origin + "/",
        event_callback: function () {
          if (processed) return;
          processed = true;
          try { sessionStorage.setItem(key, transaction); } catch (_) {}
          acknowledge();
        },
      });
    } catch (_) {
      // Uma tag bloqueada ou defeituosa nunca impede o acesso aos documentos.
    }
  }

  function setupCopy(button, input, status) {
    if (!button || !input) return;
    const original = button.textContent;
    let reset;
    button.addEventListener("click", async function () {
      if (!input.value) return;
      try {
        await navigator.clipboard.writeText(input.value);
        button.textContent = "Copiado!";
        clearTimeout(reset);
        reset = setTimeout(() => { button.textContent = original; }, 2500);
      } catch (_) {
        input.focus();
        input.select();
        input.setSelectionRange(0, input.value.length);
        status.textContent = "Código selecionado. Use a opção Copiar do seu celular.";
      }
    });
  }

  // Uma única consulta por vez. Pausa fora da aba e revalida ao voltar do banco.
  function watchPayment(token, status, checkButton, onPaid, onExpired, onMissing) {
    let timer;
    let stopped = false;
    let checking = false;
    let expired = false;
    let failures = 0;
    let attempts = 0;
    function stop() {
      stopped = true;
      clearTimeout(timer);
      document.removeEventListener("visibilitychange", resume);
      window.removeEventListener("pageshow", resume);
      window.removeEventListener("online", resume);
      checkButton.removeEventListener("click", manual);
    }
    function resume() {
      if (!document.hidden) check(false);
    }
    function manual() { check(true); }

    async function check(manualCheck) {
      if (stopped || checking || document.hidden) return;
      clearTimeout(timer);
      checking = true;
      checkButton.disabled = true;
      if (manualCheck) status.textContent = "Conferindo seu pagamento…";
      const controller = new AbortController();
      const timeout = setTimeout(() => controller.abort(), 20000);
      try {
        const response = await fetch(apiPath(token) + "/status", {
          cache: "no-store", signal: controller.signal,
        });
        if (stopped) return;
        if (response.status === 404) {
          stop();
          onMissing();
          return;
        }
        if (!response.ok) throw new Error("status");
        const data = await response.json();
        if (stopped) return;
        if (data.status === "approved") {
          stop();
          status.textContent = "Pagamento confirmado! Abrindo os documentos…";
          onPaid();
          return;
        }
        if (data.status === "expired") {
          if (!expired) onExpired();
          expired = true;
          status.textContent = expiredText;
        } else if (manualCheck || failures) {
          status.textContent = "Pagamento ainda não confirmado. Aguarde um pouco, sem pagar de novo.";
        }
        failures = 0;
      } catch (_) {
        failures++;
        if (!stopped) status.textContent = "Sem confirmação por enquanto. Confira sua conexão e toque em Já paguei.";
      } finally {
        clearTimeout(timeout);
        checking = false;
        if (!stopped) {
          checkButton.disabled = false;
          attempts++;
          if (!document.hidden && !expired) {
            const delay = failures ? Math.min(60000, 5000 * 2 ** failures) : (attempts > 60 ? 20000 : 5500);
            timer = setTimeout(resume, delay);
          }
        }
      }
    }
    document.addEventListener("visibilitychange", resume);
    window.addEventListener("pageshow", resume);
    window.addEventListener("online", resume);
    checkButton.addEventListener("click", manual);
    resume();
    return stop;
  }

  function setupMock(button, getToken, status) {
    if (!button) return;
    button.addEventListener("click", async function () {
      const token = getToken();
      if (!token || button.disabled) return;
      button.disabled = true;
      try {
        const res = await fetch("/api/mock/orders/" + encodeURIComponent(token) + "/approve", { method: "POST" });
        if (!res.ok) throw new Error("mock");
        location.assign(orderPath(token));
      } catch (_) {
        status.textContent = "Falha ao simular o pagamento. Tente novamente.";
        button.disabled = false;
      }
    });
  }

  const orderToken = document.body.dataset.orderToken;
  if (orderToken) {
    if (document.body.dataset.orderStatus === "approved") {
      const card = document.querySelector("[data-gads-send-to]");
      if (card) trackPurchase(orderToken, {
        sendTo: card.dataset.gadsSendTo,
        transactionId: card.dataset.gadsTransactionId,
        value: card.dataset.gadsValue,
      });
      return;
    }
    const status = byId("order-status-text");
    const button = byId("order-check-btn");
    setupCopy(byId("order-copy-btn"), byId("order-pix-code"), status);
    setupMock(byId("order-mock-approve-btn"), () => orderToken, status);
    function hideCharge() {
      document.querySelectorAll(".pix-copy-box, .pix-qr-wrapper, .mock-box, .spinner")
        .forEach((el) => el.classList.add("hidden"));
      document.querySelector(".order-card h1").textContent = "Confira a situação do pagamento";
      document.querySelector(".status-badge").textContent = "Pix expirado";
    }
    watchPayment(orderToken, status, button, () => location.reload(), hideCharge, () => {
      hideCharge();
      status.textContent = "Este pedido não está mais disponível.";
    });
    return;
  }

  const modal = byId("pix-modal");
  if (!modal) return;
  const banner = byId("payment-recovery");
  const recoveryText = byId("recovery-status");
  const link = byId("recovery-link");
  const reopen = byId("recovery-reopen");
  const status = byId("pix-status-text");
  const code = byId("pix-code-input");
  const qr = byId("pix-qr-image");
  const check = byId("pix-check-btn");
  let active = null;
  let stopWatching = null;
  let revision = 0;
  let previousFocus = null;

  function closeModal() {
    if (modal.classList.contains("hidden")) return;
    modal.classList.add("hidden");
    document.body.classList.remove("pix-open");
    document.querySelectorAll("body > header, body > main, body > footer, .mobile-sticky-bar")
      .forEach((el) => { el.inert = false; });
    if (previousFocus && previousFocus.isConnected) previousFocus.focus({ preventScroll: true });
    // Fechar o modal não cancela o acompanhamento do pedido.
  }

  function openModal() {
    if (!active || active.status !== "pending") return;
    previousFocus = document.activeElement;
    code.value = active.qr_code || "";
    qr.closest(".pix-qr-wrapper").classList.toggle("hidden", !active.qr_code_base64);
    if (active.qr_code_base64) qr.src = active.qr_code_base64;
    else qr.removeAttribute("src");
    byId("pix-order-link").href = orderPath(active.token);
    byId("pix-amount-label").textContent = active.amount_formatted;
    byId("mock-approve-box").classList.toggle("hidden", active.payment_mode !== "mock");
    modal.classList.remove("hidden");
    document.body.classList.add("pix-open");
    document.querySelectorAll("body > header, body > main, body > footer, .mobile-sticky-bar")
      .forEach((el) => { el.inert = true; });
    modal.querySelector(".modal-dialog").scrollTop = 0;
    byId("pix-copy-btn").focus({ preventScroll: true });
  }

  function clearOrder() {
    revision++;
    if (stopWatching) stopWatching();
    stopWatching = null;
    closeModal();
    active = null;
    code.value = "";
    qr.removeAttribute("src");
    link.removeAttribute("href");
    byId("pix-order-link").removeAttribute("href");
    banner.classList.add("hidden");
  }

  function displayOrder(data, open) {
    clearOrder();
    active = data;
    banner.classList.remove("hidden");
    link.href = orderPath(data.token);
    link.textContent = data.status === "approved" ? "Baixar meus PDFs" : "Abrir pedido";
    reopen.classList.toggle("hidden", data.status !== "pending");
    if (data.status === "approved") {
      recoveryText.textContent = "Pix confirmado. Seus documentos estão disponíveis.";
      if (open) location.assign(link.href);
      else trackPurchase(data.token, data.conversion);
      return;
    }
    if (data.status === "expired") {
      recoveryText.textContent = expiredText;
      return;
    }
    recoveryText.textContent = "Você tem um Pix pendente de " + data.amount_formatted + ". Retome o pedido sem gerar outra cobrança.";
    status.textContent = pendingText;
    check.disabled = false;
    stopWatching = watchPayment(data.token, status, check, () => {
      location.assign(orderPath(data.token));
    }, () => {
      active.status = "expired";
      reopen.classList.add("hidden");
      recoveryText.textContent = expiredText;
      returnToOrder();
    }, clearOrder);
    if (open) openModal();
  }

  function returnToOrder() {
    closeModal();
    banner.focus({ preventScroll: true });
    banner.scrollIntoView({ block: "start", behavior: "instant" });
  }
  byId("pix-modal-close").addEventListener("click", returnToOrder);
  byId("pix-modal-backdrop").addEventListener("click", returnToOrder);
  modal.addEventListener("keydown", (event) => {
    if (event.key === "Escape") returnToOrder();
  });
  setupCopy(byId("pix-copy-btn"), code, status);
  setupMock(byId("mock-approve-btn"), () => active?.token, status);
  reopen.addEventListener("click", openModal);
  byId("recovery-dismiss").addEventListener("click", async function () {
    const current = revision;
    try {
      const response = await fetch("/api/recovery", { method: "DELETE" });
      if (!response.ok) throw new Error("recovery");
      if (revision === current) clearOrder();
    } catch (_) {
      recoveryText.textContent = "Não foi possível esquecer o pedido. Tente novamente.";
    }
  });

  async function recover() {
    const current = revision;
    try {
      const res = await fetch("/api/recovery", { cache: "no-store" });
      if (res.status === 204) {
        if (revision === current) clearOrder();
        return;
      }
      if (!res.ok) return;
      const data = await res.json();
      if (revision === current) displayOrder(data, false);
    } catch (_) {
      // Os documentos continuam disponíveis pelo link direto do pedido.
    }
  }
  document.addEventListener("pix-created", (event) => {
    displayOrder(event.detail, true);
    event.preventDefault();
  });
  window.addEventListener("pageshow", (event) => { if (event.persisted) recover(); });
  window.addEventListener("online", () => { if (!active) recover(); });
  recover();
})();
