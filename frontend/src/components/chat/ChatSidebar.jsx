import { UserAvatar } from "../ui/Badges";
import { ONLINE_BADGE, fmtTime, summarizeLastMessage } from "./constants";

export default function ChatSidebar({
  userId,
  buscaContato,
  onBuscaChange,
  contacts,
  loadingContacts,
  conversations,
  loadingConvs,
  activeConvId,
  onSelectConversation,
  onOpenDm,
  onOpenNewGroup,
}) {
  return (
    <aside className="chat-sidebar">
      <div className="chat-sidebar-head">
        <div className="chat-search-row">
          <input
            className="input"
            style={{ flex: 1, width: "100%" }}
            type="search"
            placeholder="Buscar pessoa ou setor…"
            value={buscaContato}
            onChange={(e) => onBuscaChange(e.target.value)}
          />
          <button
            type="button"
            className="btn btn-primary btn-sm"
            onClick={onOpenNewGroup}
            title="Criar grupo rápido entre setores"
          >
            + Grupo
          </button>
        </div>
      </div>

      <div className="chat-sidebar-body">
        {buscaContato.trim() ? (
          <div>
            <div className="chat-section-lbl">Diretório de contatos</div>
            {loadingContacts ? (
              <div className="loading-line">Buscando…</div>
            ) : contacts.length === 0 ? (
              <div className="empty" style={{ padding: 24 }}>
                <div className="empty-text">Nenhum contato encontrado.</div>
              </div>
            ) : (
              contacts.map((contact) => {
                const badge = ONLINE_BADGE[contact.online_status] || ONLINE_BADGE.OFFLINE;
                return (
                  <button
                    type="button"
                    key={contact.id}
                    className="chat-list-item"
                    onClick={() => onOpenDm(contact)}
                  >
                    <UserAvatar
                      user={{
                        nome: contact.name,
                        foto_perfil: contact.foto_perfil,
                        status_presenca: contact.is_online ? contact.status_presenca : "ausente",
                      }}
                      size={36}
                      showStatus
                    />
                    <div className="chat-list-meta">
                      <div className="chat-list-top">
                        <strong>{contact.name}</strong>
                        <span className={`badge ${badge.cls}`} style={{ fontSize: 9.5, padding: "1px 6px" }}>
                          <span className="bd" />
                          {badge.label}
                        </span>
                      </div>
                      <div className="chat-list-sub">
                        {contact.sector ? `${contact.sector_icone || ""} ${contact.sector}` : contact.role_nome}
                      </div>
                    </div>
                  </button>
                );
              })
            )}
          </div>
        ) : (
          <>
            <div className="chat-section-lbl">Conversas ({conversations.length})</div>
            {loadingConvs ? (
              <div className="loading-line">Carregando conversas…</div>
            ) : conversations.length === 0 ? (
              <div className="chat-empty-hint">
                Nenhuma conversa ainda. Pesquise um colega acima ou clique em um contato abaixo.
              </div>
            ) : (
              conversations.map((conv) => {
                const other = conv.type === "DIRECT"
                  ? conv.participants.find((p) => p.id !== userId)
                  : null;
                const active = conv.id === activeConvId;
                return (
                  <button
                    type="button"
                    key={conv.id}
                    className={`chat-list-item ${active ? "active" : ""}`}
                    onClick={() => onSelectConversation(conv.id)}
                  >
                    {conv.type === "GROUP" ? (
                      <span className="chat-group-avatar" aria-hidden="true">👥</span>
                    ) : (
                      <UserAvatar
                        user={{
                          nome: other?.name || conv.display_name,
                          foto_perfil: other?.foto_perfil,
                          status_presenca: other?.is_online ? other.status_presenca : "ausente",
                        }}
                        size={36}
                        showStatus
                      />
                    )}
                    <div className="chat-list-meta">
                      <div className="chat-list-top">
                        <strong>{conv.display_name}</strong>
                        <span className="chat-list-time">{fmtTime(conv.last_message_at)}</span>
                      </div>
                      <div className="chat-list-bottom">
                        <span className="chat-list-sub">
                          {conv.last_message
                            ? summarizeLastMessage(conv.last_message, userId)
                            : (conv.type === "GROUP" ? `${conv.participants.length} participantes` : (other?.sector || "Sem mensagens"))}
                        </span>
                        {conv.unread_count > 0 && (
                          <span className="notif-badge">{conv.unread_count}</span>
                        )}
                      </div>
                    </div>
                  </button>
                );
              })
            )}

            {contacts.length > 0 && (
              <>
                <div className="chat-section-lbl" style={{ marginTop: 10 }}>
                  Equipe ({contacts.filter((c) => c.is_online).length} online)
                </div>
                {contacts.slice(0, 12).map((contact) => {
                  const badge = ONLINE_BADGE[contact.online_status] || ONLINE_BADGE.OFFLINE;
                  return (
                    <button
                      type="button"
                      key={contact.id}
                      className="chat-list-item chat-list-compact"
                      onClick={() => onOpenDm(contact)}
                    >
                      <UserAvatar
                        user={{
                          nome: contact.name,
                          foto_perfil: contact.foto_perfil,
                          status_presenca: contact.is_online ? contact.status_presenca : "ausente",
                        }}
                        size={28}
                        showStatus
                      />
                      <div className="chat-list-meta">
                        <div className="chat-list-top">
                          <strong>{contact.name}</strong>
                          <span className={`badge ${badge.cls}`} style={{ fontSize: 9.5, padding: "1px 6px" }}>
                            <span className="bd" />
                            {badge.label}
                          </span>
                        </div>
                        <div className="chat-list-sub">{contact.sector || contact.role_nome}</div>
                      </div>
                    </button>
                  );
                })}
              </>
            )}
          </>
        )}
      </div>
    </aside>
  );
}
