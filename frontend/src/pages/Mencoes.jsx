import { useCallback, useEffect, useState } from "react";
import { api } from "../services/api";
import { useToast } from "../components/ui/Toasts";

function dataFormatada(value) {
  return new Date(value).toLocaleString("pt-BR", {
    dateStyle: "short",
    timeStyle: "short",
  });
}

export default function Mencoes({ onOpenProtocol, onUnreadChange }) {
  const toast = useToast();
  const [items, setItems] = useState([]);
  const [unreadCount, setUnreadCount] = useState(0);
  const [loading, setLoading] = useState(true);

  const carregar = useCallback(async () => {
    setLoading(true);
    try {
      const data = await api.get("/notificacoes/mencoes?limit=100");
      setItems(data.items);
      setUnreadCount(data.unread_count);
      onUnreadChange(data.unread_count);
    } catch (error) {
      toast(error.message, "error");
    } finally {
      setLoading(false);
    }
  }, [onUnreadChange, toast]);

  useEffect(() => {
    carregar();
  }, [carregar]);

  async function marcarLida(item) {
    if (item.read_at) return item;
    try {
      const atualizada = await api.patch(`/notificacoes/mencoes/${item.id}/lida`, {});
      setItems((current) => current.map((entry) => (
        entry.id === item.id ? atualizada : entry
      )));
      setUnreadCount((count) => Math.max(0, count - 1));
      onUnreadChange((count) => Math.max(0, count - 1));
      return atualizada;
    } catch (error) {
      toast(error.message, "error");
      return null;
    }
  }

  async function abrirProtocolo(item) {
    const atualizada = await marcarLida(item);
    if (item.read_at || atualizada) onOpenProtocol(item.protocolo_numero);
  }

  return (
    <div className="card">
      <div className="card-hd">
        <div>
          <div className="card-title">Menções para você</div>
          <div className="card-sub">
            {unreadCount} não lida(s) · notificações vinculadas à sua conta
          </div>
        </div>
        <button className="btn btn-ghost btn-sm" onClick={carregar} disabled={loading}>
          {loading ? "Atualizando…" : "Atualizar"}
        </button>
      </div>
      {loading && items.length === 0 ? (
        <div className="loading-line">Carregando menções…</div>
      ) : items.length === 0 ? (
        <div className="empty">
          <div className="empty-icon">@</div>
          <div className="empty-text">Você ainda não foi mencionado em comentários internos.</div>
        </div>
      ) : (
        <div className="mentions-list">
          {items.map((item) => (
            <article
              className={`mention-item ${item.read_at ? "" : "mention-unread"}`}
              key={item.id}
            >
              <div className="mention-item-head">
                <div>
                  <strong>{item.autor_nome} mencionou você</strong>
                  <div className="mention-meta">
                    Protocolo {item.protocolo_numero} · {dataFormatada(item.created_at)}
                  </div>
                </div>
                {!item.read_at && <span className="mention-new">Nova</span>}
              </div>
              <p className="mention-comment">{item.comentario}</p>
              <button
                className="btn btn-primary btn-sm"
                onClick={() => abrirProtocolo(item)}
              >
                Ver protocolo
              </button>
            </article>
          ))}
        </div>
      )}
    </div>
  );
}
