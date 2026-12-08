import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { api } from "../api";
import Modal from "../components/Modal";
import { useToast } from "../components/Toasts";
import { UserAvatar, fmtDate, useDebounced } from "../utils";

const ONLINE_BADGE = {
  ONLINE: { cls: "b-grn", label: "ONLINE" },
  OCUPADO: { cls: "b-amb", label: "OCUPADO" },
  OFFLINE: { cls: "b-gray", label: "OFFLINE" },
};

function fmtTime(iso) {
  if (!iso) return "";
  try {
    return new Date(iso).toLocaleTimeString("pt-BR", { hour: "2-digit", minute: "2-digit" });
  } catch {
    return "";
  }
}

export default function Chat({
  user,
  deptos,
  wsSend,
  lastChatEvent,
  onUnreadChange,
  onOpenProtocol,
  onProtocolCreated,
}) {
  const toast = useToast();
  const isAdmin = ["admin", "master"].includes(user?.papel);

  const [buscaContato, setBuscaContato] = useState("");
  const qContato = useDebounced(buscaContato.trim(), 250);
  const [contacts, setContacts] = useState([]);
  const [loadingContacts, setLoadingContacts] = useState(false);

  const [conversations, setConversations] = useState([]);
  const [loadingConvs, setLoadingConvs] = useState(true);
  const [activeConvId, setActiveConvId] = useState(null);

  const [messages, setMessages] = useState([]);
  const [loadingMsgs, setLoadingMsgs] = useState(false);
  const [hasMore, setHasMore] = useState(false);
  const [nextBefore, setNextBefore] = useState(null);
  const [draft, setDraft] = useState("");
  const [sending, setSending] = useState(false);

  const [selectedMsgIds, setSelectedMsgIds] = useState([]);
  const [groupModal, setGroupModal] = useState(false);
  const [convertModal, setConvertModal] = useState(null);
  const bottomRef = useRef(null);

  const loadConversations = useCallback(() => {
    api.get("/chat/conversations")
      .then((list) => {
        setConversations(list);
        const totalUnread = list.reduce((sum, c) => sum + (c.unread_count || 0), 0);
        onUnreadChange?.(totalUnread);
      })
      .catch((error) => toast(error.message, "error"))
      .finally(() => setLoadingConvs(false));
  }, [onUnreadChange, toast]);

  useEffect(() => {
    loadConversations();
  }, [loadConversations]);

  // Busca de contatos no diretório (sempre carregado para busca direta e modal de grupo)
  useEffect(() => {
    const ctrl = new AbortController();
    setLoadingContacts(true);
    const qs = qContato ? `?q=${encodeURIComponent(qContato)}` : "";
    api.get(`/chat/contacts${qs}`, { signal: ctrl.signal })
      .then(setContacts)
      .catch((error) => {
        if (error.name !== "AbortError") toast(error.message, "error");
      })
      .finally(() => {
        if (!ctrl.signal.aborted) setLoadingContacts(false);
      });
    return () => ctrl.abort();
  }, [qContato, toast]);

  const activeConv = useMemo(
    () => conversations.find((c) => c.id === activeConvId) || null,
    [conversations, activeConvId],
  );

  // Carrega mensagens ao trocar de conversa ativa
  useEffect(() => {
    if (!activeConvId) {
      setMessages([]);
      setHasMore(false);
      setNextBefore(null);
      setSelectedMsgIds([]);
      return;
    }
    const ctrl = new AbortController();
    setLoadingMsgs(true);
    setSelectedMsgIds([]);
    api.get(`/chat/conversations/${activeConvId}/messages?limit=50`, { signal: ctrl.signal })
      .then((page) => {
        setMessages(page.items || []);
        setHasMore(Boolean(page.has_more));
        setNextBefore(page.next_before ?? null);
        requestAnimationFrame(() => bottomRef.current?.scrollIntoView({ behavior: "auto" }));
      })
      .catch((error) => {
        if (error.name !== "AbortError") toast(error.message, "error");
      })
      .finally(() => {
        if (!ctrl.signal.aborted) setLoadingMsgs(false);
      });

    api.post(`/chat/conversations/${activeConvId}/read`, {})
      .then(() => {
        setConversations((prev) => {
          const next = prev.map((c) => (c.id === activeConvId ? { ...c, unread_count: 0 } : c));
          onUnreadChange?.(next.reduce((sum, c) => sum + (c.unread_count || 0), 0));
          return next;
        });
      })
      .catch(() => {});

    return () => ctrl.abort();
  }, [activeConvId, onUnreadChange, toast]);

  // Processa eventos em tempo real recebidos via WebSocket
  useEffect(() => {
    if (!lastChatEvent) return;
    const ev = lastChatEvent;
    const type = ev.type || ev.tipo;

    if (type === "chat_presence") {
      setContacts((prev) => prev.map((c) => {
        if (c.id !== ev.user_id) return c;
        const nextStatus = !ev.is_online
          ? "OFFLINE"
          : (["em_reuniao", "ausente", "volto_ja", "horario_almoco"].includes(c.status_presenca) ? "OCUPADO" : "ONLINE");
        return { ...c, is_online: ev.is_online, online_status: nextStatus };
      }));
      setConversations((prev) => prev.map((conv) => ({
        ...conv,
        participants: conv.participants.map((p) => {
          if (p.id !== ev.user_id) return p;
          const nextStatus = !ev.is_online
            ? "OFFLINE"
            : (["em_reuniao", "ausente", "volto_ja", "horario_almoco"].includes(p.status_presenca) ? "OCUPADO" : "ONLINE");
          return { ...p, is_online: ev.is_online, online_status: nextStatus };
        }),
      })));
      return;
    }

    if (type === "dm_message" && ev.message) {
      const msg = ev.message;
      if (ev.conversation_id === activeConvId) {
        setMessages((prev) => (prev.some((m) => m.id === msg.id) ? prev : [...prev, msg]));
        requestAnimationFrame(() => bottomRef.current?.scrollIntoView({ behavior: "smooth" }));
        if (msg.sender_user_id !== user?.id) {
          api.post(`/chat/conversations/${activeConvId}/read`, {}).catch(() => {});
        }
      }
      setConversations((prev) => {
        const exists = prev.some((c) => c.id === ev.conversation_id);
        if (!exists) {
          loadConversations();
          return prev;
        }
        const updated = prev
          .map((c) => {
            if (c.id !== ev.conversation_id) return c;
            const incUnread = ev.conversation_id !== activeConvId && msg.sender_user_id !== user?.id ? 1 : 0;
            return {
              ...c,
              last_message: msg,
              last_message_at: msg.created_at,
              unread_count: (c.unread_count || 0) + incUnread,
            };
          })
          .sort((a, b) => new Date(b.last_message_at) - new Date(a.last_message_at));
        onUnreadChange?.(updated.reduce((sum, c) => sum + (c.unread_count || 0), 0));
        return updated;
      });
      return;
    }

    if (type === "dm_converted" && ev.conversation_id === activeConvId) {
      const idSet = new Set(ev.message_ids || []);
      setMessages((prev) => prev.map((m) => (
        idSet.has(m.id) ? { ...m, converted_protocol_numero: ev.protocolo_numero } : m
      )));
    }
  }, [lastChatEvent, activeConvId, user?.id, loadConversations, onUnreadChange]);

  async function abrirDm(contact) {
    try {
      const conv = await api.post(`/chat/direct/${contact.id}`, {});
      setConversations((prev) => {
        const rest = prev.filter((c) => c.id !== conv.id);
        return [conv, ...rest];
      });
      setActiveConvId(conv.id);
      setBuscaContato("");
    } catch (error) {
      toast(error.message, "error");
    }
  }

  async function carregarAnteriores() {
    if (!activeConvId || !nextBefore || loadingMsgs) return;
    setLoadingMsgs(true);
    try {
      const page = await api.get(`/chat/conversations/${activeConvId}/messages?limit=50&before=${nextBefore}`);
      setMessages((prev) => {
        const existing = new Set(prev.map((m) => m.id));
        const older = (page.items || []).filter((m) => !existing.has(m.id));
        return [...older, ...prev];
      });
      setHasMore(Boolean(page.has_more));
      setNextBefore(page.next_before ?? null);
    } catch (error) {
      toast(error.message, "error");
    } finally {
      setLoadingMsgs(false);
    }
  }

  async function enviarMensagem(event) {
    event?.preventDefault();
    const content = draft.trim();
    if (!content || !activeConvId || sending) return;
    setDraft("");

    // Tenta envio instantâneo via WebSocket; se offline, usa fallback REST
    const sentViaWs = wsSend?.({
      type: "dm_send",
      conversation_id: activeConvId,
      content,
    });
    if (sentViaWs) return;

    setSending(true);
    try {
      const msg = await api.post(`/chat/conversations/${activeConvId}/messages`, { content });
      setMessages((prev) => (prev.some((m) => m.id === msg.id) ? prev : [...prev, msg]));
      requestAnimationFrame(() => bottomRef.current?.scrollIntoView({ behavior: "smooth" }));
      loadConversations();
    } catch (error) {
      setDraft(content);
      toast(error.message, "error");
    } finally {
      setSending(false);
    }
  }

  function toggleSelectMsg(id) {
    setSelectedMsgIds((prev) => (
      prev.includes(id) ? prev.filter((x) => x !== id) : [...prev, id]
    ));
  }

  function abrirConversaoProtocolo(specificMsg = null) {
    if (!activeConv) return;
    const chosen = specificMsg
      ? [specificMsg]
      : selectedMsgIds.length > 0
        ? messages.filter((m) => selectedMsgIds.includes(m.id))
        : messages.slice(-5);

    const other = activeConv.participants.find((p) => p.id !== user?.id);
    const defaultOrigin = user?.departamento_chave || "";
    const suggestedDest = other?.sector_key && other.sector_key !== defaultOrigin ? other.sector_key : "";

    const lines = chosen.map((m) => `- ${m.sender_nome} (${fmtTime(m.created_at)}): ${m.content}`);
    const prefilledDesc = [
      `Demanda originada no Chat (${activeConv.display_name}):`,
      ...lines,
    ].join("\n");

    setConvertModal({
      conversationId: activeConv.id,
      messageIds: chosen.map((m) => m.id),
      departamento_origem_chave: defaultOrigin,
      departamento_chave: suggestedDest,
      departamento_proximo_chave: "",
      descricao: prefilledDesc,
      critico: false,
    });
  }

  const otherParticipant = activeConv?.type === "DIRECT"
    ? activeConv.participants.find((p) => p.id !== user?.id)
    : null;

  return (
    <div className="chat-shell card">
      <aside className="chat-sidebar">
        <div className="chat-sidebar-head">
          <div className="chat-search-row">
            <input
              className="input"
              style={{ flex: 1, width: "100%" }}
              type="search"
              placeholder="Buscar pessoa ou setor…"
              value={buscaContato}
              onChange={(e) => setBuscaContato(e.target.value)}
            />
            <button
              type="button"
              className="btn btn-primary btn-sm"
              onClick={() => setGroupModal(true)}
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
                      onClick={() => abrirDm(contact)}
                    >
                      <UserAvatar
                        user={{ nome: contact.name, foto_perfil: contact.foto_perfil, status_presenca: contact.is_online ? contact.status_presenca : "ausente" }}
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
                    ? conv.participants.find((p) => p.id !== user?.id)
                    : null;
                  const active = conv.id === activeConvId;
                  return (
                    <button
                      type="button"
                      key={conv.id}
                      className={`chat-list-item ${active ? "active" : ""}`}
                      onClick={() => setActiveConvId(conv.id)}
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
                              ? `${conv.last_message.sender_user_id === user?.id ? "Você: " : ""}${conv.last_message.content}`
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
                        onClick={() => abrirDm(contact)}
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

      <section className="chat-thread">
        {!activeConv ? (
          <div className="empty" style={{ margin: "auto" }}>
            <div className="empty-icon">💬</div>
            <div className="empty-text">
              Selecione uma conversa ou pesquise um colega pelo nome ou setor para começar.
            </div>
          </div>
        ) : (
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
                    {otherParticipant && (
                      <span className={`badge ${(ONLINE_BADGE[otherParticipant.online_status] || ONLINE_BADGE.OFFLINE).cls}`}>
                        <span className="bd" />
                        {(ONLINE_BADGE[otherParticipant.online_status] || ONLINE_BADGE.OFFLINE).label}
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
                onClick={() => abrirConversaoProtocolo(null)}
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
                    onClick={() => abrirConversaoProtocolo(null)}
                  >
                    Converter trecho em Protocolo
                  </button>
                  <button
                    type="button"
                    className="btn btn-ghost btn-sm"
                    onClick={() => setSelectedMsgIds([])}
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
                    onClick={carregarAnteriores}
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
                  const mine = msg.sender_user_id === user?.id;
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
                        onChange={() => toggleSelectMsg(msg.id)}
                      />
                      <div className={`chat-bubble ${mine ? "chat-bubble-mine" : "chat-bubble-theirs"}`}>
                        <div className="chat-bubble-head">
                          <strong>{mine ? "Você" : msg.sender_nome}</strong>
                          <span>{fmtDate(msg.created_at)}</span>
                        </div>
                        <div className="chat-bubble-body">{msg.content}</div>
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
                              onClick={() => abrirConversaoProtocolo(msg)}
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

            <form className="chat-composer" onSubmit={enviarMensagem}>
              <textarea
                className="ft chat-composer-input"
                rows={2}
                maxLength={4000}
                placeholder={`Mensagem para ${activeConv.display_name}… (Enter envia, Shift+Enter quebra linha)`}
                value={draft}
                onChange={(e) => setDraft(e.target.value)}
                onKeyDown={(e) => {
                  if (e.key === "Enter" && !e.shiftKey) {
                    e.preventDefault();
                    enviarMensagem();
                  }
                }}
              />
              <button
                type="submit"
                className="btn btn-primary"
                disabled={sending || !draft.trim()}
              >
                {sending ? "…" : "Enviar"}
              </button>
            </form>
          </>
        )}
      </section>

      {groupModal && (
        <ModalNovoGrupo
          contacts={contacts}
          onClose={() => setGroupModal(false)}
          onCreated={(conv) => {
            setGroupModal(false);
            setConversations((prev) => [conv, ...prev.filter((c) => c.id !== conv.id)]);
            setActiveConvId(conv.id);
          }}
        />
      )}

      {convertModal && (
        <ModalConverterProtocolo
          initial={convertModal}
          deptos={deptos}
          isAdmin={isAdmin}
          onClose={() => setConvertModal(null)}
          onConverted={(protocol) => {
            setConvertModal(null);
            setSelectedMsgIds([]);
            onProtocolCreated?.();
            toast(`Protocolo ${protocol.numero} criado a partir do Chat.`);
            onOpenProtocol?.(protocol.numero);
          }}
        />
      )}
    </div>
  );
}

function ModalNovoGrupo({ contacts, onClose, onCreated }) {
  const toast = useToast();
  const [name, setName] = useState("");
  const [filter, setFilter] = useState("");
  const [selectedIds, setSelectedIds] = useState([]);
  const [saving, setSaving] = useState(false);

  const visible = contacts.filter((c) => (
    !filter.trim()
    || c.name.toLocaleLowerCase().includes(filter.toLocaleLowerCase())
    || (c.sector || "").toLocaleLowerCase().includes(filter.toLocaleLowerCase())
  ));

  const toggle = (id) => setSelectedIds((cur) => (
    cur.includes(id) ? cur.filter((x) => x !== id) : [...cur, id]
  ));

  async function submit(e) {
    e.preventDefault();
    if (!name.trim() || selectedIds.length === 0) {
      toast("Informe o nome do grupo e escolha pelo menos 1 participante.", "error");
      return;
    }
    setSaving(true);
    try {
      const conv = await api.post("/chat/groups", {
        name: name.trim(),
        participant_ids: selectedIds,
      });
      toast(`Grupo "${conv.display_name}" criado.`);
      onCreated(conv);
    } catch (error) {
      toast(error.message, "error");
    } finally {
      setSaving(false);
    }
  }

  return (
    <Modal
      title="Criar grupo rápido entre setores"
      onClose={onClose}
      footer={<>
        <button className="btn btn-ghost btn-sm" onClick={onClose} disabled={saving}>Cancelar</button>
        <button
          className="btn btn-primary btn-sm"
          type="submit"
          form="new-group-form"
          disabled={saving || !name.trim() || selectedIds.length === 0}
        >
          {saving ? "Criando…" : `Criar grupo (${selectedIds.length + 1})`}
        </button>
      </>}
    >
      <form id="new-group-form" onSubmit={submit}>
        <div className="fg">
          <label className="fl" htmlFor="group-name">Nome do grupo *</label>
          <input
            id="group-name"
            className="fi"
            required
            minLength={2}
            maxLength={120}
            placeholder="ex.: Alinhamento Folha"
            value={name}
            onChange={(e) => setName(e.target.value)}
            autoFocus
          />
        </div>
        <div className="fg">
          <label className="fl" htmlFor="group-search">Selecionar participantes ({selectedIds.length} selecionado(s))</label>
          <input
            id="group-search"
            className="fi"
            type="search"
            placeholder="Filtrar por nome ou setor…"
            value={filter}
            onChange={(e) => setFilter(e.target.value)}
            style={{ marginBottom: 8 }}
          />
          <div className="role-permissions" style={{ maxHeight: 240, margin: 0 }}>
            {visible.map((c) => (
              <label className="role-permission" key={c.id}>
                <input
                  type="checkbox"
                  checked={selectedIds.includes(c.id)}
                  onChange={() => toggle(c.id)}
                />
                <span>
                  <strong>{c.name}</strong>
                  <span className="card-sub" style={{ display: "block" }}>
                    {c.sector ? `${c.sector_icone || ""} ${c.sector}` : c.role_nome} · {c.online_status}
                  </span>
                </span>
              </label>
            ))}
          </div>
        </div>
      </form>
    </Modal>
  );
}

function ModalConverterProtocolo({ initial, deptos, isAdmin, onClose, onConverted }) {
  const toast = useToast();
  const [f, setF] = useState(initial);
  const [saving, setSaving] = useState(false);

  async function submit(e) {
    e.preventDefault();
    if ((isAdmin && !f.departamento_origem_chave) || !f.departamento_chave || !f.descricao.trim()) {
      toast("Selecione os setores e preencha a descrição.", "error");
      return;
    }
    setSaving(true);
    try {
      const payload = {
        message_ids: f.messageIds,
        departamento_chave: f.departamento_chave,
        departamento_proximo_chave: f.departamento_proximo_chave || null,
        descricao: f.descricao.trim(),
        critico: f.critico,
      };
      if (isAdmin) payload.departamento_origem_chave = f.departamento_origem_chave;
      const protocol = await api.post(
        `/chat/conversations/${f.conversationId}/convert-protocol`,
        payload,
      );
      onConverted(protocol);
    } catch (error) {
      toast(error.message, "error");
    } finally {
      setSaving(false);
    }
  }

  return (
    <Modal
      title="Converter conversa em Protocolo"
      wide
      onClose={onClose}
      footer={<>
        <button className="btn btn-ghost btn-sm" onClick={onClose} disabled={saving}>Cancelar</button>
        <button className="btn btn-primary btn-sm" type="submit" form="convert-chat-form" disabled={saving}>
          {saving ? "Abrindo protocolo…" : "Abrir protocolo"}
        </button>
      </>}
    >
      <form id="convert-chat-form" onSubmit={submit}>
        <div className="g2">
          {isAdmin ? (
            <div className="fg">
              <label className="fl">Setor de origem *</label>
              <select
                className="fs"
                required
                value={f.departamento_origem_chave}
                onChange={(e) => setF((cur) => ({ ...cur, departamento_origem_chave: e.target.value }))}
              >
                <option value="">Selecione…</option>
                {deptos.map((d) => <option key={d.chave} value={d.chave}>{d.icone} {d.nome}</option>)}
              </select>
            </div>
          ) : (
            <div className="fg">
              <label className="fl">Setor de origem</label>
              <div className="fi" aria-readonly="true">
                {deptos.find((d) => d.chave === f.departamento_origem_chave)?.nome || "Seu setor"}
              </div>
            </div>
          )}

          <div className="fg">
            <label className="fl">Setor de destino *</label>
            <select
              className="fs"
              required
              value={f.departamento_chave}
              onChange={(e) => setF((cur) => ({ ...cur, departamento_chave: e.target.value }))}
            >
              <option value="">Selecione…</option>
              {deptos
                .filter((d) => d.chave !== f.departamento_origem_chave)
                .map((d) => <option key={d.chave} value={d.chave}>{d.icone} {d.nome}</option>)}
            </select>
          </div>
        </div>

        <div className="fg">
          <label className="fl">Próximo setor (opcional)</label>
          <select
            className="fs"
            value={f.departamento_proximo_chave}
            onChange={(e) => setF((cur) => ({ ...cur, departamento_proximo_chave: e.target.value }))}
          >
            <option value="">Sem segunda etapa</option>
            {deptos
              .filter((d) => d.chave !== f.departamento_origem_chave && d.chave !== f.departamento_chave)
              .map((d) => <option key={d.chave} value={d.chave}>{d.icone} {d.nome}</option>)}
          </select>
        </div>

        <div className="fg">
          <label className="fl">Descrição (contexto extraído da conversa) *</label>
          <textarea
            className="ft"
            style={{ minHeight: 140 }}
            required
            value={f.descricao}
            onChange={(e) => setF((cur) => ({ ...cur, descricao: e.target.value }))}
          />
        </div>

        <label className="role-permission" style={{ paddingTop: 2 }}>
          <input
            type="checkbox"
            checked={f.critico}
            onChange={(e) => setF((cur) => ({ ...cur, critico: e.target.checked }))}
          />
          <span>Protocolo crítico (exige aprovação humana para encerrar)</span>
        </label>
      </form>
    </Modal>
  );
}
