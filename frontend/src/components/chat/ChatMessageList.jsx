import { useState } from "react";
import { UserAvatar } from "../ui/Badges";
import { fmtDate } from "../../utils/format";
import {
  ONLINE_BADGE,
  PREVIEWABLE_MIME,
  QUICK_REACTIONS,
  fileIcon,
  fmtBytes,
} from "./constants";

function formatTypingLabel(typingUsers) {
  if (!typingUsers.length) return "";
  if (typingUsers.length === 1) return `${typingUsers[0].name} está digitando…`;
  if (typingUsers.length === 2) return `${typingUsers[0].name} e ${typingUsers[1].name} estão digitando…`;
  return `${typingUsers[0].name} e outras ${typingUsers.length - 1} pessoas estão digitando…`;
}

export default function ChatMessageList({
  activeConv,
  otherParticipant,
  userId,
  isAdmin,
  messages,
  loadingMsgs,
  hasMore,
  selectedMsgIds,
  typingUsers,
  searchQuery,
  onlyAttachments,
  onSearchQueryChange,
  onOnlyAttachmentsChange,
  onClearSearch,
  bottomRef,
  onLoadOlder,
  onToggleSelectMsg,
  onClearSelection,
  onConvertToProtocol,
  onOpenAttachment,
  onOpenProtocol,
  onReply,
  onEditMessage,
  onDeleteMessage,
  onToggleReaction,
  onOpenGroupSettings,
}) {
  const [searchOpen, setSearchOpen] = useState(false);
  const [editingMsgId, setEditingMsgId] = useState(null);
  const [editDraft, setEditDraft] = useState("");
  const [savingEdit, setSavingEdit] = useState(false);
  const [reactMenuMsgId, setReactMenuMsgId] = useState(null);

  const otherBadge = otherParticipant
    ? (ONLINE_BADGE[otherParticipant.online_status] || ONLINE_BADGE.OFFLINE)
    : null;
  const searchActive = Boolean(searchQuery.trim() || onlyAttachments);
  const otherParticipants = (activeConv.participants || []).filter((p) => p.id !== userId);

  function startEdit(msg) {
    setEditingMsgId(msg.id);
    setEditDraft(msg.content || "");
    setReactMenuMsgId(null);
  }

  function cancelEdit() {
    setEditingMsgId(null);
    setEditDraft("");
  }

  async function saveEdit(msgId) {
    const trimmed = editDraft.trim();
    if (!trimmed || savingEdit) return;
    setSavingEdit(true);
    try {
      const ok = await onEditMessage(msgId, trimmed);
      if (ok) cancelEdit();
    } finally {
      setSavingEdit(false);
    }
  }

  function jumpToMessage(targetId) {
    const el = document.getElementById(`chat-msg-${targetId}`);
    if (el) {
      el.scrollIntoView({ behavior: "smooth", block: "center" });
    }
  }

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
        <div className="filters">
          <button
            type="button"
            className={`btn btn-sm ${searchOpen || searchActive ? "btn-primary" : "btn-ghost"}`}
            title="Buscar mensagens ou arquivos nesta conversa"
            onClick={() => setSearchOpen((open) => !open)}
          >
            🔍 Buscar
          </button>
          {activeConv.type === "GROUP" && (
            <button
              type="button"
              className="btn btn-ghost btn-sm"
              title="Gerenciar nome e participantes do grupo"
              onClick={onOpenGroupSettings}
            >
              ⚙️ Grupo
            </button>
          )}
          <button
            type="button"
            className="btn btn-primary btn-sm"
            disabled={messages.length === 0}
            onClick={() => onConvertToProtocol(null)}
          >
            📋 Converter em Protocolo
          </button>
        </div>
      </header>

      {(searchOpen || searchActive) && (
        <div className="chat-search-bar">
          <input
            className="input"
            style={{ flex: 1, minWidth: 180 }}
            type="search"
            placeholder="Buscar texto ou nome de arquivo nesta conversa…"
            value={searchQuery}
            onChange={(e) => onSearchQueryChange(e.target.value)}
            autoFocus={searchOpen && !searchActive}
          />
          <button
            type="button"
            className={`btn btn-sm ${onlyAttachments ? "btn-primary" : "btn-ghost"}`}
            aria-pressed={onlyAttachments}
            onClick={() => onOnlyAttachmentsChange((v) => !v)}
          >
            📎 Só anexos
          </button>
          {searchActive && (
            <button
              type="button"
              className="btn btn-ghost btn-sm"
              onClick={() => {
                onClearSearch();
                setSearchOpen(false);
              }}
            >
              Limpar
            </button>
          )}
        </div>
      )}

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
            <div className="empty-text">
              {searchActive
                ? "Nenhuma mensagem encontrada para este filtro."
                : "Envie a primeira mensagem para iniciar a conversa."}
            </div>
          </div>
        ) : (
          messages.map((msg) => {
            const mine = msg.sender_user_id === userId;
            const deleted = Boolean(msg.deleted_at);
            const selected = selectedMsgIds.includes(msg.id);
            const isEditing = editingMsgId === msg.id;
            const canDelete = !deleted && (mine || isAdmin);
            const canEdit = !deleted && mine;
            const readers = mine
              ? otherParticipants.filter(
                (p) => p.last_read_at && new Date(p.last_read_at) >= new Date(msg.created_at),
              )
              : [];

            return (
              <div
                id={`chat-msg-${msg.id}`}
                key={msg.id}
                className={`chat-msg-row ${mine ? "mine" : "theirs"} ${selected ? "selected" : ""}`}
              >
                {!deleted && (
                  <input
                    type="checkbox"
                    className="chat-msg-check"
                    aria-label={`Selecionar mensagem de ${msg.sender_nome}`}
                    checked={selected}
                    onChange={() => onToggleSelectMsg(msg.id)}
                  />
                )}
                <div className={`chat-bubble ${mine ? "chat-bubble-mine" : "chat-bubble-theirs"}`}>
                  <div className="chat-bubble-head">
                    <strong>{mine ? "Você" : msg.sender_nome}</strong>
                    <span>
                      {fmtDate(msg.created_at)}
                      {msg.edited_at && !deleted && (
                        <span className="chat-msg-edited"> · editada</span>
                      )}
                      {mine && !deleted && (
                        <span
                          className={`chat-read-tick ${readers.length > 0 ? "is-read" : ""}`}
                          title={
                            readers.length > 0
                              ? `Lida por ${readers.map((r) => r.name).join(", ")}`
                              : "Enviada"
                          }
                        >
                          {readers.length > 0 ? "✓✓" : "✓"}
                        </span>
                      )}
                    </span>
                  </div>

                  {msg.reply_to && !deleted && (
                    <button
                      type="button"
                      className="chat-reply-quote"
                      onClick={() => jumpToMessage(msg.reply_to.id)}
                    >
                      <strong>{msg.reply_to.sender_user_id === userId ? "Você" : msg.reply_to.sender_nome}</strong>
                      <span>
                        {msg.reply_to.deleted
                          ? "Mensagem apagada"
                          : msg.reply_to.content
                            || (msg.reply_to.anexos_count > 0 ? `📎 ${msg.reply_to.anexos_count} anexo(s)` : "Mensagem")}
                      </span>
                    </button>
                  )}

                  {deleted ? (
                    <div className="chat-msg-deleted">🚫 Mensagem apagada</div>
                  ) : isEditing ? (
                    <div className="chat-edit-box">
                      <textarea
                        className="ft"
                        rows={2}
                        maxLength={4000}
                        value={editDraft}
                        onChange={(e) => setEditDraft(e.target.value)}
                        onKeyDown={(e) => {
                          if (e.key === "Escape") cancelEdit();
                          if (e.key === "Enter" && !e.shiftKey) {
                            e.preventDefault();
                            saveEdit(msg.id);
                          }
                        }}
                        autoFocus
                      />
                      <div className="chat-edit-actions">
                        <button
                          type="button"
                          className="btn btn-ghost btn-sm"
                          onClick={cancelEdit}
                          disabled={savingEdit}
                        >
                          Cancelar
                        </button>
                        <button
                          type="button"
                          className="btn btn-primary btn-sm"
                          onClick={() => saveEdit(msg.id)}
                          disabled={savingEdit || !editDraft.trim()}
                        >
                          {savingEdit ? "Salvando…" : "Salvar"}
                        </button>
                      </div>
                    </div>
                  ) : (
                    <>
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
                    </>
                  )}

                  {!deleted && msg.reactions?.length > 0 && (
                    <div className="chat-reactions-row">
                      {msg.reactions.map((r) => (
                        <button
                          key={r.emoji}
                          type="button"
                          className={`chat-reaction-chip ${r.reacted_by_me ? "mine" : ""}`}
                          title={r.user_names?.join(", ") || r.emoji}
                          onClick={() => onToggleReaction(msg.id, r.emoji)}
                        >
                          <span>{r.emoji}</span>
                          <span>{r.count}</span>
                        </button>
                      ))}
                    </div>
                  )}

                  {!deleted && !isEditing && (
                    <div className="chat-bubble-foot" style={{ display: "flex", justifyContent: "space-between", alignItems: "center", gap: 8, flexWrap: "wrap" }}>
                      <div>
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

                      <div className="chat-msg-actions">
                        <button
                          type="button"
                          className="chat-action-btn"
                          title="Responder esta mensagem"
                          onClick={() => onReply(msg)}
                        >
                          ↩
                        </button>
                        <button
                          type="button"
                          className="chat-action-btn"
                          title="Reagir com emoji"
                          onClick={() => setReactMenuMsgId((cur) => (cur === msg.id ? null : msg.id))}
                        >
                          😊
                        </button>
                        {canEdit && (
                          <button
                            type="button"
                            className="chat-action-btn"
                            title="Editar mensagem"
                            onClick={() => startEdit(msg)}
                          >
                            ✏️
                          </button>
                        )}
                        {canDelete && (
                          <button
                            type="button"
                            className="chat-action-btn danger"
                            title="Apagar mensagem"
                            onClick={() => onDeleteMessage(msg.id)}
                          >
                            🗑️
                          </button>
                        )}
                        {reactMenuMsgId === msg.id && (
                          <div className="chat-quick-react-pop" role="menu" aria-label="Reações rápidas">
                            {QUICK_REACTIONS.map((emoji) => (
                              <button
                                key={emoji}
                                type="button"
                                className="chat-quick-react-btn"
                                onClick={() => {
                                  setReactMenuMsgId(null);
                                  onToggleReaction(msg.id, emoji);
                                }}
                              >
                                {emoji}
                              </button>
                            ))}
                          </div>
                        )}
                      </div>
                    </div>
                  )}
                </div>
              </div>
            );
          })
        )}
        <div ref={bottomRef} />
      </div>

      {typingUsers.length > 0 && (
        <div className="chat-typing-bar" role="status" aria-live="polite">
          {formatTypingLabel(typingUsers)}
        </div>
      )}
    </>
  );
}
