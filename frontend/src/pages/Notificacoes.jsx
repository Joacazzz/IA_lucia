import { useCallback, useEffect, useState } from "react";
import { api } from "../services/api";
import { useToast } from "../components/ui/Toasts";
import { fmtDate } from "../utils/format";

const FILTROS = [
  { key: "todas", label: "Todas" },
  { key: "nao_lidas", label: "Não lidas" },
  { key: "sla", label: "SLA / Atrasos" },
  { key: "atribuido_voce", label: "Atribuídos a mim" },
  { key: "chegou_setor", label: "Meu setor" },
  { key: "nova_mencao", label: "Menções" },
];

const TIPO_META = {
  sla_alerta: { icon: "⏰", cls: "b-amb", label: "Alerta SLA" },
  sla_escalonado: { icon: "🚨", cls: "b-red", label: "SLA estourado" },
  protocolo_parado: { icon: "⏳", cls: "b-amb", label: "Parado" },
  atribuido_voce: { icon: "👤", cls: "b-acc", label: "Atribuído a você" },
  chegou_setor: { icon: "📥", cls: "b-acc", label: "Chegou no setor" },
  nova_mencao: { icon: "@", cls: "b-grn", label: "Menção" },
};

export default function Notificacoes({ refreshKey, onUnreadChange, onOpenProtocol }) {
  const toast = useToast();
  const [filtro, setFiltro] = useState("todas");
  const [items, setItems] = useState([]);
  const [unreadCount, setUnreadCount] = useState(0);
  const [total, setTotal] = useState(0);
  const [loading, setLoading] = useState(true);
  const [markingAll, setMarkingAll] = useState(false);

  const carregar = useCallback((signal) => {
    const params = new URLSearchParams({ limit: "60" });
    if (filtro === "nao_lidas") params.set("somente_nao_lidas", "true");
    else if (filtro !== "todas") params.set("tipo", filtro);

    return api.get(`/notificacoes?${params.toString()}`, { signal })
      .then((res) => {
        setItems(res.items || []);
        setUnreadCount(res.unread_count || 0);
        setTotal(res.total || 0);
        onUnreadChange?.(res.unread_count || 0);
      })
      .catch((error) => {
        if (error.name !== "AbortError") toast(error.message, "error");
      })
      .finally(() => {
        if (!signal?.aborted) setLoading(false);
      });
  }, [filtro, onUnreadChange, toast]);

  useEffect(() => {
    const ctrl = new AbortController();
    setLoading(true);
    carregar(ctrl.signal);
    return () => ctrl.abort();
  }, [carregar, refreshKey]);

  async function abrirNotificacao(item) {
    if (!item.read_at) {
      try {
        const updated = await api.patch(`/notificacoes/${item.id}/lida`, {});
        setItems((prev) => prev.map((n) => (n.id === item.id ? updated : n)));
        setUnreadCount((count) => {
          const next = Math.max(0, count - 1);
          onUnreadChange?.(next);
          return next;
        });
      } catch (error) {
        toast(error.message, "error");
      }
    }
    if (item.protocolo_numero) {
      onOpenProtocol?.(item.protocolo_numero);
    }
  }

  async function marcarTodasLidas() {
    setMarkingAll(true);
    try {
      await api.post("/notificacoes/marcar-todas-lidas", {});
      const nowIso = new Date().toISOString();
      setItems((prev) => prev.map((n) => (n.read_at ? n : { ...n, read_at: nowIso })));
      setUnreadCount(0);
      onUnreadChange?.(0);
      toast("Todas as notificações foram marcadas como lidas.");
    } catch (error) {
      toast(error.message, "error");
    } finally {
      setMarkingAll(false);
    }
  }

  return (
    <div className="card">
      <div className="card-hd">
        <div>
          <div className="card-title">Central de Notificações</div>
          <div className="card-sub">
            {total} notificação(ões) · {unreadCount} não lida(s) — alertas de SLA, atribuições, chegadas no setor e menções ficam salvos mesmo offline
          </div>
        </div>
        {unreadCount > 0 && (
          <button
            type="button"
            className="btn btn-ghost btn-sm"
            disabled={markingAll}
            onClick={marcarTodasLidas}
          >
            {markingAll ? "Marcando…" : "Marcar todas como lidas"}
          </button>
        )}
      </div>

      <div className="protocol-toolbar">
        <div className="segmented-pills" role="group" aria-label="Filtrar notificações">
          {FILTROS.map((f) => (
            <button
              key={f.key}
              type="button"
              className={`segmented-pill ${filtro === f.key ? "active" : ""}`}
              onClick={() => setFiltro(f.key)}
            >
              {f.label}
              {f.key === "nao_lidas" && unreadCount > 0 ? ` (${unreadCount})` : ""}
            </button>
          ))}
        </div>
      </div>

      {loading ? (
        <div className="loading-line">Carregando notificações…</div>
      ) : items.length === 0 ? (
        <div className="empty">
          <div className="empty-icon">🔔</div>
          <div className="empty-text">
            Nenhuma notificação para este filtro. Alertas de SLA, protocolos atribuídos a você e demandas do seu setor aparecerão aqui automaticamente.
          </div>
        </div>
      ) : (
        items.map((n) => {
          const meta = TIPO_META[n.tipo] || { icon: "🔔", cls: "b-gray", label: n.tipo };
          const unread = !n.read_at;
          return (
            <button
              type="button"
              key={n.id}
              className="notif-item notif-link"
              style={{
                background: unread ? "var(--acc-g)" : undefined,
                borderLeft: unread ? "3px solid var(--acc)" : "3px solid transparent",
              }}
              onClick={() => abrirNotificacao(n)}
              aria-label={n.protocolo_numero ? `Abrir protocolo ${n.protocolo_numero}: ${n.mensagem}` : n.mensagem}
            >
              <div className={`notif-icon ${n.severidade === "critical" ? "ni-update" : "ni-new"}`}>
                {meta.icon}
              </div>
              <div style={{ flex: 1, minWidth: 0 }}>
                <div style={{ display: "flex", alignItems: "center", gap: 8, flexWrap: "wrap", marginBottom: 3 }}>
                  <strong style={{ fontSize: 13.5, color: "var(--t)" }}>{n.titulo}</strong>
                  <span className={`badge ${meta.cls}`} style={{ fontSize: 10, padding: "1px 7px" }}>
                    <span className="bd" />
                    {meta.label}
                  </span>
                  {unread && (
                    <span className="trigger-pill" style={{ fontSize: 10 }}>Nova</span>
                  )}
                </div>
                <div className="notif-msg">{n.mensagem}</div>
                <div className="notif-time">
                  {fmtDate(n.created_at)}
                  {n.protocolo_numero ? ` · Abrir protocolo ${n.protocolo_numero}` : ""}
                </div>
              </div>
            </button>
          );
        })
      )}
    </div>
  );
}
