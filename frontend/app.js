"use strict";

const API_BASE = "/api/v1";
const ACCESS_TOKEN_KEY = "segurados.access_token";
const REFRESH_TOKEN_KEY = "segurados.refresh_token";

const elements = {
  authView: document.querySelector("#auth-view"),
  dashboardView: document.querySelector("#dashboard-view"),
  userBar: document.querySelector("#user-bar"),
  userEmail: document.querySelector("#user-email"),
  notice: document.querySelector("#notice"),
  loginTab: document.querySelector("#login-tab"),
  registerTab: document.querySelector("#register-tab"),
  loginForm: document.querySelector("#login-panel"),
  registerForm: document.querySelector("#register-panel"),
  logoutButton: document.querySelector("#logout-button"),
  createPanel: document.querySelector("#create-panel"),
  showCreateButton: document.querySelector("#show-create-button"),
  hideCreateButton: document.querySelector("#hide-create-button"),
  cancelCreateButton: document.querySelector("#cancel-create-button"),
  insuredForm: document.querySelector("#insured-form"),
  filterForm: document.querySelector("#filter-form"),
  insuredList: document.querySelector("#insured-list"),
  pageSummary: document.querySelector("#page-summary"),
  pageSize: document.querySelector("#page-size"),
  previousPage: document.querySelector("#previous-page"),
  nextPage: document.querySelector("#next-page"),
};

const state = {
  page: 1,
  pageSize: 10,
  totalPages: 0,
  search: "",
  status: "",
  noticeTimer: null,
  refreshRequest: null,
};

function showNotice(message, type = "error") {
  window.clearTimeout(state.noticeTimer);
  elements.notice.textContent = message;
  elements.notice.classList.toggle("is-success", type === "success");
  elements.notice.hidden = false;
  state.noticeTimer = window.setTimeout(() => {
    elements.notice.hidden = true;
  }, 5500);
}

function clearNotice() {
  window.clearTimeout(state.noticeTimer);
  elements.notice.hidden = true;
  elements.notice.textContent = "";
}

function getTokens() {
  return {
    access: sessionStorage.getItem(ACCESS_TOKEN_KEY),
    refresh: sessionStorage.getItem(REFRESH_TOKEN_KEY),
  };
}

function saveTokens(tokens) {
  sessionStorage.setItem(ACCESS_TOKEN_KEY, tokens.access_token);
  sessionStorage.setItem(REFRESH_TOKEN_KEY, tokens.refresh_token);
}

function clearTokens() {
  sessionStorage.removeItem(ACCESS_TOKEN_KEY);
  sessionStorage.removeItem(REFRESH_TOKEN_KEY);
}

async function readResponse(response) {
  const contentType = response.headers.get("content-type") || "";
  if (!contentType.includes("application/json")) {
    return null;
  }
  return response.json();
}

function errorMessage(payload, fallback) {
  if (typeof payload?.detail === "string") {
    return payload.detail;
  }
  if (Array.isArray(payload?.detail)) {
    return payload.detail
      .map((item) => `${item.loc?.at(-1) || "campo"}: ${item.msg}`)
      .join(" · ");
  }
  return fallback;
}

async function refreshAccessToken() {
  if (state.refreshRequest) {
    return state.refreshRequest;
  }

  const { refresh } = getTokens();
  if (!refresh) {
    clearTokens();
    return false;
  }

  state.refreshRequest = (async () => {
    try {
      const response = await fetch(`${API_BASE}/auth/refresh`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ refresh_token: refresh }),
      });
      const payload = await readResponse(response);
      if (!response.ok) {
        clearTokens();
        return false;
      }
      saveTokens(payload);
      return true;
    } catch {
      showNotice("Não foi possível conectar à API para renovar a sessão.");
      return false;
    } finally {
      state.refreshRequest = null;
    }
  })();

  return state.refreshRequest;
}

async function apiRequest(path, options = {}, retry = true) {
  const headers = new Headers(options.headers || {});
  const { access } = getTokens();
  if (access) {
    headers.set("Authorization", `Bearer ${access}`);
  }
  if (options.body && !headers.has("Content-Type")) {
    headers.set("Content-Type", "application/json");
  }

  let response;
  try {
    response = await fetch(`${API_BASE}${path}`, { ...options, headers });
  } catch {
    throw new Error("Não foi possível conectar à API. Verifique se o serviço está ativo.");
  }

  if (response.status === 401 && retry && access && path !== "/auth/refresh") {
    if (await refreshAccessToken()) {
      return apiRequest(path, options, false);
    }
    clearTokens();
    renderAuth();
    throw new Error("Sua sessão expirou. Entre novamente.");
  }

  const payload = await readResponse(response);
  if (!response.ok) {
    throw new Error(errorMessage(payload, `A API respondeu com erro (${response.status}).`));
  }
  return payload;
}

function setFormBusy(form, busy) {
  const submitButton = form.querySelector('button[type="submit"]');
  if (!submitButton) return;
  submitButton.disabled = busy;
  submitButton.dataset.originalText ??= submitButton.textContent.trim();
  submitButton.textContent = busy ? "Aguarde…" : submitButton.dataset.originalText;
}

function renderAuth() {
  elements.authView.hidden = false;
  elements.dashboardView.hidden = true;
  elements.userBar.hidden = true;
}

function renderDashboard(email) {
  elements.authView.hidden = true;
  elements.dashboardView.hidden = false;
  elements.userBar.hidden = false;
  elements.userEmail.textContent = email || "Operador";
}

function setAuthTab(tab) {
  const isLogin = tab === "login";
  elements.loginTab.classList.toggle("is-active", isLogin);
  elements.registerTab.classList.toggle("is-active", !isLogin);
  elements.loginTab.setAttribute("aria-selected", String(isLogin));
  elements.registerTab.setAttribute("aria-selected", String(!isLogin));
  elements.loginForm.hidden = !isLogin;
  elements.registerForm.hidden = isLogin;
  clearNotice();
}

function appendCell(row, value, className = "") {
  const cell = document.createElement("td");
  if (className) cell.className = className;
  cell.textContent = value;
  row.append(cell);
  return cell;
}

function displayAge(insured) {
  if (insured.idade !== null && insured.idade !== undefined) {
    return `${insured.idade} anos`;
  }
  if (!insured.data_nascimento) return "—";
  const birthDate = new Date(`${insured.data_nascimento}T00:00:00`);
  const today = new Date();
  let age = today.getFullYear() - birthDate.getFullYear();
  if (
    today.getMonth() < birthDate.getMonth() ||
    (today.getMonth() === birthDate.getMonth() &&
      today.getDate() < birthDate.getDate())
  ) {
    age -= 1;
  }
  return `${age} anos`;
}

function displayAddress(address) {
  if (!address) return { locality: "—", street: "—" };
  return {
    locality: `${address.cidade}/${address.uf}`,
    street: `${address.logradouro}, ${address.bairro} · CEP ${address.cep}`,
  };
}

function renderRows(items) {
  elements.insuredList.replaceChildren();
  if (!items.length) {
    const row = document.createElement("tr");
    const cell = appendCell(row, "Nenhum segurado encontrado.", "table-message");
    cell.colSpan = 6;
    elements.insuredList.append(row);
    return;
  }

  for (const insured of items) {
    const row = document.createElement("tr");
    appendCell(row, insured.nome);
    appendCell(row, insured.cpf);
    appendCell(row, displayAge(insured));
    const address = displayAddress(insured.endereco);
    appendCell(row, address.locality);
    appendCell(row, address.street);

    const statusCell = document.createElement("td");
    const badge = document.createElement("span");
    badge.className = `status-badge status-${insured.status_validacao}`;
    badge.textContent = insured.status_validacao;
    statusCell.append(badge);
    if (insured.is_demo) {
      const demoLabel = document.createElement("small");
      demoLabel.className = "demo-label";
      demoLabel.textContent = "DEMO";
      statusCell.append(demoLabel);
    }
    row.append(statusCell);
    elements.insuredList.append(row);
  }
}

function buildListQuery() {
  const query = new URLSearchParams({
    page: String(state.page),
    limit: String(state.pageSize),
  });
  const digits = state.search.replace(/\D/g, "");
  if (/^\d{11}$/.test(digits)) {
    query.set("cpf", digits);
  } else if (state.search) {
    query.set("nome", state.search);
  }
  if (state.status) {
    query.set("status_validacao", state.status);
  }
  return query;
}

async function loadInsured() {
  elements.insuredList.innerHTML =
    '<tr><td class="table-message" colspan="6">Carregando segurados…</td></tr>';
  try {
    const query = buildListQuery();
    const result = await apiRequest(`/segurados?${query.toString()}`);
    const { meta } = result;
    state.totalPages = meta.totalPages;
    renderRows(result.data);
    const start = meta.total === 0 ? 0 : (meta.page - 1) * meta.limit + 1;
    const end = Math.min(meta.page * meta.limit, meta.total);
    elements.pageSummary.textContent =
      `${start}–${end} de ${meta.total} registros · página ${meta.page} de ${meta.totalPages || 1}`;
    elements.previousPage.disabled = meta.page <= 1;
    elements.nextPage.disabled = meta.page >= meta.totalPages;
  } catch (error) {
    renderRows([]);
    showNotice(error.message);
  }
}

function showCreateForm(show) {
  elements.createPanel.hidden = !show;
  if (show) {
    elements.createPanel.scrollIntoView({ behavior: "smooth", block: "start" });
    elements.insuredForm.elements.nome.focus();
  }
}

elements.loginTab.addEventListener("click", () => setAuthTab("login"));
elements.registerTab.addEventListener("click", () => setAuthTab("register"));

elements.loginForm.addEventListener("submit", async (event) => {
  event.preventDefault();
  clearNotice();
  const form = new FormData(elements.loginForm);
  setFormBusy(elements.loginForm, true);
  try {
    const tokens = await apiRequest(
      "/auth/login",
      {
        method: "POST",
        body: JSON.stringify({
          email: form.get("email"),
          password: form.get("password"),
        }),
      },
      false,
    );
    saveTokens(tokens);
    renderDashboard(form.get("email"));
    elements.loginForm.reset();
    await loadInsured();
  } catch (error) {
    showNotice(error.message);
  } finally {
    setFormBusy(elements.loginForm, false);
  }
});

elements.registerForm.addEventListener("submit", async (event) => {
  event.preventDefault();
  clearNotice();
  const form = new FormData(elements.registerForm);
  setFormBusy(elements.registerForm, true);
  try {
    await apiRequest(
      "/auth/register",
      {
        method: "POST",
        body: JSON.stringify({
          email: form.get("email"),
          password: form.get("password"),
        }),
      },
      false,
    );
    elements.loginForm.elements.email.value = form.get("email");
    elements.registerForm.reset();
    setAuthTab("login");
    showNotice("Operador criado. Entre com seu e-mail e senha.", "success");
  } catch (error) {
    showNotice(error.message);
  } finally {
    setFormBusy(elements.registerForm, false);
  }
});

elements.logoutButton.addEventListener("click", () => {
  clearTokens();
  renderAuth();
  setAuthTab("login");
  showNotice("Você saiu do painel.", "success");
});

elements.showCreateButton.addEventListener("click", () => showCreateForm(true));
elements.hideCreateButton.addEventListener("click", () => showCreateForm(false));
elements.cancelCreateButton.addEventListener("click", () => {
  elements.insuredForm.reset();
  showCreateForm(false);
});

elements.insuredForm.addEventListener("submit", async (event) => {
  event.preventDefault();
  clearNotice();
  const form = new FormData(elements.insuredForm);
  setFormBusy(elements.insuredForm, true);
  try {
    await apiRequest("/segurados", {
      method: "POST",
      body: JSON.stringify({
        nome: form.get("nome"),
        cpf: form.get("cpf"),
        telefone: form.get("telefone") || null,
        idade: Number(form.get("idade")),
        endereco: {
          logradouro: form.get("logradouro"),
          bairro: form.get("bairro"),
          cidade: form.get("cidade"),
          uf: form.get("uf"),
          cep: form.get("cep"),
        },
      }),
    });
    elements.insuredForm.reset();
    showCreateForm(false);
    state.page = 1;
    await loadInsured();
    showNotice("Segurado cadastrado com sucesso.", "success");
  } catch (error) {
    showNotice(error.message);
  } finally {
    setFormBusy(elements.insuredForm, false);
  }
});

elements.filterForm.addEventListener("submit", async (event) => {
  event.preventDefault();
  const form = new FormData(elements.filterForm);
  state.search = String(form.get("search") || "").trim();
  state.status = String(form.get("status_validacao") || "");
  state.page = 1;
  await loadInsured();
});

elements.pageSize.addEventListener("change", async () => {
  state.pageSize = Number(elements.pageSize.value);
  state.page = 1;
  await loadInsured();
});

elements.previousPage.addEventListener("click", async () => {
  if (state.page > 1) {
    state.page -= 1;
    await loadInsured();
  }
});

elements.nextPage.addEventListener("click", async () => {
  if (state.page < state.totalPages) {
    state.page += 1;
    await loadInsured();
  }
});

async function initialize() {
  const { access, refresh } = getTokens();
  if (!access && !refresh) {
    renderAuth();
    return;
  }
  if (!access && !(await refreshAccessToken())) {
    clearTokens();
    renderAuth();
    return;
  }
  renderDashboard();
  await loadInsured();
}

initialize();
