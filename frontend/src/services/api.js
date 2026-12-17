const API_URL = import.meta.env.VITE_API_URL?.trim()
  || (import.meta.env.DEV ? "http://localhost:8000" : "");
export const API_CONFIG_ERROR = API_URL
  ? ""
  : "VITE_API_URL não foi configurada. Defina a URL pública da API e gere o build novamente.";

const API = API_URL.replace(/\/$/, "");

function resolveWsUrl(apiBase) {
  if (!apiBase) return "";
  if (/^https?:\/\//i.test(apiBase)) {
    return apiBase.replace(/^http/i, "ws") + "/ws";
  }
  if (typeof window !== "undefined" && apiBase.startsWith("/")) {
    const proto = window.location.protocol === "https:" ? "wss:" : "ws:";
    return `${proto}//${window.location.host}${apiBase}/ws`;
  }
  return apiBase + "/ws";
}

export const WS_URL = resolveWsUrl(API);

const KEY_TOKEN = "lucia_token";
const KEY_USER = "lucia_user";

export const session = {
  token: () => localStorage.getItem(KEY_TOKEN),
  user: () => {
    try { return JSON.parse(localStorage.getItem(KEY_USER) || "null"); } catch { return null; }
  },
  save(token, user) {
    localStorage.setItem(KEY_TOKEN, token);
    localStorage.setItem(KEY_USER, JSON.stringify(user));
  },
  clear() {
    localStorage.removeItem(KEY_TOKEN);
    localStorage.removeItem(KEY_USER);
  },
};

let onUnauthorized = () => {};
export const setUnauthorizedHandler = (fn) => { onUnauthorized = fn; };

export class ApiError extends Error {
  constructor(message, status) { super(message); this.status = status; }
}

function errorMessage(body, fallback) {
  const d = body?.detail;
  if (typeof d === "string") return d;
  if (Array.isArray(d)) return d.map((e) => String(e.msg || "").replace(/^Value error,\s*/i, "")).join("; ");
  return fallback;
}

const PUBLIC_AUTH_PATHS = new Set([
  "/auth/login",
  "/auth/cadastro",
  "/auth/forgot-password",
  "/auth/reset-password",
]);

async function request(path, { method = "GET", body, signal } = {}) {
  if (!API) throw new ApiError(API_CONFIG_ERROR, 0);
  const token = session.token();
  let res;
  try {
    res = await fetch(API + path, {
      method,
      signal,
      headers: {
        ...(body ? { "Content-Type": "application/json" } : {}),
        ...(token && !PUBLIC_AUTH_PATHS.has(path) ? { Authorization: `Bearer ${token}` } : {}),
      },
      body: body ? JSON.stringify(body) : undefined,
    });
  } catch (e) {
    if (e.name === "AbortError") throw e;
    throw new ApiError("Não foi possível conectar à API.", 0);
  }
  if (!res.ok) {
    const data = await res.json().catch(() => null);
    // Token expirado/inválido: volta para o login em vez de ficar com a tela quebrada.
    if (res.status === 401 && !PUBLIC_AUTH_PATHS.has(path)) onUnauthorized();
    throw new ApiError(errorMessage(data, `Erro ${res.status}`), res.status);
  }
  return res;
}

export const api = {
  get: async (path, opts) => (await request(path, opts)).json(),
  blob: async (path, opts) => (await request(path, opts)).blob(),
  post: async (path, body) => (await request(path, { method: "POST", body })).json(),
  patch: async (path, body) => (await request(path, { method: "PATCH", body })).json(),
  del: async (path) => (await request(path, { method: "DELETE" })).json(),
  // Lista paginada: o total vem no header X-Total-Count.
  async list(path, opts) {
    const res = await request(path, opts);
    return { items: await res.json(), total: Number(res.headers.get("X-Total-Count") || 0) };
  },
  login: async (email, password) =>
    (await request("/auth/login", { method: "POST", body: { email, password } })).json(),
  register: async (payload) =>
    (await request("/auth/cadastro", { method: "POST", body: payload })).json(),
  forgotPassword: async (email) =>
    (await request("/auth/forgot-password", { method: "POST", body: { email } })).json(),
  resetPassword: async (token, senha_nova) =>
    (await request("/auth/reset-password", { method: "POST", body: { token, senha_nova } })).json(),
};
