import { UserAvatar, fmtDate } from "../../utils";
import { ONLINE_BADGE, PREVIEWABLE_MIME, fileIcon, fmtBytes } from "./constants";

export default function ChatMessageList({
  activeConv,
  otherParticipant,
  userId,
  messages,
  loadingMsgs,
  hasMore,
  selectedMsgIds,
  bottomRef,
  onLoadOlder,
  onToggleSelectMsg,
  onClearSelection,
  onConvertToProtocol,
  onOpenAttachment,
  onOpenProtocol,
}) {
  const otherBadge = otherParticipant
    ? (ONLINE_BADGE[otherParticipant.online_status] || ONLINE_BADGE.OFFLINE)
    : null;

  return (
    <>
      <header className="chat-thread-head">
        <div style={{ display: "flex", alignItems: "center", gap: 11, minWidth: 0 }}>
          {activeConv.type === "GROUP" ? (
            <span className="chat-group-avatar" aria-hidden="true">👥</span>
          ) : (
            <UserAvatar
              user={{
                nome: otherParticipant?.name || activeConv.display_name,
                foto_perfil: otherParticipant?.foto_perfil,
                status_presenca: otherParticipant?.is_online ? otherParticipant.status_presenca : "ausente",
              }}
              size={38}
              showStatus
            />
          )}
          <div style={{ minWidth: 0 }}>
            <div className="card-title" style={{ display: "flex", alignItems: "center", gap: 8, flexWrap: "wrap" }}>
              <span>{activeConv.display_name}</span>
              {otherBadge && (
                <span className={`badge ${otherBadge.cls}`}>
                  <span className="bd" />
                  {otherBadge.label}
                </span>
              )}
            </div>
            <div className="card-sub">
              {activeConv.type === "GROUP"
                ? activeConv.participants.map((p) => `${p.name}${p.sector ? ` (${p.sector})` : ""}`).join(", ")
                : (otherParticipant?.sector ? `${otherParticipant.sector_icone || ""} ${otherParticipant.sector}` : otherParticipant?.email)}
            </div>
          </div>
        </div>
        <button
          type="button"
          className="btn btn-primary btn-sm"
          disabled={messages.length === 0}
          onClick={() => onConvertToProtocol(null)}
        >
          📋 Converter em Protocolo
        </button>
      </header>

      {selectedMsgIds.length > 0 && (
        <div className="chat-selection-bar">
          <span><strong>{selectedMsgIds.length}</strong> mensagem(ns) selecionada(s)</span>
          <div className="filters">
            <button
              type="button"
              className="btn btn-primary btn-sm"
              onClick={() => onConvertToProtocol(null)}
            >
              Converter trecho em Protocolo
            </button>
            <button
              type="button"
              className="btn btn-ghost btn-sm"
              onClick={onClearSelection}
            >
              Cancelar seleção
            </button>
          </div>
        </div>
      )}

      <div className="chat-messages">
        {hasMore && (
          <div style={{ textAlign: "center", marginBottom: 10 }}>
            <button
              type="button"
              className="btn btn-ghost btn-sm"
              disabled={loadingMsgs}
              onClick={onLoadOlder}
            >
              {loadingMsgs ? "Carregando…" : "↑ Carregar mensagens anteriores"}
            </button>
          </div>
        )}

        {loadingMsgs && messages.length === 0 ? (
          <div className="loading-line">Carregando histórico…</div>
        ) : messages.length === 0 ? (
          <div className="empty">
            <div className="empty-text">Envie a primeira mensagem para iniciar a conversa.</div>
          </div>
        ) : (
          messages.map((msg) => {
            const mine = msg.sender_user_id === userId;
            const selected = selectedMsgIds.includes(msg.id);
            return (
              <div
                key={msg.id}
                className={`chat-msg-row ${mine ? "mine" : "theirs"} ${selected ? "selected" : ""}`}
              >
                <input
                  type="checkbox"
                  className="chat-msg-check"
                  aria-label={`Selecionar mensagem de ${msg.sender_nome}`}
                  checked={selected}
                  onChange={() => onToggleSelectMsg(msg.id)}
                />
                <div className={`chat-bubble ${mine ? "chat-bubble-mine" : "chat-bubble-theirs"}`}>
                  <div className="chat-bubble-head">
                    <strong>{mine ? "Você" : msg.sender_nome}</strong>
                    <span>{fmtDate(msg.created_at)}</span>
                  </div>
                  {msg.content && (
                    <div className="chat-bubble-body">{msg.content}</div>
                  )}
                  {msg.anexos?.length > 0 && (
                    <div className="chat-msg-attachments">
                      {msg.anexos.map((anexo) => {
                        const canPreview = PREVIEWABLE_MIME.has(anexo.content_type);
                        return (
                          <div key={anexo.id} className="chat-att-card">
                            <span className="chat-att-icon" aria-hidden="true">
                              {fileIcon(anexo.content_type)}
                            </span>
                            <div className="chat-att-info">
                              <strong className="chat-att-name" title={anexo.nome_arquivo}>
                                {anexo.nome_arquivo}
                              </strong>
                              <span className="chat-att-meta">{fmtBytes(anexo.tamanho_bytes)}</span>
                            </div>
                            <div className="chat-att-actions">
                              {canPreview && (
                                <button
                                  type="button"
                                  className="btn btn-ghost btn-sm"
                                  onClick={() => onOpenAttachment(anexo, false)}
                                >
                                  Ver
                                </button>
                              )}
                              <button
                                type="button"
                                className="btn btn-ghost btn-sm"
                                onClick={() => onOpenAttachment(anexo, true)}
                              >
                                Baixar
                              </button>
                            </div>
                          </div>
                        );
                      })}
                    </div>
                  )}
                  <div className="chat-bubble-foot">
                    {msg.converted_protocol_numero ? (
                      <button
                        type="button"
                        className="auth-link"
                        style={{ fontSize: 11.5 }}
                        onClick={() => onOpenProtocol(msg.converted_protocol_numero)}
                      >
                        📋 Protocolo {msg.converted_protocol_numero}
                      </button>
                    ) : (
                      <button
                        type="button"
                        className="chat-convert-inline"
                        onClick={() => onConvertToProtocol(msg)}
                      >
                        Converter em Protocolo
                      </button>
                    )}
                  </div>
                </div>
              </div>
            );
          })
        )}
        <div ref={bottomRef} />
      </div>
    </>
  );
}
