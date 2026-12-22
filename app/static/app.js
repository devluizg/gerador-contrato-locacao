(function () {
  "use strict";

  const DRAFT_KEY = "locacaopronta_draft_v2";

  function onlyDigits(str) {
    return (str || "").replace(/\D+/g, "");
  }

  function maskCpf(value) {
    const d = onlyDigits(value).slice(0, 11);
    return d
      .replace(/(\d{3})(\d)/, "$1.$2")
      .replace(/(\d{3})(\d)/, "$1.$2")
      .replace(/(\d{3})(\d{1,2})$/, "$1-$2");
  }

  function maskCnpj(value) {
    const d = onlyDigits(value).slice(0, 14);
    return d
      .replace(/^(\d{2})(\d)/, "$1.$2")
      .replace(/^(\d{2})\.(\d{3})(\d)/, "$1.$2.$3")
      .replace(/\.(\d{3})(\d)/, ".$1/$2")
      .replace(/(\d{4})(\d)/, "$1-$2");
  }

  function maskCpfCnpj(value, forcedType) {
    if (forcedType === "PF") return maskCpf(value);
    if (forcedType === "PJ") return maskCnpj(value);
    const d = onlyDigits(value).slice(0, 14);
    return d.length <= 11 ? maskCpf(d) : maskCnpj(d);
  }

  function maskCep(value) {
    const d = onlyDigits(value).slice(0, 8);
    return d.replace(/^(\d{5})(\d)/, "$1-$2");
  }

  function maskMoney(value) {
    const d = onlyDigits(value);
    if (!d) return "";
    const cents = parseInt(d, 10);
    const reais = Math.floor(cents / 100);
    const dec = String(cents % 100).padStart(2, "0");
    return reais.toLocaleString("pt-BR") + "," + dec;
  }

  function parseMoney(str) {
    if (!str) return 0;
    const cleaned = String(str).replace(/[^\d,.-]/g, "").replace(/\./g, "").replace(",", ".");
    const num = parseFloat(cleaned);
    return Number.isFinite(num) ? num : 0;
  }

  function isValidCpf(cpf) {
    const d = onlyDigits(cpf);
    if (d.length !== 11 || /^(\d)\1+$/.test(d)) return false;
    let sum = 0;
    for (let i = 0; i < 9; i++) sum += parseInt(d[i], 10) * (10 - i);
    let d1 = (sum * 10) % 11;
    if (d1 === 10) d1 = 0;
    if (d1 !== parseInt(d[9], 10)) return false;
    sum = 0;
    for (let i = 0; i < 10; i++) sum += parseInt(d[i], 10) * (11 - i);
    let d2 = (sum * 10) % 11;
    if (d2 === 10) d2 = 0;
    return d2 === parseInt(d[10], 10);
  }

  function isValidCnpj(cnpj) {
    const d = onlyDigits(cnpj);
    if (d.length !== 14 || /^(\d)\1+$/.test(d)) return false;
    const w1 = [5, 4, 3, 2, 9, 8, 7, 6, 5, 4, 3, 2];
    const w2 = [6, 5, 4, 3, 2, 9, 8, 7, 6, 5, 4, 3, 2];
    let s1 = 0;
    for (let i = 0; i < 12; i++) s1 += parseInt(d[i], 10) * w1[i];
    const d1 = s1 % 11 < 2 ? 0 : 11 - (s1 % 11);
    if (d1 !== parseInt(d[12], 10)) return false;
    let s2 = 0;
    for (let i = 0; i < 13; i++) s2 += parseInt(d[i], 10) * w2[i];
    const d2 = s2 % 11 < 2 ? 0 : 11 - (s2 % 11);
    return d2 === parseInt(d[13], 10);
  }

  // Valor por extenso em BRL no frontend (espelhamento imediato)
  const UNI = ["", "um", "dois", "três", "quatro", "cinco", "seis", "sete", "oito", "nove",
    "dez", "onze", "doze", "treze", "quatorze", "quinze", "dezesseis", "dezessete", "dezoito", "dezenove"];
  const DEZ = ["", "", "vinte", "trinta", "quarenta", "cinquenta", "sessenta", "setenta", "oitenta", "noventa"];
  const CEN = ["", "cento", "duzentos", "trezentos", "quatrocentos", "quinhentos", "seiscentos", "setecentos", "oitocentos", "novecentos"];

  function centenaExtenso(n) {
    if (n === 0) return "";
    if (n === 100) return "cem";
    const c = Math.floor(n / 100);
    const rest = n % 100;
    const parts = [];
    if (c > 0) parts.push(CEN[c]);
    if (rest > 0 && rest < 20) parts.push(UNI[rest]);
    else if (rest >= 20) {
      parts.push(DEZ[Math.floor(rest / 10)]);
      if (rest % 10 > 0) parts.push(UNI[rest % 10]);
    }
    return parts.join(" e ");
  }

  function inteiroExtenso(n) {
    if (n === 0) return "zero";
    const escalas = [["", ""], ["mil", "mil"], ["milhão", "milhões"]];
    const grupos = [];
    let t = n;
    while (t > 0) {
      grupos.push(t % 1000);
      t = Math.floor(t / 1000);
    }
    const partes = [];
    for (let i = grupos.length - 1; i >= 0; i--) {
      const val = grupos[i];
      if (!val) continue;
      if (i === 1 && val === 1) partes.push("mil");
      else if (i === 0) partes.push(centenaExtenso(val));
      else partes.push(centenaExtenso(val) + " " + (val === 1 ? escalas[i][0] : escalas[i][1]));
    }
    if (partes.length === 1) return partes[0];
    const ult = grupos[0];
    if (ult > 0 && (ult < 100 || ult % 100 === 0)) {
      return partes.slice(0, -1).join(", ") + " e " + partes[partes.length - 1];
    }
    return partes.join(", ");
  }

  function valorPorExtensoBRL(amount) {
    if (!Number.isFinite(amount) || amount <= 0) return "";
    const totalCents = Math.round(amount * 100);
    const reais = Math.floor(totalCents / 100);
    const cents = totalCents % 100;
    const partes = [];
    if (reais > 0) {
      partes.push(inteiroExtenso(reais) + (reais === 1 ? " real" : " reais"));
    }
    if (cents > 0) {
      partes.push(inteiroExtenso(cents) + (cents === 1 ? " centavo" : " centavos"));
    }
    return partes.join(" e ");
  }

  function copyToClipboard(text, btn) {
    if (!text) return;
    navigator.clipboard.writeText(text).then(function () {
      const original = btn.textContent;
      btn.textContent = "Copiado!";
      setTimeout(function () {
        btn.textContent = original;
      }, 2000);
    });
  }

  function trackPurchaseConversion({ sendTo, value, transactionId }) {
    if (!sendTo || !transactionId || typeof window.gtag !== "function") return;

    const storageKey = `gads_conv_sent_${transactionId}`;
    try {
      if (window.localStorage.getItem(storageKey) === "1") return;
    } catch (_) {
      // Segue sem bloquear caso localStorage esteja indisponível
    }

    const numericValue = Number(value);
    window.gtag("event", "conversion", {
      send_to: sendTo,
      value: Number.isFinite(numericValue) ? numericValue : 0,
      currency: "BRL",
      transaction_id: String(transactionId),
    });

    try {
      window.localStorage.setItem(storageKey, "1");
    } catch (_) {}
  }

  // Página de pedido aprovado (/pedido/{token}): dispara conversão 1x por transaction_id
  const approvedCard = document.querySelector("[data-gads-send-to]");
  if (approvedCard) {
    const sendTo = approvedCard.getAttribute("data-gads-send-to");
    const value = approvedCard.getAttribute("data-gads-value");
    const transactionId = approvedCard.getAttribute("data-gads-transaction-id");
    const convToken = approvedCard.getAttribute("data-gads-token");

    trackPurchaseConversion({ sendTo, value, transactionId });

    if (convToken) {
      fetch("/api/orders/" + encodeURIComponent(convToken) + "/conversion-tracked", {
        method: "POST",
        keepalive: true,
      }).catch(function () {});
    }
    return;
  }

  // Página de pedido pendente (/pedido/{token})
  const pendingCard = document.querySelector("[data-pending-token]");
  if (pendingCard) {
    const token = pendingCard.getAttribute("data-pending-token");
    const copyBtn = document.getElementById("order-copy-btn");
    const codeInput = document.getElementById("order-pix-code");
    if (copyBtn && codeInput) {
      copyBtn.addEventListener("click", function () {
        copyToClipboard(codeInput.value, copyBtn);
      });
    }
    const mockBtn = document.getElementById("order-mock-approve-btn");
    if (mockBtn) {
      mockBtn.addEventListener("click", async function () {
        mockBtn.disabled = true;
        mockBtn.textContent = "Aprovando...";
        const resp = await fetch("/api/mock/orders/" + encodeURIComponent(token) + "/approve", { method: "POST" });
        if (resp.ok) window.location.reload();
        else {
          mockBtn.disabled = false;
          mockBtn.textContent = "Simular pagamento aprovado (modo teste)";
        }
      });
    }
    setInterval(async function () {
      try {
        const resp = await fetch("/api/orders/" + encodeURIComponent(token) + "/status");
        if (!resp.ok) return;
        const data = await resp.json();
        if (data.status === "approved") window.location.reload();
      } catch (_err) {}
    }, 3000);
    return;
  }

  // Página principal
  const form = document.getElementById("contract-form");
  if (!form) return;

  const stepBtns = Array.from(document.querySelectorAll(".step-btn"));
  const stepPanels = Array.from(document.querySelectorAll(".form-step"));
  const progressLabel = document.getElementById("progress-label");
  const progressFill = document.getElementById("progress-fill");
  const previewContainer = document.getElementById("preview-container");
  const previewSection = document.getElementById("preview-section");
  const mobilePreviewBtn = document.getElementById("mobile-preview-btn");
  const mobileUnlockBtn = document.getElementById("mobile-unlock-btn");
  const errorBanner = document.getElementById("form-error-banner");
  const submitBtn = document.getElementById("submit-order-btn");

  const STEP_TITLES = {
    1: "Etapa 1 de 4 — Partes",
    2: "Etapa 2 de 4 — Imóvel",
    3: "Etapa 3 de 4 — Valores, Prazo e Regras",
    4: "Etapa 4 de 4 — Garantia e Vistoria",
  };

  let currentStep = 1;
  let previewTimer = null;
  let pollTimer = null;
  let activeOrderToken = null;
  let foroManuallyEdited = false;

  function getRadioVal(name) {
    const checked = form.querySelector('input[name="' + name + '"]:checked');
    return checked ? checked.value : "";
  }

  function showStep(stepNum) {
    currentStep = stepNum;
    stepPanels.forEach(function (panel) {
      panel.classList.toggle("active", Number(panel.dataset.stepPanel) === stepNum);
    });
    stepBtns.forEach(function (btn) {
      btn.classList.toggle("active", Number(btn.dataset.step) === stepNum);
    });
    if (progressLabel) progressLabel.textContent = STEP_TITLES[stepNum] || ("Etapa " + stepNum + " de 4");
    if (progressFill) progressFill.style.width = (stepNum * 25) + "%";
    window.scrollTo({ top: document.getElementById("gerador").offsetTop - 72, behavior: "smooth" });
  }

  // PF / PJ toggle para Locador e Locatário
  function syncPartyType(prefix) {
    const tipo = getRadioVal(prefix + ".tipo_pessoa") || "PF";
    const isPj = tipo === "PJ";
    document.querySelectorAll('[data-party-pf="' + prefix + '"]').forEach(function (el) {
      el.classList.toggle("hidden", isPj);
    });
    const nameLabel = document.getElementById(prefix + "_nome_label");
    const docLabel = document.getElementById(prefix + "_doc_label");
    const docInput = document.getElementById(prefix + "_documento");
    if (nameLabel) nameLabel.textContent = isPj ? "Razão Social *" : "Nome completo *";
    if (docLabel) docLabel.textContent = isPj ? "CNPJ *" : "CPF *";
    if (docInput) {
      docInput.placeholder = isPj ? "00.000.000/0000-00" : "000.000.000-00";
      docInput.value = maskCpfCnpj(docInput.value, tipo);
    }
  }

  form.querySelectorAll('input[name="locador.tipo_pessoa"]').forEach(function (r) {
    r.addEventListener("change", function () { syncPartyType("locador"); });
  });
  form.querySelectorAll('input[name="locatario.tipo_pessoa"]').forEach(function (r) {
    r.addEventListener("change", function () { syncPartyType("locatario"); });
  });

  // Garagem, Mobília, Pix, Garantia e Vistoria
  const garagemSelect = document.getElementById("imovel_tem_garagem");
  const garagemDescWrap = document.getElementById("garagem-desc-wrapper");
  function syncGaragem() {
    garagemDescWrap.classList.toggle("hidden", garagemSelect.value !== "true");
  }
  garagemSelect.addEventListener("change", syncGaragem);

  const mobiliaSelect = document.getElementById("imovel_mobilia_tipo");
  const mobiliaWrap = document.getElementById("mobilia-wrapper");
  function syncMobilia() {
    mobiliaWrap.classList.toggle("hidden", mobiliaSelect.value === "Não mobiliado");
  }
  mobiliaSelect.addEventListener("change", syncMobilia);

  const formaPgtoSelect = document.getElementById("forma_pagamento");
  const chavePixWrap = document.getElementById("chave-pix-wrapper");
  function syncFormaPgto() {
    chavePixWrap.classList.toggle("hidden", formaPgtoSelect.value !== "Pix");
  }
  formaPgtoSelect.addEventListener("change", syncFormaPgto);

  function syncGarantia() {
    const t = getRadioVal("garantia.tipo") || "caucao";
    document.getElementById("garantia-caucao-box").classList.toggle("hidden", t !== "caucao");
    document.getElementById("garantia-fiador-box").classList.toggle("hidden", t !== "fiador");
    document.getElementById("garantia-seguro-box").classList.toggle("hidden", t !== "seguro_fianca");
    document.getElementById("garantia-titulo-box").classList.toggle("hidden", t !== "titulo_capitalizacao");
  }
  form.querySelectorAll('input[name="garantia.tipo"]').forEach(function (r) {
    r.addEventListener("change", syncGarantia);
  });

  function syncVistoria() {
    const m = getRadioVal("vistoria.modo") || "em_branco";
    document.getElementById("vistoria-obs-box").classList.toggle("hidden", m !== "com_observacoes");
  }
  form.querySelectorAll('input[name="vistoria.modo"]').forEach(function (r) {
    r.addEventListener("change", syncVistoria);
  });

  // Auto-preenchimento do Foro com Cidade/UF do imóvel
  const cidadeInput = document.getElementById("imovel_cidade");
  const ufSelect = document.getElementById("imovel_uf");
  const foroInput = document.getElementById("foro_cidade");
  foroInput.addEventListener("input", function () {
    foroManuallyEdited = foroInput.value.trim().length > 0;
  });
  function syncForoFromImovel() {
    if (foroManuallyEdited) return;
    const c = cidadeInput.value.trim();
    const u = ufSelect.value.trim();
    if (c && u) foroInput.value = c + "/" + u;
  }
  cidadeInput.addEventListener("input", syncForoFromImovel);
  ufSelect.addEventListener("change", syncForoFromImovel);

  // ViaCEP opcional com timeout de 3s (nunca trava preenchimento manual)
  const cepInput = document.getElementById("imovel_cep");
  const cepStatus = document.getElementById("cep-status");
  let lastCepQueried = "";
  async function lookupViaCep() {
    const digits = onlyDigits(cepInput.value);
    if (digits.length !== 8 || digits === lastCepQueried) return;
    lastCepQueried = digits;
    cepStatus.textContent = "Consultando CEP...";
    const controller = new AbortController();
    const timer = setTimeout(function () { controller.abort(); }, 3000);
    try {
      const resp = await fetch("https://viacep.com.br/ws/" + digits + "/json/", { signal: controller.signal });
      clearTimeout(timer);
      if (!resp.ok) throw new Error("HTTP");
      const data = await resp.json();
      if (data.erro) {
        cepStatus.textContent = "CEP não localizado — preencha manualmente.";
        return;
      }
      if (data.logradouro && !form.elements["imovel.logradouro"].value) {
        form.elements["imovel.logradouro"].value = data.logradouro;
      }
      if (data.bairro && !form.elements["imovel.bairro"].value) {
        form.elements["imovel.bairro"].value = data.bairro;
      }
      if (data.localidade) {
        cidadeInput.value = data.localidade;
      }
      if (data.uf) {
        ufSelect.value = data.uf;
      }
      syncForoFromImovel();
      cepStatus.textContent = "Endereço preenchido via ViaCEP.";
      schedulePreview();
    } catch (_err) {
      clearTimeout(timer);
      cepStatus.textContent = "Busca indisponível — continue o preenchimento manual.";
    }
  }
  cepInput.addEventListener("input", function () {
    if (onlyDigits(cepInput.value).length === 8) lookupViaCep();
  });

  // Cálculos ao vivo: valor por extenso, data final e limite da caução
  const aluguelInput = document.getElementById("valor_aluguel");
  const aluguelExtensoEl = document.getElementById("aluguel-extenso-display");
  const caucaoInput = document.getElementById("valor_caucao");
  const caucaoHint = document.getElementById("caucao-limit-hint");
  const caucaoExtensoEl = document.getElementById("caucao-extenso-display");
  const prazoInput = document.getElementById("prazo_meses");
  const dataInicioInput = document.getElementById("data_inicio");
  const dataFimEl = document.getElementById("data-fim-display");

  function updateCalculatedHelpers() {
    const aluguel = parseMoney(aluguelInput.value);
    if (aluguel > 0) {
      aluguelExtensoEl.textContent = "Por extenso: " + valorPorExtensoBRL(aluguel);
      aluguelExtensoEl.classList.remove("hidden");
    } else {
      aluguelExtensoEl.classList.add("hidden");
    }

    const maxCaucao = aluguel * 3;
    const caucao = caucaoInput.value.trim() ? parseMoney(caucaoInput.value) : maxCaucao;
    if (aluguel > 0) {
      const maxFmt = maxCaucao.toLocaleString("pt-BR", { minimumFractionDigits: 2, maximumFractionDigits: 2 });
      if (caucaoInput.value.trim() && caucao > maxCaucao) {
        caucaoInput.classList.add("is-invalid");
        caucaoHint.classList.add("error-text");
        caucaoHint.textContent = "Limite legal excedido: máximo permitido é R$ " + maxFmt + " (3× aluguel, art. 38, § 2º).";
      } else {
        caucaoInput.classList.remove("is-invalid");
        caucaoHint.classList.remove("error-text");
        caucaoHint.textContent = "Máximo legal (3× aluguel): R$ " + maxFmt + ".";
      }
      if (caucao > 0) {
        const cFmt = caucao.toLocaleString("pt-BR", { minimumFractionDigits: 2, maximumFractionDigits: 2 });
        caucaoExtensoEl.textContent = "Caução: R$ " + cFmt + " (" + valorPorExtensoBRL(caucao) + ")";
        caucaoExtensoEl.classList.remove("hidden");
      } else {
        caucaoExtensoEl.classList.add("hidden");
      }
    } else {
      caucaoExtensoEl.classList.add("hidden");
    }

    if (dataInicioInput.value) {
      const parts = dataInicioInput.value.split("-").map(Number);
      const prazo = Math.max(1, Math.min(120, parseInt(prazoInput.value || "30", 10)));
      const d = new Date(parts[0], parts[1] - 1, parts[2]);
      d.setMonth(d.getMonth() + prazo);
      d.setDate(d.getDate() - 1);
      const dd = String(d.getDate()).padStart(2, "0");
      const mm = String(d.getMonth() + 1).padStart(2, "0");
      dataFimEl.textContent = "Término previsto: " + dd + "/" + mm + "/" + d.getFullYear();
    }
  }

  aluguelInput.addEventListener("input", updateCalculatedHelpers);
  caucaoInput.addEventListener("input", updateCalculatedHelpers);
  prazoInput.addEventListener("input", updateCalculatedHelpers);
  dataInicioInput.addEventListener("change", updateCalculatedHelpers);

  // Máscaras
  form.querySelectorAll("[data-mask]").forEach(function (el) {
    el.addEventListener("input", function () {
      const m = el.dataset.mask;
      if (m === "cpf_cnpj") {
        const prefix = el.id.startsWith("locador") ? "locador" : "locatario";
        el.value = maskCpfCnpj(el.value, getRadioVal(prefix + ".tipo_pessoa"));
      } else if (m === "cpf") {
        el.value = maskCpf(el.value);
      } else if (m === "cep") {
        el.value = maskCep(el.value);
      } else if (m === "money") {
        el.value = maskMoney(el.value);
      }
    });
  });

  // Validação por etapa
  function validateStep(stepNum) {
    const panel = document.querySelector('.form-step[data-step-panel="' + stepNum + '"]');
    if (!panel) return true;
    let valid = true;
    const inputs = panel.querySelectorAll("input[required], select[required]");
    inputs.forEach(function (el) {
      if (el.closest(".hidden")) return;
      el.classList.remove("is-invalid");
      if (el.type === "checkbox") {
        if (!el.checked) {
          el.classList.add("is-invalid");
          valid = false;
        }
      } else if (!el.value || !el.value.trim()) {
        el.classList.add("is-invalid");
        valid = false;
      } else if (el.dataset.mask === "cpf_cnpj") {
        const prefix = el.id.startsWith("locador") ? "locador" : "locatario";
        const tipo = getRadioVal(prefix + ".tipo_pessoa") || "PF";
        const ok = tipo === "PJ" ? isValidCnpj(el.value) : isValidCpf(el.value);
        if (!ok) {
          el.classList.add("is-invalid");
          valid = false;
        }
      } else if (el.dataset.mask === "cep" && onlyDigits(el.value).length !== 8) {
        el.classList.add("is-invalid");
        valid = false;
      } else if (el.id === "valor_aluguel" && parseMoney(el.value) <= 0) {
        el.classList.add("is-invalid");
        valid = false;
      }
    });

    if (stepNum === 4) {
      const garantiaTipo = getRadioVal("garantia.tipo");
      const aluguel = parseMoney(aluguelInput.value);
      caucaoInput.classList.remove("is-invalid");
      if (garantiaTipo === "caucao" && caucaoInput.value.trim()) {
        const c = parseMoney(caucaoInput.value);
        if (c > aluguel * 3 || c <= 0) {
          caucaoInput.classList.add("is-invalid");
          valid = false;
        }
      }
      if (garantiaTipo === "fiador") {
        const fNome = document.getElementById("fiador_nome");
        const fCpf = document.getElementById("fiador_cpf");
        const fEnd = document.getElementById("fiador_endereco");
        [fNome, fCpf, fEnd].forEach(function (el) { el.classList.remove("is-invalid"); });
        if (fNome.value.trim().length < 3) { fNome.classList.add("is-invalid"); valid = false; }
        if (!isValidCpf(fCpf.value)) { fCpf.classList.add("is-invalid"); valid = false; }
        if (fEnd.value.trim().length < 5) { fEnd.classList.add("is-invalid"); valid = false; }
      }
    }
    return valid;
  }

  stepBtns.forEach(function (btn) {
    btn.addEventListener("click", function () { showStep(Number(btn.dataset.step)); });
  });
  document.querySelectorAll("[data-next-step]").forEach(function (btn) {
    btn.addEventListener("click", function () {
      if (validateStep(currentStep)) showStep(Number(btn.dataset.nextStep));
    });
  });
  document.querySelectorAll("[data-prev-step]").forEach(function (btn) {
    btn.addEventListener("click", function () { showStep(Number(btn.dataset.prevStep)); });
  });

  function triggerCheckoutFlow() {
    for (let s = 1; s <= 4; s++) {
      if (!validateStep(s)) {
        showStep(s);
        showFormError("Preencha os campos obrigatórios destacados na etapa " + s + " para gerar o Pix.");
        return;
      }
    }
    showStep(4);
    if (typeof form.requestSubmit === "function") form.requestSubmit();
    else submitBtn.click();
  }

  if (previewContainer) {
    previewContainer.addEventListener("click", function (evt) {
      if (evt.target.closest("[data-trigger-checkout]")) triggerCheckoutFlow();
    });
  }
  if (mobilePreviewBtn && previewSection) {
    mobilePreviewBtn.addEventListener("click", function () {
      previewSection.scrollIntoView({ behavior: "smooth", block: "start" });
    });
  }
  if (mobileUnlockBtn) {
    mobileUnlockBtn.addEventListener("click", triggerCheckoutFlow);
  }

  // Autosave localStorage
  function saveDraft() {
    const data = {};
    form.querySelectorAll("input, select, textarea").forEach(function (el) {
      if (!el.name) return;
      if (el.type === "radio") {
        if (el.checked) data[el.name] = el.value;
      } else if (el.type === "checkbox") {
        data[el.name] = el.checked;
      } else {
        data[el.name] = el.value;
      }
    });
    try { localStorage.setItem(DRAFT_KEY, JSON.stringify(data)); } catch (_e) {}
  }

  function restoreDraft() {
    try {
      const raw = localStorage.getItem(DRAFT_KEY);
      if (raw) {
        const data = JSON.parse(raw);
        Object.keys(data).forEach(function (name) {
          const radios = form.querySelectorAll('input[type="radio"][name="' + name + '"]');
          if (radios.length > 0) {
            radios.forEach(function (r) { r.checked = r.value === data[name]; });
            return;
          }
          const el = form.querySelector('[name="' + name + '"]');
          if (!el) return;
          if (el.type === "checkbox") el.checked = Boolean(data[name]);
          else if (data[name] !== undefined && data[name] !== null) el.value = data[name];
        });
      }
    } catch (_e) {}
    syncPartyType("locador");
    syncPartyType("locatario");
    syncGaragem();
    syncMobilia();
    syncFormaPgto();
    syncGarantia();
    syncVistoria();
    syncForoFromImovel();
    updateCalculatedHelpers();
  }

  const clearDraftBtn = document.getElementById("clear-draft-btn");
  if (clearDraftBtn) {
    clearDraftBtn.addEventListener("click", function () {
      localStorage.removeItem(DRAFT_KEY);
      foroManuallyEdited = false;
      form.reset();
      restoreDraft();
      schedulePreview();
    });
  }

  // Prévia ao vivo com debounce
  function collectPreviewPayload() {
    return {
      locador_tipo_pessoa: getRadioVal("locador.tipo_pessoa") || "PF",
      locador_nome: form.elements["locador.nome"].value,
      locador_documento: form.elements["locador.documento"].value,
      locador_rg: form.elements["locador.rg"].value,
      locador_nacionalidade: form.elements["locador.nacionalidade"].value,
      locador_estado_civil: form.elements["locador.estado_civil"].value,
      locador_profissao: form.elements["locador.profissao"].value,
      locador_endereco: form.elements["locador.endereco"].value,
      locatario_tipo_pessoa: getRadioVal("locatario.tipo_pessoa") || "PF",
      locatario_nome: form.elements["locatario.nome"].value,
      locatario_documento: form.elements["locatario.documento"].value,
      locatario_rg: form.elements["locatario.rg"].value,
      locatario_nacionalidade: form.elements["locatario.nacionalidade"].value,
      locatario_estado_civil: form.elements["locatario.estado_civil"].value,
      locatario_profissao: form.elements["locatario.profissao"].value,
      locatario_endereco: form.elements["locatario.endereco"].value,
      imovel_tipo: form.elements["imovel.tipo_imovel"].value,
      imovel_logradouro: form.elements["imovel.logradouro"].value,
      imovel_numero: form.elements["imovel.numero"].value,
      imovel_complemento: form.elements["imovel.complemento"].value,
      imovel_bairro: form.elements["imovel.bairro"].value,
      imovel_cidade: form.elements["imovel.cidade"].value,
      imovel_uf: form.elements["imovel.uf"].value,
      imovel_cep: form.elements["imovel.cep"].value,
      valor_aluguel: form.elements["condicoes.valor_aluguel"].value,
      valor_condominio: form.elements["condicoes.valor_condominio"].value,
      valor_iptu: form.elements["condicoes.valor_iptu"].value,
      iptu_responsavel: form.elements["condicoes.iptu_responsavel"].value,
      condominio_responsavel: form.elements["condicoes.condominio_responsavel"].value,
      dia_vencimento: parseInt(form.elements["condicoes.dia_vencimento"].value || "10", 10),
      prazo_meses: parseInt(form.elements["condicoes.prazo_meses"].value || "30", 10),
      data_inicio: form.elements["condicoes.data_inicio"].value,
      indice_reajuste: form.elements["condicoes.indice_reajuste"].value,
      forma_pagamento: form.elements["condicoes.forma_pagamento"].value,
      chave_pix: form.elements["condicoes.chave_pix"].value,
      garantia_tipo: getRadioVal("garantia.tipo") || "caucao",
      valor_caucao: form.elements["garantia.valor_caucao"].value,
    };
  }

  async function refreshPreview() {
    try {
      const resp = await fetch("/api/preview", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(collectPreviewPayload()),
      });
      if (resp.ok) previewContainer.innerHTML = await resp.text();
    } catch (_err) {}
  }

  function schedulePreview() {
    saveDraft();
    clearTimeout(previewTimer);
    previewTimer = setTimeout(refreshPreview, 280);
  }

  form.addEventListener("input", schedulePreview);
  form.addEventListener("change", schedulePreview);

  function buildOrderPayload() {
    const caucaoRaw = form.elements["garantia.valor_caucao"].value.trim();
    const tituloValRaw = form.elements["garantia.titulo_valor"].value.trim();
    const temGaragem = form.elements["imovel.tem_garagem"].value === "true";

    return {
      locador: {
        tipo_pessoa: getRadioVal("locador.tipo_pessoa") || "PF",
        nome: form.elements["locador.nome"].value,
        documento: form.elements["locador.documento"].value,
        rg: form.elements["locador.rg"].value,
        nacionalidade: form.elements["locador.nacionalidade"].value || "brasileiro(a)",
        estado_civil: form.elements["locador.estado_civil"].value,
        profissao: form.elements["locador.profissao"].value,
        endereco: form.elements["locador.endereco"].value,
      },
      locatario: {
        tipo_pessoa: getRadioVal("locatario.tipo_pessoa") || "PF",
        nome: form.elements["locatario.nome"].value,
        documento: form.elements["locatario.documento"].value,
        rg: form.elements["locatario.rg"].value,
        nacionalidade: form.elements["locatario.nacionalidade"].value || "brasileiro(a)",
        estado_civil: form.elements["locatario.estado_civil"].value,
        profissao: form.elements["locatario.profissao"].value,
        endereco: form.elements["locatario.endereco"].value,
      },
      imovel: {
        tipo_imovel: form.elements["imovel.tipo_imovel"].value,
        cep: form.elements["imovel.cep"].value,
        logradouro: form.elements["imovel.logradouro"].value,
        numero: form.elements["imovel.numero"].value,
        complemento: form.elements["imovel.complemento"].value,
        bairro: form.elements["imovel.bairro"].value,
        cidade: form.elements["imovel.cidade"].value,
        uf: form.elements["imovel.uf"].value,
        matricula: form.elements["imovel.matricula"].value,
        tem_garagem: temGaragem,
        vagas_garagem: temGaragem ? 1 : 0,
        vaga_garagem_descricao: form.elements["imovel.vaga_garagem_descricao"].value,
        mobilia_tipo: form.elements["imovel.mobilia_tipo"].value,
        descricao_mobilia: form.elements["imovel.descricao_mobilia"].value,
        pets_politica: form.elements["imovel.pets_politica"].value,
        pets_observacao: form.elements["imovel.pets_observacao"].value,
      },
      condicoes: {
        valor_aluguel: parseMoney(form.elements["condicoes.valor_aluguel"].value).toFixed(2),
        valor_condominio: parseMoney(form.elements["condicoes.valor_condominio"].value).toFixed(2),
        valor_iptu: parseMoney(form.elements["condicoes.valor_iptu"].value).toFixed(2),
        iptu_responsavel: form.elements["condicoes.iptu_responsavel"].value,
        condominio_responsavel: form.elements["condicoes.condominio_responsavel"].value,
        dia_vencimento: parseInt(form.elements["condicoes.dia_vencimento"].value || "10", 10),
        prazo_meses: parseInt(form.elements["condicoes.prazo_meses"].value || "30", 10),
        data_inicio: form.elements["condicoes.data_inicio"].value,
        indice_reajuste: form.elements["condicoes.indice_reajuste"].value,
        forma_pagamento: form.elements["condicoes.forma_pagamento"].value,
        chave_pix: form.elements["condicoes.chave_pix"].value,
        multa_atraso_percent: parseFloat(form.elements["condicoes.multa_atraso_percent"].value || "10"),
        juros_mora_mensal_percent: parseFloat(form.elements["condicoes.juros_mora_mensal_percent"].value || "1"),
        multa_rescisao_meses: parseFloat(form.elements["condicoes.multa_rescisao_meses"].value || "3"),
        foro_cidade: form.elements["condicoes.foro_cidade"].value,
      },
      garantia: {
        tipo: getRadioVal("garantia.tipo") || "caucao",
        valor_caucao: caucaoRaw ? parseMoney(caucaoRaw).toFixed(2) : null,
        fiador_nome: form.elements["garantia.fiador_nome"].value,
        fiador_nacionalidade: form.elements["garantia.fiador_nacionalidade"].value,
        fiador_estado_civil: form.elements["garantia.fiador_estado_civil"].value,
        fiador_profissao: form.elements["garantia.fiador_profissao"].value,
        fiador_rg: form.elements["garantia.fiador_rg"].value,
        fiador_cpf: form.elements["garantia.fiador_cpf"].value,
        fiador_endereco: form.elements["garantia.fiador_endereco"].value,
        fiador_conjuge_nome: form.elements["garantia.fiador_conjuge_nome"].value,
        fiador_conjuge_cpf: form.elements["garantia.fiador_conjuge_cpf"].value,
        fiador_imovel_matricula: form.elements["garantia.fiador_imovel_matricula"].value,
        seguradora_nome: form.elements["garantia.seguradora_nome"].value,
        seguro_observacao: form.elements["garantia.seguro_observacao"].value,
        titulo_emissor: form.elements["garantia.titulo_emissor"].value,
        titulo_valor: tituloValRaw ? parseMoney(tituloValRaw).toFixed(2) : null,
      },
      vistoria: {
        modo: getRadioVal("vistoria.modo") || "em_branco",
        leitura_agua: form.elements["vistoria.leitura_agua"].value,
        leitura_luz: form.elements["vistoria.leitura_luz"].value,
        leitura_gas: form.elements["vistoria.leitura_gas"].value,
        chaves_entregues: form.elements["vistoria.chaves_entregues"].value,
        observacoes_vistoria: form.elements["vistoria.observacoes_vistoria"].value,
      },
      payer_email: form.elements["payer_email"].value,
      accepted_terms: form.elements["accepted_terms"].checked,
    };
  }

  // Modal Pix
  const pixModal = document.getElementById("pix-modal");
  const pixModalClose = document.getElementById("pix-modal-close");
  const pixModalBackdrop = document.getElementById("pix-modal-backdrop");
  const pixQrImage = document.getElementById("pix-qr-image");
  const pixCodeInput = document.getElementById("pix-code-input");
  const pixCopyBtn = document.getElementById("pix-copy-btn");
  const pixStatusText = document.getElementById("pix-status-text");
  const mockApproveBox = document.getElementById("mock-approve-box");
  const mockApproveBtn = document.getElementById("mock-approve-btn");

  function closePixModal() {
    pixModal.classList.add("hidden");
    clearInterval(pollTimer);
  }
  pixModalClose.addEventListener("click", closePixModal);
  pixModalBackdrop.addEventListener("click", closePixModal);
  pixCopyBtn.addEventListener("click", function () { copyToClipboard(pixCodeInput.value, pixCopyBtn); });

  function startPolling(token, orderUrl) {
    clearInterval(pollTimer);
    pollTimer = setInterval(async function () {
      try {
        const resp = await fetch("/api/orders/" + encodeURIComponent(token) + "/status");
        if (!resp.ok) return;
        const data = await resp.json();
        if (data.status === "approved") {
          clearInterval(pollTimer);
          pixStatusText.textContent = "Pagamento confirmado! Redirecionando...";
          window.location.href = orderUrl;
        }
      } catch (_err) {}
    }, 3000);
  }

  mockApproveBtn.addEventListener("click", async function () {
    if (!activeOrderToken) return;
    mockApproveBtn.disabled = true;
    mockApproveBtn.textContent = "Confirmando...";
    try {
      const resp = await fetch("/api/mock/orders/" + encodeURIComponent(activeOrderToken) + "/approve", { method: "POST" });
      if (resp.ok) {
        const data = await resp.json();
        window.location.href = data.order_url;
      } else {
        mockApproveBtn.disabled = false;
        mockApproveBtn.textContent = "Simular pagamento aprovado (modo teste)";
      }
    } catch (_err) {
      mockApproveBtn.disabled = false;
      mockApproveBtn.textContent = "Simular pagamento aprovado (modo teste)";
    }
  });

  function showFormError(message) {
    errorBanner.textContent = message;
    errorBanner.classList.remove("hidden");
  }
  function hideFormError() {
    errorBanner.classList.add("hidden");
    errorBanner.textContent = "";
  }

  form.addEventListener("submit", async function (evt) {
    evt.preventDefault();
    hideFormError();

    for (let s = 1; s <= 4; s++) {
      if (!validateStep(s)) {
        showStep(s);
        showFormError("Revise os campos destacados em vermelho na etapa " + s + " antes de gerar o Pix.");
        return;
      }
    }

    submitBtn.disabled = true;
    const originalText = submitBtn.textContent;
    submitBtn.textContent = "Gerando Pix...";

    try {
      const resp = await fetch("/api/orders", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(buildOrderPayload()),
      });
      const data = await resp.json();

      if (!resp.ok) {
        let msg = "Verifique os dados preenchidos e tente novamente.";
        if (typeof data.detail === "string") msg = data.detail;
        else if (Array.isArray(data.detail) && data.detail.length > 0) {
          msg = data.detail.map(function (e) {
            return (e.msg || "").replace(/^Value error,\s*/i, "");
          }).join(" | ");
        }
        showFormError(msg);
        return;
      }

      activeOrderToken = data.token;
      pixQrImage.src = data.qr_code_base64 || "";
      pixCodeInput.value = data.qr_code || "";
      pixStatusText.textContent = "Aguardando confirmação do pagamento...";
      mockApproveBox.classList.toggle("hidden", data.payment_mode !== "mock");
      pixModal.classList.remove("hidden");
      startPolling(data.token, data.order_url);
    } catch (_err) {
      showFormError("Erro de conexão ao gerar cobrança Pix. Tente novamente.");
    } finally {
      submitBtn.disabled = false;
      submitBtn.textContent = originalText;
    }
  });

  restoreDraft();
  refreshPreview();
})();
