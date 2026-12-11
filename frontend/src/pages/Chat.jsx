import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { api } from "../api";
import AttachmentPreviewModal from "../components/AttachmentPreviewModal";
import { useToast } from "../components/Toasts";
import ChatComposer from "../components/chat/ChatComposer";
import ChatMessageList from "../components/chat/ChatMessageList";
import ChatSidebar from "../components/chat/ChatSidebar";
import ConvertProtocolModal from "../components/chat/ConvertProtocolModal";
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
import { useDebounced } from "../utils";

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
  const [draft, setDraft] = useState("");
  const [pendingFiles, setPendingFiles] = useState([]);
  const [previewAttachment, setPreviewAttachment] = useState(null);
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

  // Limpa object URL do preview ao desmontar
  useEffect(() => () => {
    if (previewAttachment?.url) URL.revokeObjectURL(previewAttachment.url);
  }, [previewAttachment]);

  // Carrega mensagens ao trocar de conversa ativa
  useEffect(() => {
    if (!activeConvId) {
      setMessages([]);
      setHasMore(false);
      setNextBefore(null);
      setSelectedMsgIds([]);
      setPendingFiles([]);
      return;
    }
    const ctrl = new AbortController();
    setLoadingMsgs(true);
    setSelectedMsgIds([]);
    setPendingFiles([]);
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

  async function enviarMensagem() {
    const content = draft.trim();
    const filesToSend = pendingFiles;
    if ((!content && filesToSend.length === 0) || !activeConvId || sending) return;

    // Se houver anexos, envia via REST (que salva os arquivos e faz broadcast via WebSocket).
    if (filesToSend.length === 0) {
      setDraft("");
      const sentViaWs = wsSend?.({
        type: "dm_send",
        conversation_id: activeConvId,
        content,
      });
      if (sentViaWs) return;
    }

    setSending(true);
    try {
      const msg = await api.post(`/chat/conversations/${activeConvId}/messages`, {
        content,
        anexos: filesToSend.map((f) => ({
          nome_arquivo: f.nome_arquivo,
          content_type: f.content_type,
          conteudo_base64: f.conteudo_base64,
        })),
      });
      setDraft("");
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
              messages={messages}
              loadingMsgs={loadingMsgs}
              hasMore={hasMore}
              selectedMsgIds={selectedMsgIds}
              bottomRef={bottomRef}
              onLoadOlder={carregarAnteriores}
              onToggleSelectMsg={toggleSelectMsg}
              onClearSelection={() => setSelectedMsgIds([])}
              onConvertToProtocol={abrirConversaoProtocolo}
              onOpenAttachment={abrirAnexo}
              onOpenProtocol={onOpenProtocol}
            />

            <ChatComposer
              conversationId={activeConv.id}
              conversationName={activeConv.display_name}
              draft={draft}
              onDraftChange={setDraft}
              pendingFiles={pendingFiles}
              onAddFiles={adicionarArquivos}
              onRemoveFile={removerArquivoPendente}
              sending={sending}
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
