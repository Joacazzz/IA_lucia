import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { api } from "../services/api";
import AttachmentPreviewModal from "../components/ui/AttachmentPreviewModal";
import { useToast } from "../components/ui/Toasts";
import ChatComposer from "../components/chat/ChatComposer";
import ChatMessageList from "../components/chat/ChatMessageList";
import ChatSidebar from "../components/chat/ChatSidebar";
import ConvertProtocolModal from "../components/chat/ConvertProtocolModal";
import GroupSettingsModal from "../components/chat/GroupSettingsModal";
import NewGroupModal from "../components/chat/NewGroupModal";
import {
  ALLOWED_CHAT_MIME,
  MAX_CHAT_FILES,
  MAX_CHAT_FILE_BYTES,
  PREVIEWABLE_MIME,
  fileToBase64,
  fmtTime,
  resolveFileMime,
} from "../components/chat/constants";
import { useDebounced } from "../hooks/useDebounced";

function computeOnlineStatus(isOnline, statusPresenca) {
  if (!isOnline) return "OFFLINE";
  return ["em_reuniao", "ausente", "volto_ja", "horario_almoco"].includes(statusPresenca)
    ? "OCUPADO"
    : "ONLINE";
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
  const [searchQuery, setSearchQuery] = useState("");
  const qMsg = useDebounced(searchQuery.trim(), 250);
  const [onlyAttachments, setOnlyAttachments] = useState(false);

  const [draft, setDraft] = useState("");
  const [replyTo, setReplyTo] = useState(null);
  const [pendingFiles, setPendingFiles] = useState([]);
  const [previewAttachment, setPreviewAttachment] = useState(null);
  const [sending, setSending] = useState(false);

  const [typingByConv, setTypingByConv] = useState({});
  const [selectedMsgIds, setSelectedMsgIds] = useState([]);
  const [groupModal, setGroupModal] = useState(false);
  const [groupSettingsOpen, setGroupSettingsOpen] = useState(false);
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

  // Limpa object URL do preview ao desmontar
  useEffect(() => () => {
    if (previewAttachment?.url) URL.revokeObjectURL(previewAttachment.url);
  }, [previewAttachment]);

  // Expira indicadores de digitação parados após 4 segundos
  useEffect(() => {
    const hasTyping = Object.values(typingByConv).some((map) => Object.keys(map || {}).length > 0);
    if (!hasTyping) return undefined;
    const interval = setInterval(() => {
      const cutoff = Date.now() - 4000;
      setTypingByConv((prev) => {
        let changed = false;
        const next = {};
        for (const [cid, usersMap] of Object.entries(prev)) {
          const kept = {};
          for (const [uid, info] of Object.entries(usersMap || {})) {
            if (info.ts > cutoff) {
              kept[uid] = info;
            } else {
              changed = true;
            }
          }
          if (Object.keys(kept).length > 0) next[cid] = kept;
        }
        return changed ? next : prev;
      });
    }, 1000);
    return () => clearInterval(interval);
  }, [typingByConv]);

  // Reseta estado da conversa ao trocar de thread
  useEffect(() => {
    setSelectedMsgIds([]);
    setPendingFiles([]);
    setReplyTo(null);
    setSearchQuery("");
    setOnlyAttachments(false);
    setGroupSettingsOpen(false);
  }, [activeConvId]);

  // Carrega mensagens (suporta busca por texto e filtro somente anexos)
  useEffect(() => {
    if (!activeConvId) {
      setMessages([]);
      setHasMore(false);
      setNextBefore(null);
      return;
    }
    const ctrl = new AbortController();
    setLoadingMsgs(true);
    const params = new URLSearchParams({ limit: "50" });
    if (qMsg) params.set("q", qMsg);
    if (onlyAttachments) params.set("somente_anexos", "true");

    api.get(`/chat/conversations/${activeConvId}/messages?${params}`, { signal: ctrl.signal })
      .then((page) => {
        setMessages(page.items || []);
        setHasMore(Boolean(page.has_more));
        setNextBefore(page.next_before ?? null);
        if (!qMsg && !onlyAttachments) {
          requestAnimationFrame(() => bottomRef.current?.scrollIntoView({ behavior: "auto" }));
        }
      })
      .catch((error) => {
        if (error.name !== "AbortError") toast(error.message, "error");
      })
      .finally(() => {
        if (!ctrl.signal.aborted) setLoadingMsgs(false);
      });

    if (!qMsg && !onlyAttachments) {
      api.post(`/chat/conversations/${activeConvId}/read`, {})
        .then(() => {
          setConversations((prev) => {
            const next = prev.map((c) => (c.id === activeConvId ? { ...c, unread_count: 0 } : c));
            onUnreadChange?.(next.reduce((sum, c) => sum + (c.unread_count || 0), 0));
            return next;
          });
        })
        .catch(() => {});
    }

    return () => ctrl.abort();
  }, [activeConvId, qMsg, onlyAttachments, onUnreadChange, toast]);

  // Processa eventos em tempo real recebidos via WebSocket
  useEffect(() => {
    if (!lastChatEvent) return;
    const ev = lastChatEvent;
    const type = ev.type || ev.tipo;

    if (type === "chat_presence") {
      setContacts((prev) => prev.map((c) => (
        c.id !== ev.user_id
          ? c
          : { ...c, is_online: ev.is_online, online_status: computeOnlineStatus(ev.is_online, c.status_presenca) }
      )));
      setConversations((prev) => prev.map((conv) => ({
        ...conv,
        participants: conv.participants.map((p) => (
          p.id !== ev.user_id
            ? p
            : { ...p, is_online: ev.is_online, online_status: computeOnlineStatus(ev.is_online, p.status_presenca) }
        )),
      })));
      return;
    }

    if (type === "dm_typing" && ev.conversation_id && ev.user_id !== user?.id) {
      setTypingByConv((prev) => {
        const convMap = { ...(prev[ev.conversation_id] || {}) };
        if (ev.is_typing) {
          convMap[ev.user_id] = { name: ev.user_name || "Colega", ts: Date.now() };
        } else {
          delete convMap[ev.user_id];
        }
        return { ...prev, [ev.conversation_id]: convMap };
      });
      return;
    }

    if (type === "dm_read" && ev.conversation_id && ev.user_id) {
      setConversations((prev) => prev.map((conv) => {
        if (conv.id !== ev.conversation_id) return conv;
        return {
          ...conv,
          participants: conv.participants.map((p) => (
            p.id === ev.user_id ? { ...p, last_read_at: ev.last_read_at } : p
          )),
        };
      }));
      return;
    }

    if (type === "dm_message" && ev.message) {
      const msg = ev.message;
      // Limpa o indicador de digitação de quem enviou
      setTypingByConv((prev) => {
        const convMap = prev[ev.conversation_id];
        if (!convMap || !convMap[msg.sender_user_id]) return prev;
        const copy = { ...convMap };
        delete copy[msg.sender_user_id];
        return { ...prev, [ev.conversation_id]: copy };
      });

      if (ev.conversation_id === activeConvId && !qMsg && !onlyAttachments) {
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

    if ((type === "dm_edited" || type === "dm_deleted") && ev.message) {
      const updatedMsg = ev.message;
      if (ev.conversation_id === activeConvId) {
        setMessages((prev) => prev.map((m) => {
          if (m.id === updatedMsg.id) return { ...m, ...updatedMsg };
          if (type === "dm_deleted" && m.reply_to?.id === updatedMsg.id) {
            return { ...m, reply_to: { ...m.reply_to, deleted: true, content: "", anexos_count: 0 } };
          }
          return m;
        }));
      }
      setConversations((prev) => prev.map((c) => (
        c.id === ev.conversation_id && c.last_message?.id === updatedMsg.id
          ? { ...c, last_message: { ...c.last_message, ...updatedMsg } }
          : c
      )));
      return;
    }

    if (type === "dm_reaction" && ev.conversation_id === activeConvId) {
      const mapped = (ev.reactions || []).map((r) => ({
        emoji: r.emoji,
        count: r.count,
        reacted_by_me: Array.isArray(r.user_ids) && r.user_ids.includes(user?.id),
        user_names: r.user_names || [],
      }));
      setMessages((prev) => prev.map((m) => (
        m.id === ev.message_id ? { ...m, reactions: mapped } : m
      )));
      return;
    }

    if (type === "chat_group_updated") {
      if (ev.action === "member_removed" && ev.removed_user_id === user?.id) {
        setConversations((prev) => prev.filter((c) => c.id !== ev.conversation_id));
        if (activeConvId === ev.conversation_id) {
          setActiveConvId(null);
          setGroupSettingsOpen(false);
        }
      } else {
        loadConversations();
      }
      return;
    }

    if (type === "dm_converted" && ev.conversation_id === activeConvId) {
      const idSet = new Set(ev.message_ids || []);
      setMessages((prev) => prev.map((m) => (
        idSet.has(m.id) ? { ...m, converted_protocol_numero: ev.protocolo_numero } : m
      )));
    }
  }, [lastChatEvent, activeConvId, user?.id, qMsg, onlyAttachments, loadConversations, onUnreadChange]);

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
      const params = new URLSearchParams({ limit: "50", before: String(nextBefore) });
      if (qMsg) params.set("q", qMsg);
      if (onlyAttachments) params.set("somente_anexos", "true");
      const page = await api.get(`/chat/conversations/${activeConvId}/messages?${params}`);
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

  async function adicionarArquivos(fileList) {
    const incoming = Array.from(fileList || []);
    if (!incoming.length) return;
    const remaining = MAX_CHAT_FILES - pendingFiles.length;
    if (remaining <= 0) {
      toast(`Você pode anexar até ${MAX_CHAT_FILES} arquivos por mensagem.`, "error");
      return;
    }
    const chosen = incoming.slice(0, remaining);
    if (incoming.length > remaining) {
      toast(`Limite de ${MAX_CHAT_FILES} anexos por mensagem. Alguns arquivos foram ignorados.`, "info");
    }

    const added = [];
    for (const file of chosen) {
      const mime = resolveFileMime(file);
      if (!ALLOWED_CHAT_MIME.has(mime)) {
        toast(`"${file.name}": formato não suportado (use PDF, imagens, TXT, CSV, DOCX, XLSX ou PPTX).`, "error");
        continue;
      }
      if (file.size === 0) {
        toast(`"${file.name}" está vazio.`, "error");
        continue;
      }
      if (file.size > MAX_CHAT_FILE_BYTES) {
        toast(`"${file.name}" excede o limite de 5 MB.`, "error");
        continue;
      }
      try {
        const conteudo_base64 = await fileToBase64(file);
        added.push({
          id: `${Date.now()}-${Math.random().toString(36).slice(2, 8)}`,
          nome_arquivo: file.name || `arquivo.${mime.split("/")[1] || "bin"}`,
          content_type: mime,
          tamanho_bytes: file.size,
          conteudo_base64,
        });
      } catch (err) {
        toast(err.message, "error");
      }
    }
    if (added.length > 0) {
      setPendingFiles((prev) => [...prev, ...added].slice(0, MAX_CHAT_FILES));
    }
  }

  function removerArquivoPendente(id) {
    setPendingFiles((prev) => prev.filter((item) => item.id !== id));
  }

  async function abrirAnexo(anexo, download = false) {
    if (!activeConvId) return;
    try {
      const canPreview = !download && PREVIEWABLE_MIME.has(anexo.content_type);
      const urlPath = `/chat/conversations/${activeConvId}/attachments/${anexo.id}${canPreview ? "" : "?download=true"}`;
      const blob = await api.blob(urlPath);
      const objectUrl = URL.createObjectURL(blob);
      if (canPreview) {
        setPreviewAttachment((prev) => {
          if (prev?.url) URL.revokeObjectURL(prev.url);
          return { ...anexo, url: objectUrl };
        });
        return;
      }
      const a = document.createElement("a");
      a.href = objectUrl;
      a.download = anexo.nome_arquivo || "anexo";
      document.body.appendChild(a);
      a.click();
      a.remove();
      setTimeout(() => URL.revokeObjectURL(objectUrl), 1500);
    } catch (error) {
      toast(error.message || "Não foi possível abrir o anexo.", "error");
    }
  }

  function fecharPreview() {
    setPreviewAttachment((prev) => {
      if (prev?.url) URL.revokeObjectURL(prev.url);
      return null;
    });
  }

  const emitirDigitando = useCallback((isTyping) => {
    if (!activeConvId) return;
    wsSend?.({
      type: "dm_typing",
      conversation_id: activeConvId,
      is_typing: Boolean(isTyping),
    });
  }, [activeConvId, wsSend]);

  async function enviarMensagem() {
    const content = draft.trim();
    const filesToSend = pendingFiles;
    const replyId = replyTo?.id ?? null;
    if ((!content && filesToSend.length === 0) || !activeConvId || sending) return;

    // Se houver anexos, envia via REST (que salva os arquivos e faz broadcast via WebSocket).
    if (filesToSend.length === 0) {
      setDraft("");
      setReplyTo(null);
      const sentViaWs = wsSend?.({
        type: "dm_send",
        conversation_id: activeConvId,
        content,
        ...(replyId ? { reply_to_message_id: replyId } : {}),
      });
      if (sentViaWs) return;
    }

    setSending(true);
    try {
      const msg = await api.post(`/chat/conversations/${activeConvId}/messages`, {
        content,
        reply_to_message_id: replyId,
        anexos: filesToSend.map((f) => ({
          nome_arquivo: f.nome_arquivo,
          content_type: f.content_type,
          conteudo_base64: f.conteudo_base64,
        })),
      });
      setDraft("");
      setReplyTo(null);
      setPendingFiles([]);
      setMessages((prev) => (prev.some((m) => m.id === msg.id) ? prev : [...prev, msg]));
      requestAnimationFrame(() => bottomRef.current?.scrollIntoView({ behavior: "smooth" }));
      loadConversations();
    } catch (error) {
      if (filesToSend.length === 0) setDraft(content);
      toast(error.message, "error");
    } finally {
      setSending(false);
    }
  }

  async function editarMensagem(messageId, newContent) {
    if (!activeConvId) return false;
    try {
      const updated = await api.patch(
        `/chat/conversations/${activeConvId}/messages/${messageId}`,
        { content: newContent },
      );
      setMessages((prev) => prev.map((m) => (m.id === messageId ? updated : m)));
      return true;
    } catch (error) {
      toast(error.message, "error");
      return false;
    }
  }

  async function apagarMensagem(messageId) {
    if (!activeConvId) return;
    try {
      const updated = await api.del(`/chat/conversations/${activeConvId}/messages/${messageId}`);
      setMessages((prev) => prev.map((m) => (m.id === messageId ? updated : m)));
      setSelectedMsgIds((prev) => prev.filter((id) => id !== messageId));
      if (replyTo?.id === messageId) setReplyTo(null);
    } catch (error) {
      toast(error.message, "error");
    }
  }

  async function alternarReacao(messageId, emoji) {
    if (!activeConvId) return;
    try {
      const reactions = await api.post(
        `/chat/conversations/${activeConvId}/messages/${messageId}/reactions`,
        { emoji },
      );
      setMessages((prev) => prev.map((m) => (
        m.id === messageId ? { ...m, reactions } : m
      )));
    } catch (error) {
      toast(error.message, "error");
    }
  }

  function toggleSelectMsg(id) {
    setSelectedMsgIds((prev) => (
      prev.includes(id) ? prev.filter((x) => x !== id) : [...prev, id]
    ));
  }

  function abrirConversaoProtocolo(specificMsg = null) {
    if (!activeConv) return;
    const validMessages = messages.filter((m) => !m.deleted_at);
    const chosen = specificMsg
      ? [specificMsg]
      : selectedMsgIds.length > 0
        ? validMessages.filter((m) => selectedMsgIds.includes(m.id))
        : validMessages.slice(-5);

    const other = activeConv.participants.find((p) => p.id !== user?.id);
    const defaultOrigin = user?.departamento_chave || "";
    const suggestedDest = other?.sector_key && other.sector_key !== defaultOrigin ? other.sector_key : "";

    const lines = chosen.map((m) => {
      const parts = [];
      if (m.content) parts.push(m.content);
      if (m.anexos?.length) {
        parts.push(`[Anexos: ${m.anexos.map((a) => a.nome_arquivo).join(", ")}]`);
      }
      return `- ${m.sender_nome} (${fmtTime(m.created_at)}): ${parts.join(" ")}`;
    });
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

  const typingUsers = useMemo(
    () => Object.values(typingByConv[activeConvId] || {}),
    [typingByConv, activeConvId],
  );

  return (
    <div className="chat-shell card">
      <ChatSidebar
        userId={user?.id}
        buscaContato={buscaContato}
        onBuscaChange={setBuscaContato}
        contacts={contacts}
        loadingContacts={loadingContacts}
        conversations={conversations}
        loadingConvs={loadingConvs}
        activeConvId={activeConvId}
        onSelectConversation={setActiveConvId}
        onOpenDm={abrirDm}
        onOpenNewGroup={() => setGroupModal(true)}
      />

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
            <ChatMessageList
              activeConv={activeConv}
              otherParticipant={otherParticipant}
              userId={user?.id}
              isAdmin={isAdmin}
              messages={messages}
              loadingMsgs={loadingMsgs}
              hasMore={hasMore}
              selectedMsgIds={selectedMsgIds}
              typingUsers={typingUsers}
              searchQuery={searchQuery}
              onlyAttachments={onlyAttachments}
              onSearchQueryChange={setSearchQuery}
              onOnlyAttachmentsChange={setOnlyAttachments}
              onClearSearch={() => {
                setSearchQuery("");
                setOnlyAttachments(false);
              }}
              bottomRef={bottomRef}
              onLoadOlder={carregarAnteriores}
              onToggleSelectMsg={toggleSelectMsg}
              onClearSelection={() => setSelectedMsgIds([])}
              onConvertToProtocol={abrirConversaoProtocolo}
              onOpenAttachment={abrirAnexo}
              onOpenProtocol={onOpenProtocol}
              onReply={setReplyTo}
              onEditMessage={editarMensagem}
              onDeleteMessage={apagarMensagem}
              onToggleReaction={alternarReacao}
              onOpenGroupSettings={() => setGroupSettingsOpen(true)}
            />

            <ChatComposer
              conversationId={activeConv.id}
              conversationName={activeConv.display_name}
              userId={user?.id}
              draft={draft}
              onDraftChange={setDraft}
              replyTo={replyTo}
              onCancelReply={() => setReplyTo(null)}
              pendingFiles={pendingFiles}
              onAddFiles={adicionarArquivos}
              onRemoveFile={removerArquivoPendente}
              sending={sending}
              onTypingChange={emitirDigitando}
              onSubmit={enviarMensagem}
            />
          </>
        )}
      </section>

      {groupModal && (
        <NewGroupModal
          contacts={contacts}
          onClose={() => setGroupModal(false)}
          onCreated={(conv) => {
            setGroupModal(false);
            setConversations((prev) => [conv, ...prev.filter((c) => c.id !== conv.id)]);
            setActiveConvId(conv.id);
          }}
        />
      )}

      {groupSettingsOpen && activeConv?.type === "GROUP" && (
        <GroupSettingsModal
          conversation={activeConv}
          contacts={contacts}
          currentUserId={user?.id}
          isAdmin={isAdmin}
          onClose={() => setGroupSettingsOpen(false)}
          onUpdated={(updatedConv) => {
            setConversations((prev) => prev.map((c) => (c.id === updatedConv.id ? updatedConv : c)));
          }}
          onLeftGroup={(convId) => {
            setGroupSettingsOpen(false);
            setConversations((prev) => prev.filter((c) => c.id !== convId));
            setActiveConvId(null);
          }}
        />
      )}

      {convertModal && (
        <ConvertProtocolModal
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

      <AttachmentPreviewModal
        attachment={previewAttachment}
        onClose={fecharPreview}
        onDownload={(anexo) => abrirAnexo(anexo, true)}
      />
    </div>
  );
}
