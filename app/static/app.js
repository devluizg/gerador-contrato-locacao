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
    1: "Etapa 1 de 4 — Valores e Prazo",
    2: "Etapa 2 de 4 — Imóvel",
    3: "Etapa 3 de 4 — Garantia e Vistoria",
    4: "Etapa 4 de 4 — Partes e Pix",
  };

  let currentStep = 1;
  let previewTimer = null;
  let foroManuallyEdited = false;

  function getRadioVal(name) {
    const checked = form.querySelector('input[name="' + name + '"]:checked');
    return checked ? checked.value : "";
  }

  function showStep(stepNum, scroll = true) {
    hideFormError();
    currentStep = stepNum;
    stepPanels.forEach(function (panel) {
      panel.classList.toggle("active", Number(panel.dataset.stepPanel) === stepNum);
    });
    stepBtns.forEach(function (btn) {
      const active = Number(btn.dataset.step) === stepNum;
      btn.classList.toggle("active", active);
      if (active) btn.setAttribute("aria-current", "step");
      else btn.removeAttribute("aria-current");
    });
    const label = document.getElementById("mobile-action-label");
    if (label) label.textContent = stepNum === 4 ? "Desbloquear PDF" : "Continuar";
    mobileUnlockBtn.classList.toggle("is-checkout", stepNum === 4);
    if (progressLabel) progressLabel.textContent = STEP_TITLES[stepNum] || ("Etapa " + stepNum + " de 4");
    if (progressFill) progressFill.style.width = (stepNum * 25) + "%";
    if (scroll) {
      const motion = window.matchMedia("(prefers-reduced-motion: reduce)").matches ? "instant" : "smooth";
      window.scrollTo({ top: document.getElementById("gerador").offsetTop - 72, behavior: motion });
    }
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

  // Máscaras (registradas antes dos cálculos ao vivo para formatar antes do parse)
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

  aluguelInput.addEventListener("input", updateCalculatedHelpers);
  caucaoInput.addEventListener("input", updateCalculatedHelpers);
  prazoInput.addEventListener("input", updateCalculatedHelpers);
  dataInicioInput.addEventListener("change", updateCalculatedHelpers);

  // Os erros acompanham os campos, mesmo quando a etapa anterior precisa ser revista.
  function clearFieldError(el) {
    el.classList.remove("is-invalid");
    el.removeAttribute("aria-invalid");
    const hint = document.getElementById(el.id + "-error");
    if (hint) {
      hint.remove();
      el.removeAttribute("aria-describedby");
    }
  }

  function fieldError(el) {
    const value = el.value.trim();
    if (el.type === "checkbox") return el.checked ? "" : "Aceite os termos para continuar.";
    if (el.validity.badInput) return "Confira o valor informado.";
    if (!value) return el.required ? "Preencha este campo." : "";
    if (el.minLength > 0 && value.length < el.minLength) return "Informe pelo menos " + el.minLength + " caracteres.";
    if (el.dataset.mask === "cpf_cnpj") {
      const prefix = el.id.startsWith("locador") ? "locador" : "locatario";
      const pj = getRadioVal(prefix + ".tipo_pessoa") === "PJ";
      if (pj ? !isValidCnpj(value) : !isValidCpf(value)) return pj ? "Confira o CNPJ." : "Confira o CPF.";
      if (prefix === "locatario" && onlyDigits(value) === onlyDigits(form.elements["locador.documento"].value)) {
        return "Use documentos diferentes para locador e locatário.";
      }
    }
    if (el.dataset.mask === "cpf" && !isValidCpf(value)) return "Confira o CPF.";
    if (el.dataset.mask === "cep" && onlyDigits(value).length !== 8) return "Informe os oito dígitos do CEP.";
    if (el.id === "valor_aluguel" && parseMoney(value) <= 0) return "Informe um aluguel maior que zero.";
    if (el === caucaoInput && (parseMoney(value) <= 0 || parseMoney(value) > parseMoney(aluguelInput.value) * 3)) {
      return "A caução deve ser positiva e de até três aluguéis.";
    }
    if (el.type === "email" && (el.validity.typeMismatch || !/^[^@\s]+@[^@\s]+\.[^@\s]+$/.test(value))) {
      return "Informe um e-mail válido para o recibo.";
    }
    if (el.validity.rangeUnderflow || el.validity.rangeOverflow) return "Use um valor entre " + el.min + " e " + el.max + ".";
    return "";
  }

  function validateStep(stepNum) {
    const panel = document.querySelector('.form-step[data-step-panel="' + stepNum + '"]');
    let valid = true;
    panel.querySelectorAll(".field input, .field select").forEach(function (el) {
      clearFieldError(el);
      if (el.closest(".hidden")) return;
      const message = fieldError(el);
      if (!message) return;
      valid = false;
      const hint = document.createElement("small");
      hint.id = el.id + "-error";
      hint.className = "field-error";
      hint.textContent = message;
      el.closest(".field").appendChild(hint);
      el.classList.add("is-invalid");
      el.setAttribute("aria-invalid", "true");
      el.setAttribute("aria-describedby", hint.id);
    });
    return valid;
  }

  function showStepError(stepNum) {
    showStep(stepNum, false);
    showFormError("Confira os campos destacados na etapa " + stepNum + " para continuar.");
    const first = form.querySelector('.form-step.active [aria-invalid="true"]');
    if (first) {
      first.focus({ preventScroll: true });
      const field = first.closest(".field");
      const span = field.getBoundingClientRect().bottom - errorBanner.getBoundingClientRect().top;
      if (span < window.innerHeight - 180) errorBanner.scrollIntoView({ block: "start" });
      else field.scrollIntoView({ block: "center" });
    }
  }

  form.addEventListener("input", function (evt) {
    if (evt.target.hasAttribute("aria-invalid")) clearFieldError(evt.target);
    hideFormError();
  });
  form.addEventListener("reset", function () {
    form.querySelectorAll('[aria-invalid="true"]').forEach(clearFieldError);
    showStep(1);
  });

  function advanceTo(target) {
    for (let step = currentStep; step < target; step++) {
      if (!validateStep(step)) {
        showStepError(step);
        return;
      }
      recordStepCompletion(step);
    }
    showStep(target);
  }

  stepBtns.forEach(function (btn) {
    btn.addEventListener("click", function () { showStep(Number(btn.dataset.step)); });
  });
  document.querySelectorAll("[data-next-step]").forEach(function (btn) {
    btn.addEventListener("click", function () { advanceTo(Number(btn.dataset.nextStep)); });
  });
  document.querySelectorAll("[data-prev-step]").forEach(function (btn) {
    btn.addEventListener("click", function () { showStep(Number(btn.dataset.prevStep)); });
  });

  function triggerCheckoutFlow() {
    if (submitBtn.disabled) return;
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
    mobileUnlockBtn.addEventListener("click", function () {
      if (currentStep < 4) advanceTo(currentStep + 1);
      else triggerCheckoutFlow();
    });
  }

  // O UUID representa um preenchimento, não uma pessoa. Nunca concede acesso ao pedido.
  const funnelKey = "lp_funnel_v1";
  let funnel = null;
  const recorded = new Set();
  try {
    const saved = JSON.parse(localStorage.getItem(funnelKey));
    if (saved && saved.until > Date.now() && typeof saved.id === "string") funnel = saved;
    else localStorage.removeItem(funnelKey);
  } catch (_) {}

  function saveFunnel() {
    try {
      if (funnel) localStorage.setItem(funnelKey, JSON.stringify(funnel));
      else localStorage.removeItem(funnelKey);
    } catch (_) {}
  }

  function forgetFunnel() {
    recorded.clear();
    funnel = null;
    saveFunnel();
  }

  function recordEvent(event) {
    if (!funnel) {
      if (!window.crypto?.randomUUID) return;
      funnel = { id: window.crypto.randomUUID(), until: Date.now() + 48 * 3600000 };
      saveFunnel();
    }
    if (recorded.has(event)) return;
    recorded.add(event);
    const id = funnel.id;
    fetch("/api/funnel/events", {
      method: "POST", keepalive: true, credentials: "omit", referrerPolicy: "no-referrer",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ funnel_id: id, event }),
    }).then((res) => {
      if (!res.ok && funnel?.id === id) recorded.delete(event);
    }).catch(() => { if (funnel?.id === id) recorded.delete(event); });
  }

  function recordFormStart() {
    if (funnel?.hasOrder || funnel?.until <= Date.now()) forgetFunnel();
    recordEvent("form_started");
  }

  function recordStepCompletion(step) {
    recordEvent("form_started");
    recordEvent("step_" + step + "_completed");
  }

  // A etapa 4 também contém garantia e vistoria. Só contamos o checkout
  // quando a área de pagamento aparece ou o comprador interage com ela.
  const checkout = form.querySelector(".checkout-card");
  if (checkout) {
    checkout.addEventListener("focusin", () => recordEvent("checkout_started"));
    if ("IntersectionObserver" in window) {
      const observer = new IntersectionObserver((entries) => {
        if (currentStep === 4 && entries.some((entry) => entry.isIntersecting)) {
          recordEvent("checkout_started");
        }
      }, { rootMargin: "0px 0px -76px 0px" });
      observer.observe(checkout);
    }
  }

  form.addEventListener("input", recordFormStart);
  form.addEventListener("change", recordFormStart);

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
      try { localStorage.removeItem(DRAFT_KEY); } catch (_) {}
      forgetFunnel();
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

  function showFormError(message) {
    errorBanner.textContent = message;
    errorBanner.classList.remove("hidden");
    errorBanner.focus({ preventScroll: true });
    errorBanner.scrollIntoView({ block: "center" });
  }
  function hideFormError() {
    errorBanner.classList.add("hidden");
    errorBanner.textContent = "";
  }

  form.addEventListener("submit", async function (evt) {
    evt.preventDefault();
    if (submitBtn.disabled) return;
    hideFormError();

    for (let s = 1; s <= 4; s++) {
      if (!validateStep(s)) {
        showStepError(s);
        return;
      }
      if (s < 4) recordStepCompletion(s);
    }

    recordEvent("checkout_started");
    submitBtn.disabled = true;
    mobileUnlockBtn.disabled = true;
    const originalText = submitBtn.textContent;
    submitBtn.textContent = "Gerando Pix...";

    try {
      const resp = await fetch("/api/orders", {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          ...(funnel ? { "X-Funnel-ID": funnel.id } : {}),
        },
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

      if (funnel) {
        funnel.hasOrder = true;
        saveFunnel();
      }
      const shown = new CustomEvent("pix-created", { detail: data, cancelable: true });
      if (document.dispatchEvent(shown)) window.location.assign(data.order_url);
    } catch (_err) {
      showFormError("Erro de conexão ao gerar cobrança Pix. Tente novamente.");
    } finally {
      submitBtn.disabled = false;
      mobileUnlockBtn.disabled = false;
      submitBtn.textContent = originalText;
    }
  });

  restoreDraft();
  refreshPreview();
})();
