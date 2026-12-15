import { lazy, Suspense, useCallback, useEffect, useLayoutEffect, useMemo, useRef, useState } from "react";
import { API_CONFIG_ERROR, api, session, setUnauthorizedHandler } from "./services/api";
import LoginPage, { readPasswordResetUrl } from "./pages/LoginPage";
import ThemeToggle from "./components/ui/ThemeToggle";
import Modal from "./components/ui/Modal";
import { useToast } from "./components/ui/Toasts";
import { useRealtime } from "./hooks/useRealtime";
import { createId } from "./utils/id";
import Aprovacoes from "./pages/Aprovacoes";
import Chat from "./pages/Chat";
import Departamentos from "./pages/Departamentos";
import Memoria from "./pages/Memoria";
import Mencoes from "./pages/Mencoes";
import Notificacoes from "./pages/Notificacoes";
import Perfil from "./pages/Perfil";
import Protocolos from "./pages/Protocolos";
import Roles from "./pages/Roles";
import Usuarios from "./pages/Usuarios";
import { UserAvatar } from "./components/ui/Badges";
import { getPresence } from "./utils/constants";

// O Chart.js só é baixado quando o dashboard é aberto.
const Dashboard = lazy(() => import("./pages/Dashboard"));

const TITLES = {
  dashboard: "Visão geral",
  protocolos: "Protocolos",
  chat: "Chat interno",
  aprovacoes: "Aprovações",
  memoria: "Memória contextual",
  departamentos: "Departamentos",
  notificacoes: "Notificações",
  mencoes: "Menções",
  roles: "Roles e permissões",
  usuarios: "Usuários",
  perfil: "Meu perfil",
};

const NOTIFICATIONS_LIMIT = 100;
const THEME_STORAGE_KEY = "lucia_theme";

function readThemePreference() {
  try {
    return localStorage.getItem(THEME_STORAGE_KEY) === "dark" ? "dark" : "light";
  } catch (error) {
    console.error("Não foi possível carregar o tema salvo.", error);
    return "light";
  }
}

function notificationStorageKey(email) {
  return `lucia_notifications:${email.trim().toLowerCase()}`;
}

function readNotificationState(email) {
  if (!email) return { notifications: [], unread: 0 };
  try {
    const stored = JSON.parse(localStorage.getItem(notificationStorageKey(email)) || "null");
    if (Array.isArray(stored)) {
      return { notifications: stored.slice(0, NOTIFICATIONS_LIMIT), unread: 0 };
    }
    if (!stored || !Array.isArray(stored.notifications)) {
      return { notifications: [], unread: 0 };
    }
    return {
      notifications: stored.notifications.slice(0, NOTIFICATIONS_LIMIT),
      unread: Number.isSafeInteger(stored.unread) && stored.unread > 0 ? stored.unread : 0,
    };
  } catch (error) {
    console.error("Não foi possível carregar notificações salvas.", error);
    return { notifications: [], unread: 0 };
  }
}

function saveNotificationState(email, state) {
  if (!email) return;
  try {
    localStorage.setItem(notificationStorageKey(email), JSON.stringify(state));
  } catch (error) {
    console.error("Não foi possível salvar as notificações.", error);
  }
}

function playChatPing() {
  try {
    const AudioCtx = window.AudioContext || window.webkitAudioContext;
    if (!AudioCtx) return;
    const ctx = new AudioCtx();
    const osc = ctx.createOscillator();
    const gain = ctx.createGain();
    osc.type = "sine";
    osc.frequency.setValueAtTime(660, ctx.currentTime);
    osc.frequency.exponentialRampToValueAtTime(880, ctx.currentTime + 0.08);
    gain.gain.setValueAtTime(0.06, ctx.currentTime);
    gain.gain.exponentialRampToValueAtTime(0.001, ctx.currentTime + 0.22);
    osc.connect(gain);
    gain.connect(ctx.destination);
    osc.start();
    osc.stop(ctx.currentTime + 0.22);
    osc.onended = () => ctx.close().catch(() => {});
  } catch { /* áudio bloqueado pelo navegador */ }
}

export default function App() {
  const toast = useToast();
  const [theme, setTheme] = useState(readThemePreference);
  const [token, setToken] = useState(session.token());
  const [user, setUser] = useState(session.user());
  const [initialReset] = useState(() => readPasswordResetUrl());
  const [resetFlow, setResetFlow] = useState(
    () => initialReset.isResetPath || Boolean(initialReset.token),
  );
  const [page, setPage] = useState("dashboard");
  const [deptos, setDeptos] = useState([]);
  const [abertos, setAbertos] = useState(0);
  const [pendingApprovals, setPendingApprovals] = useState(0);
  const [unreadChat, setUnreadChat] = useState(0);
  const [lastChatEvent, setLastChatEvent] = useState(null);
  const [unreadMentions, setUnreadMentions] = useState(0);
  const [unreadServerNotifs, setUnreadServerNotifs] = useState(0);
  const pageRef = useRef(page);
  pageRef.current = page;
  const userIdRef = useRef(user?.id);
  userIdRef.current = user?.id;
  const [focusProtocolNumber, setFocusProtocolNumber] = useState(null);
  const [senhaModalAberto, setSenhaModalAberto] = useState(false);
  const notificationEmail = user?.email || "";
  const [notificationState, setNotificationState] = useState(
    () => readNotificationState(session.user()?.email),
  );
  const notificationStateRef = useRef(notificationState);
  const notifs = notificationState.notifications;
  const unread = notificationState.unread;
  const [online, setOnline] = useState(false);
  const [refreshKey, setRefreshKey] = useState(0);
  const can = useCallback(
    (permission) => user?.permissoes?.includes(permission) ?? false,
    [user?.permissoes],
  );
  const canAny = useCallback(
    (...permissions) => permissions.some((permission) => can(permission)),
    [can],
  );
  useLayoutEffect(() => {
    document.documentElement.dataset.theme = theme;
    try {
      localStorage.setItem(THEME_STORAGE_KEY, theme);
    } catch (error) {
      console.error("Não foi possível salvar o tema.", error);
    }
  }, [theme]);
  const toggleTheme = () => setTheme((current) => current === "dark" ? "light" : "dark");
  const refreshMentionCount = useCallback(() => {
    if (!token || API_CONFIG_ERROR || !can("protocolos.read")) {
      setUnreadMentions(0);
      return;
    }
    api.get("/notificacoes/mencoes?limit=1")
      .then((data) => setUnreadMentions(data.unread_count))
      .catch((error) => toast(error.message, "error"));
  }, [token, can, toast]);
  const reloadDeptos = useCallback(() => {
    if (API_CONFIG_ERROR) return;
    api.get("/departamentos").then(setDeptos).catch((e) => toast(e.message, "error"));
  }, [toast]);

  const logout = useCallback(() => {
    session.clear();
    setToken(null);
    setUser(null);
    setPage("dashboard");
  }, []);

  useEffect(() => { setUnauthorizedHandler(logout); }, [logout]);

  useEffect(() => {
    const saved = readNotificationState(notificationEmail);
    notificationStateRef.current = saved;
    setNotificationState(saved);
  }, [notificationEmail]);

  useEffect(() => {
    if (!token || API_CONFIG_ERROR) return;
    api.get("/auth/me")
      .then((freshUser) => {
        session.save(token, freshUser);
        setUser(freshUser);
      })
      .catch((e) => {
        if (e.status !== 401) toast(e.message, "error");
      });
  }, [token, toast]);

  const login = (tok, usr) => {
    session.save(tok, usr);
    setToken(tok);
    setUser(usr);
  };

  // Departamentos mudam raramente: uma busca por sessão.
  useEffect(() => {
    if (!token || API_CONFIG_ERROR || !can("departamentos.read")) return;
    reloadDeptos();
  }, [token, can, reloadDeptos]);

  const deptosByKey = useMemo(() => Object.fromEntries(deptos.map((d) => [d.chave, d])), [deptos]);

  // Contador do menu: 1 linha de resposta, o total vem no header.
  useEffect(() => {
    if (!token || API_CONFIG_ERROR || !can("protocolos.read")) return;
    const controller = new AbortController();
    api.list("/protocolos?status=Aberto&limit=1", { signal: controller.signal })
      .then((r) => setAbertos(r.total))
      .catch(() => {});
    return () => controller.abort();
  }, [token, refreshKey, can]);

  useEffect(() => {
    refreshMentionCount();
  }, [refreshMentionCount, refreshKey]);

  useEffect(() => {
    if (!token || API_CONFIG_ERROR || !canAny("protocolos.read", "protocol:own", "protocol:queue")) {
      setUnreadServerNotifs(0);
      return;
    }
    const controller = new AbortController();
    api.get("/notificacoes?limit=1", { signal: controller.signal })
      .then((res) => setUnreadServerNotifs(res.unread_count || 0))
      .catch(() => {});
    return () => controller.abort();
  }, [token, refreshKey, canAny]);

  useEffect(() => {
    if (!token || API_CONFIG_ERROR || !can("aprovacoes.read")) {
      setPendingApprovals(0);
      return;
    }
    const controller = new AbortController();
    api.get("/aprovacoes?status=PENDENTE", { signal: controller.signal })
      .then((items) => setPendingApprovals(Array.isArray(items) ? items.length : 0))
      .catch(() => {});
    return () => controller.abort();
  }, [token, refreshKey, can]);

  useEffect(() => {
    if (!token || API_CONFIG_ERROR || !can("chat:internal_access")) {
      setUnreadChat(0);
      return;
    }
    const controller = new AbortController();
    api.get("/chat/conversations", { signal: controller.signal })
      .then((list) => {
        const total = Array.isArray(list)
          ? list.reduce((sum, item) => sum + (item.unread_count || 0), 0)
          : 0;
        setUnreadChat(total);
      })
      .catch(() => {});
    return () => controller.abort();
  }, [token, can]);

  // Coalesce event bursts, but don't postpone refresh indefinitely during a stream.
  const timer = useRef(null);
  const scheduleRealtimeRefresh = useCallback(() => {
    if (timer.current !== null) return;
    timer.current = setTimeout(() => {
      timer.current = null;
      setRefreshKey((key) => key + 1);
    }, 500);
  }, []);
  const onEvent = useCallback((ev) => {
    const evType = ev.type || ev.tipo;
    const isChatEvent = (
      evType === "chat_presence"
      || evType === "dm_message"
      || evType === "dm_converted"
      || evType === "dm_edited"
      || evType === "dm_deleted"
      || evType === "dm_reaction"
      || evType === "dm_typing"
      || evType === "dm_read"
      || evType === "chat_group_updated"
    );
    if (isChatEvent) {
      setLastChatEvent({ ...ev, _nonce: createId() });
      if (evType === "dm_message" && ev.message && ev.message.sender_user_id !== userIdRef.current) {
        if (pageRef.current !== "chat") {
          setUnreadChat((count) => count + 1);
          playChatPing();
          const preview = ev.message.content
            ? ev.message.content.slice(0, 80)
            : (ev.message.anexos?.length === 1
              ? `📎 ${ev.message.anexos[0].nome_arquivo}`
              : `📎 ${ev.message.anexos?.length || 1} arquivo(s)`);
          toast(`${ev.message.sender_nome}: ${preview}`, "info");
        }
      }
      return;
    }
    const updated = {
      notifications: [
        { ...ev, id: createId() },
        ...notificationStateRef.current.notifications,
      ].slice(0, NOTIFICATIONS_LIMIT),
      unread: notificationStateRef.current.unread + 1,
    };
    notificationStateRef.current = updated;
    setNotificationState(updated);
    saveNotificationState(notificationEmail, updated);
    toast(ev.mensagem, ev.tipo === "nova_mencao" ? "success" : "info");
    if (ev.tipo === "nova_mencao") refreshMentionCount();
    scheduleRealtimeRefresh();
  }, [notificationEmail, refreshMentionCount, scheduleRealtimeRefresh, toast]);
  const onRealtimeStatus = useCallback((connected) => {
    setOnline(connected);
    if (connected) scheduleRealtimeRefresh();
  }, [scheduleRealtimeRefresh]);
  useEffect(() => () => {
    if (timer.current !== null) clearTimeout(timer.current);
  }, []);

  const wsSend = useRealtime(
    !API_CONFIG_ERROR && can("protocolos.read") ? token : null,
    onEvent,
    onRealtimeStatus,
  );

  const go = (p) => {
    setPage(p);
    if (p === "notificacoes") {
      const updated = { ...notificationStateRef.current, unread: 0 };
      notificationStateRef.current = updated;
      setNotificationState(updated);
      saveNotificationState(notificationEmail, updated);
    }
  };
  const clearNotifications = () => {
    const updated = { notifications: [], unread: 0 };
    notificationStateRef.current = updated;
    setNotificationState(updated);
    saveNotificationState(notificationEmail, updated);
  };
  const openMentionedProtocol = useCallback((numero) => {
    setFocusProtocolNumber(numero);
    setPage("protocolos");
  }, []);
  const clearFocusProtocol = useCallback(() => setFocusProtocolNumber(null), []);
  const openProtocolFromNotification = openMentionedProtocol;

  const canManageRoles = can("roles.read")
    && ["ti", "dev"].includes(user?.departamento_chave);
  const nav = [
    { id: "dashboard", icon: "◈", label: "Dashboard", permissions: ["metrics:read", "dashboard.read"], group: "Operação" },
    { id: "protocolos", icon: "📋", label: "Protocolos", permissions: ["protocol:own", "protocol:queue", "protocolos.read"], badge: abertos || null, group: "Operação" },
    { id: "chat", icon: "💬", label: "Chat", permissions: ["chat:internal_access"], notif: unreadChat || null, group: "Operação" },
    { id: "aprovacoes", icon: "✓", label: "Aprovações", permissions: ["protocol:approve", "aprovacoes.read"], notif: pendingApprovals || null, group: "Operação" },
    { id: "mencoes", icon: "@", label: "Menções", permissions: ["protocolos.read", "protocol:own"], notif: unreadMentions || null, group: "Operação" },
    { id: "notificacoes", icon: "🔔", label: "Notificações", permissions: ["protocolos.read", "protocol:own"], notif: unreadServerNotifs || null, group: "Operação" },
    { id: "memoria", icon: "🧠", label: "Memória", permissions: ["memory:individual", "memory:global_manage", "memory:audit", "memoria.read"], group: "Gestão" },
    { id: "departamentos", icon: "🏢", label: "Departamentos", permissions: ["departamentos.read"], group: "Gestão" },
    { id: "usuarios", icon: "👥", label: "Usuários", permissions: ["users:manage_ops", "users:manage_all", "usuarios.read"], group: "Gestão" },
    { id: "roles", icon: "🔐", label: "Roles", permissions: ["roles.read"], sector: true, group: "Gestão" },
  ].filter((item) => (!item.permissions || canAny(...item.permissions))
    && (!item.sector || canManageRoles));

  useEffect(() => {
    if (page === "perfil") return;
    if (nav.length && !nav.some((item) => item.id === page)) setPage(nav[0].id);
  }, [page, user, nav.length]);

  if (API_CONFIG_ERROR) {
    return (
      <main className="login-wrap">
        <section className="login-card" role="alert">
          <div className="login-logo">Configuração necessária</div>
          <div className="login-sub">O painel não consegue localizar a API.</div>
          <div className="login-err">{API_CONFIG_ERROR}</div>
          <div className="login-hint">
            Configure <code>VITE_API_URL</code> com a URL da API e gere o build do
            frontend novamente.
          </div>
        </section>
      </main>
    );
  }
  if (!token || resetFlow) {
    return (
      <LoginPage
        onLogin={(tok, usr) => {
          setResetFlow(false);
          login(tok, usr);
        }}
        onPasswordReset={() => {
          logout();
          setResetFlow(false);
        }}
        onExitResetFlow={() => setResetFlow(false)}
        initialMode={resetFlow ? "reset" : "login"}
        initialResetToken={initialReset.token}
        theme={theme}
        onToggleTheme={toggleTheme}
      />
    );
  }

  const bump = () => setRefreshKey((k) => k + 1);

  return (
    <div className="layout">
      <aside className="sidebar">
        <div className="logo">
          <div className="logo-title"><span className="dot" />Lucía</div>
          <div className="logo-sub">Painel Administrativo</div>
        </div>
        <nav className="nav">
          {["Operação", "Gestão"].map((groupName) => {
            const groupItems = nav.filter((item) => item.group === groupName);
            if (groupItems.length === 0) return null;
            return (
              <div key={groupName} className="nav-group">
                <div className="nav-lbl">{groupName}</div>
                {groupItems.map((p) => (
                  <div key={p.id} className={`nav-item ${page === p.id ? "active" : ""}`} onClick={() => go(p.id)}>
                    <span className="nav-icon">{p.icon}</span>
                    {p.label}
                    {p.badge ? <span className="nav-badge">{p.badge}</span> : null}
                    {p.notif ? <span className="notif-badge">{p.notif}</span> : null}
                  </div>
                ))}
              </div>
            );
          })}
        </nav>
        <div className="sidebar-foot">
          {user && (
            <button
              type="button"
              className={`user-row user-row-btn ${page === "perfil" ? "active" : ""}`}
              onClick={() => go("perfil")}
              title="Editar meu perfil, foto e status"
            >
              <UserAvatar user={user} size={34} showStatus />
              <div style={{ minWidth: 0, textAlign: "left" }}>
                <div className="user-name">{user.nome.split(" ")[0]}</div>
                <div className="user-role">
                  {user.departamento_nome || user.papel_nome || user.papel}
                </div>
                <div className="user-presence-mini">
                  {getPresence(user.status_presenca).label}
                </div>
              </div>
            </button>
          )}
          <button className="logout-btn" onClick={() => go("perfil")}>Meu perfil</button>
          <button className="logout-btn" style={{ marginTop: 6 }} onClick={logout}>Sair da conta</button>
          <div style={{ marginTop: 8 }}>
            <span className={`conn-dot ${online ? "on" : ""}`} />
            {online ? "Tempo real conectado" : "Reconectando…"}
          </div>
        </div>
      </aside>

      <div className="main">
        <div className="topbar">
          <div>
            <div className="topbar-title">{TITLES[page]}</div>
            <div className="topbar-sub">Solicitações internas entre setores</div>
          </div>
          <div className="topbar-actions">
            <TopbarClock />
            <ThemeToggle theme={theme} onToggle={toggleTheme} />
          </div>
        </div>

        <div className="content">
          <Suspense fallback={<div className="loading-line">Carregando…</div>}>
            {page === "dashboard" && canAny("metrics:read", "dashboard.read") && <Dashboard deptos={deptos} deptosByKey={deptosByKey} refreshKey={refreshKey} theme={theme} />}
          </Suspense>
            {page === "protocolos" && canAny("protocol:own", "protocol:queue", "protocolos.read") && <Protocolos deptos={deptos} deptosByKey={deptosByKey} refreshKey={refreshKey} onChanged={bump} permissions={user?.permissoes || []} user={user} focusProtocolNumber={focusProtocolNumber} onProtocolFocused={clearFocusProtocol} />}
            {page === "chat" && can("chat:internal_access") && (
              <Chat
                user={user}
                deptos={deptos}
                wsSend={wsSend}
                lastChatEvent={lastChatEvent}
                onUnreadChange={setUnreadChat}
                onOpenProtocol={openMentionedProtocol}
                onProtocolCreated={bump}
              />
            )}
            {page === "aprovacoes" && canAny("protocol:approve", "aprovacoes.read") && (
              <Aprovacoes
                canDecide={canAny("protocol:approve", "aprovacoes.decide")}
                canScanSla={can("departamentos.update")}
                refreshKey={refreshKey}
                onChanged={bump}
                onOpenProtocol={openMentionedProtocol}
              />
            )}
            {page === "memoria" && canAny("memory:individual", "memory:global_manage", "memory:audit", "memoria.read") && (
              <Memoria
                deptos={deptos}
                user={user}
                canWrite={canAny("memory:individual", "memory:global_manage", "memoria.write")}
                canGlobalManage={can("memory:global_manage")}
                canAudit={can("memory:audit")}
                refreshKey={refreshKey}
                onOpenProtocol={openMentionedProtocol}
              />
            )}
            {page === "departamentos" && can("departamentos.read") && (
              <Departamentos
                deptos={deptos}
                canUpdate={can("departamentos.update")}
                isMaster={user?.papel === "master"}
                onUpdated={reloadDeptos}
              />
            )}
            {page === "roles" && canManageRoles && <Roles canCreate={can("roles.create")} />}
            {page === "usuarios" && canAny("users:manage_ops", "users:manage_all", "usuarios.read") && (
              <Usuarios
                deptos={deptos}
                canUpdate={canAny("users:manage_ops", "users:manage_all", "usuarios.update")}
                user={user}
                onLogout={logout}
                onUserUpdated={(updated) => {
                  session.save(token, updated);
                  setUser(updated);
                }}
              />
            )}
            {page === "mencoes" && can("protocolos.read") && <Mencoes onOpenProtocol={openMentionedProtocol} onUnreadChange={setUnreadMentions} />}
            {page === "notificacoes" && (
              <Notificacoes
                refreshKey={refreshKey}
                onUnreadChange={setUnreadServerNotifs}
                onOpenProtocol={openProtocolFromNotification}
              />
            )}
            {page === "perfil" && user && (
              <Perfil
                user={user}
                deptosByKey={deptosByKey}
                onUserUpdated={(updated) => {
                  session.save(token, updated);
                  setUser(updated);
                }}
                onOpenPasswordModal={() => setSenhaModalAberto(true)}
              />
            )}
            {page !== "perfil" && !nav.some((item) => item.id === page) && <div className="empty-text">Seu papel não possui acesso a esta área.</div>}
        </div>
      </div>
      {senhaModalAberto && <TrocarSenhaModal onClose={() => setSenhaModalAberto(false)} onChanged={logout} />}
    </div>
  );
}

function TopbarClock() {
  const [now, setNow] = useState(() => new Date());

  useEffect(() => {
    const id = setInterval(() => setNow(new Date()), 1000);
    return () => clearInterval(id);
  }, []);

  const hora = now.toLocaleTimeString("pt-BR", { hour: "2-digit", minute: "2-digit" });
  const data = now.toLocaleDateString("pt-BR", {
    weekday: "short",
    day: "2-digit",
    month: "short",
    year: "numeric",
  });

  return (
    <div className="clock-pill" aria-label={`Data e hora atual: ${data}, ${hora}`}>
      <svg className="clock-pill-icon" viewBox="0 0 24 24" width="15" height="15" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
        <circle cx="12" cy="12" r="9" />
        <polyline points="12 7 12 12 15.5 14" />
      </svg>
      <span className="clock-pill-time">{hora}</span>
      <span className="clock-pill-sep" aria-hidden="true" />
      <span className="clock-pill-date">{data}</span>
    </div>
  );
}

function TrocarSenhaModal({ onClose, onChanged }) {
  const toast = useToast();
  const [senhaAtual, setSenhaAtual] = useState("");
  const [senhaNova, setSenhaNova] = useState("");
  const [confirmacao, setConfirmacao] = useState("");
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState("");

  async function submit(event) {
    event.preventDefault();
    if (senhaNova !== confirmacao) {
      setError("A confirmação não corresponde à nova senha.");
      return;
    }
    setSaving(true);
    setError("");
    try {
      const result = await api.post("/auth/trocar-senha", {
        senha_atual: senhaAtual,
        senha_nova: senhaNova,
      });
      toast(result.mensagem || "Senha alterada.");
      onChanged();
    } catch (e) {
      setError(e.message);
      setSaving(false);
    }
  }

  return (
    <Modal
      title="Alterar minha senha"
      onClose={onClose}
      footer={<>
        <button className="btn btn-ghost btn-sm" onClick={onClose} disabled={saving}>Cancelar</button>
        <button className="btn btn-primary btn-sm" type="submit" form="change-password-form"
                disabled={saving || senhaNova.length < 8 || !senhaAtual || senhaNova !== confirmacao}>
          {saving ? "Alterando..." : "Alterar senha"}
        </button>
      </>}
    >
      {error && <div className="login-err" role="alert" style={{ marginBottom: 14 }}>{error}</div>}
      <form id="change-password-form" className="role-form" onSubmit={submit}>
        <div className="fg">
          <label className="fl" htmlFor="current-password">Senha atual *</label>
          <input id="current-password" className="fi" type="password" autoComplete="current-password"
                 required value={senhaAtual} onChange={(event) => setSenhaAtual(event.target.value)} />
        </div>
        <div className="fg">
          <label className="fl" htmlFor="new-password">Nova senha *</label>
          <input id="new-password" className="fi" type="password" autoComplete="new-password"
                 minLength={8} maxLength={72} required value={senhaNova}
                 onChange={(event) => setSenhaNova(event.target.value)} />
        </div>
        <div className="fg">
          <label className="fl" htmlFor="confirm-password">Confirmar nova senha *</label>
          <input id="confirm-password" className="fi" type="password" autoComplete="new-password"
                 minLength={8} maxLength={72} required value={confirmacao}
                 onChange={(event) => setConfirmacao(event.target.value)} />
        </div>
        <div className="form-hint">Após a troca, você precisará entrar novamente.</div>
      </form>
    </Modal>
  );
}
