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

const MAX_CHAT_FILES = 5;
const MAX_CHAT_FILE_BYTES = 5 * 1024 * 1024;
const ALLOWED_CHAT_MIME = new Set([
  "application/pdf",
  "image/png",
  "image/jpeg",
  "image/jpg",
  "image/webp",
  "image/gif",
  "text/plain",
  "text/csv",
  "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
  "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
  "application/vnd.openxmlformats-officedocument.presentationml.presentation",
]);
const EXT_TO_MIME = {
  pdf: "application/pdf",
  png: "image/png",
  jpg: "image/jpeg",
  jpeg: "image/jpeg",
  webp: "image/webp",
  gif: "image/gif",
  txt: "text/plain",
  csv: "text/csv",
  docx: "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
  xlsx: "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
  pptx: "application/vnd.openxmlformats-officedocument.presentationml.presentation",
};
const PREVIEWABLE_MIME = new Set([
  "application/pdf",
  "image/png",
  "image/jpeg",
  "image/webp",
  "image/gif",
]);

const EMOJI_CATEGORIES = [
  {
    id: "frequentes",
    icon: "⭐",
    label: "Frequentes",
    items: [
      { e: "👍", k: "ok joinha positivo legal sim" },
      { e: "❤️", k: "coracao amor obrigado" },
      { e: "😂", k: "risada rindo haha" },
      { e: "😊", k: "sorriso feliz alegre" },
      { e: "🙏", k: "obrigado por favor gratidao" },
      { e: "👏", k: "palmas parabens" },
      { e: "🔥", k: "fogo top urgente" },
      { e: "🎉", k: "festa comemoracao parabens" },
      { e: "✅", k: "feito concluido check certo" },
      { e: "👀", k: "olhando ver verificar" },
      { e: "🚀", k: "foguete rapido lancar" },
      { e: "💡", k: "ideia dica solucao" },
      { e: "⚡", k: "rapido raio urgente" },
      { e: "🤝", k: "acordo combinado parceria" },
      { e: "👌", k: "perfeito ok certo" },
      { e: "😅", k: "alivio ops suor" },
    ],
  },
  {
    id: "expressoes",
    icon: "😀",
    label: "Expressões",
    items: [
      { e: "😀", k: "sorriso feliz" },
      { e: "😃", k: "alegre sorriso" },
      { e: "😄", k: "sorriso contente" },
      { e: "😁", k: "feliz sorriso" },
      { e: "😉", k: "piscada" },
      { e: "😍", k: "apaixonado amei" },
      { e: "🤩", k: "incrivel estrela" },
      { e: "🤔", k: "pensando duvida" },
      { e: "🤨", k: "estranho duvida" },
      { e: "😐", k: "neutro serio" },
      { e: "🙄", k: "revirar olhos" },
      { e: "😮", k: "surpreso uau" },
      { e: "😢", k: "triste chorando" },
      { e: "😭", k: "chorando muito" },
      { e: "😤", k: "bravo frustrado" },
      { e: "🤯", k: "mente explodindo uau" },
      { e: "🥳", k: "festa aniversario" },
      { e: "😎", k: "legal oculos" },
      { e: "🤓", k: "nerd estudo tecnico" },
      { e: "😴", k: "sono cansado" },
    ],
  },
  {
    id: "gestos",
    icon: "👋",
    label: "Gestos",
    items: [
      { e: "👋", k: "oi ola tchau aceno" },
      { e: "👍", k: "ok sim joinha" },
      { e: "👎", k: "nao negativo" },
      { e: "👏", k: "palmas parabens" },
      { e: "🙌", k: "comemorar viva" },
      { e: "🙏", k: "obrigado por favor" },
      { e: "🤝", k: "combinado acordo" },
      { e: "💪", k: "forca vamos" },
      { e: "✌️", k: "paz vitoria" },
      { e: "🤞", k: "dedos cruzados sorte" },
      { e: "👉", k: "apontar aqui" },
      { e: "☝️", k: "atencao ponto" },
    ],
  },
  {
    id: "trabalho",
    icon: "💼",
    label: "Trabalho",
    items: [
      { e: "📋", k: "protocolo lista checklist" },
      { e: "📄", k: "documento pdf arquivo" },
      { e: "📎", k: "anexo clipe arquivo" },
      { e: "📁", k: "pasta arquivo" },
      { e: "📊", k: "grafico relatorio planilha" },
      { e: "📈", k: "crescimento meta alta" },
      { e: "💻", k: "computador ti sistema" },
      { e: "📧", k: "email mensagem" },
      { e: "📞", k: "telefone ramal ligacao" },
      { e: "📅", k: "calendario reuniao prazo" },
      { e: "⏰", k: "relogio sla prazo horario" },
      { e: "☕", k: "cafe pausa intervalo" },
      { e: "🏢", k: "escritorio setor empresa" },
      { e: "🛠️", k: "suporte manutencao ajuste" },
      { e: "🔐", k: "seguranca senha acesso" },
      { e: "📌", k: "fixar importante lembrete" },
    ],
  },
  {
    id: "status",
    icon: "✅",
    label: "Status",
    items: [
      { e: "✅", k: "ok concluido resolvido" },
      { e: "❌", k: "erro cancelado nao" },
      { e: "⚠️", k: "alerta aviso atencao" },
      { e: "🚨", k: "critico urgente emergencia" },
      { e: "⏳", k: "aguardando pendente tempo" },
      { e: "🔄", k: "atualizando andamento" },
      { e: "🟢", k: "online disponivel verde" },
      { e: "🟡", k: "ocupado atencao amarelo" },
      { e: "🔴", k: "offline critico vermelho" },
      { e: "❓", k: "duvida pergunta" },
      { e: "❗", k: "importante atencao" },
      { e: "💬", k: "chat conversa comentario" },
    ],
  },
];

function fmtBytes(bytes) {
  if (!bytes && bytes !== 0) return "";
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
}

function fileIcon(contentType = "") {
  if (contentType.startsWith("image/")) return "🖼️";
  if (contentType === "application/pdf") return "📄";
  if (contentType.includes("spreadsheet") || contentType === "text/csv") return "📊";
  if (contentType.includes("wordprocessing") || contentType === "text/plain") return "📝";
  if (contentType.includes("presentation")) return "📽️";
  return "📎";
}

function resolveFileMime(file) {
  const raw = (file.type || "").split(";")[0].trim().toLowerCase();
  if (raw && ALLOWED_CHAT_MIME.has(raw)) return raw === "image/jpg" ? "image/jpeg" : raw;
  const ext = (file.name || "").split(".").pop()?.toLowerCase() || "";
  return EXT_TO_MIME[ext] || raw;
}

function fileToBase64(file) {
  return new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () => {
      const result = String(reader.result || "");
      const idx = result.indexOf(",");
      resolve(idx >= 0 ? result.slice(idx + 1) : result);
    };
    reader.onerror = () => reject(new Error(`Não foi possível ler o arquivo "${file.name}".`));
    reader.readAsDataURL(file);
  });
}

function summarizeLastMessage(msg, myId) {
  if (!msg) return "";
  const prefix = msg.sender_user_id === myId ? "Você: " : "";
  if (msg.content) return `${prefix}${msg.content}`;
  const count = msg.anexos?.length || 0;
  if (count === 1) return `${prefix}📎 ${msg.anexos[0].nome_arquivo}`;
  if (count > 1) return `${prefix}📎 ${count} arquivos anexados`;
  return `${prefix}Mensagem`;
}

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
  const [pendingFiles, setPendingFiles] = useState([]);
  const [emojiOpen, setEmojiOpen] = useState(false);
  const [emojiTab, setEmojiTab] = useState("frequentes");
  const [emojiQuery, setEmojiQuery] = useState("");
  const [previewAttachment, setPreviewAttachment] = useState(null);
  const [sending, setSending] = useState(false);

  const [selectedMsgIds, setSelectedMsgIds] = useState([]);
  const [groupModal, setGroupModal] = useState(false);
  const [convertModal, setConvertModal] = useState(null);
  const bottomRef = useRef(null);
  const inputRef = useRef(null);
  const fileInputRef = useRef(null);
  const emojiWrapRef = useRef(null);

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

  // Fecha popover de emojis ao clicar fora ou pressionar Escape
  useEffect(() => {
    if (!emojiOpen) return;
    function onDocMouseDown(e) {
      if (emojiWrapRef.current && !emojiWrapRef.current.contains(e.target)) {
        setEmojiOpen(false);
      }
    }
    function onDocKeyDown(e) {
      if (e.key === "Escape") setEmojiOpen(false);
    }
    document.addEventListener("mousedown", onDocMouseDown);
    document.addEventListener("keydown", onDocKeyDown);
    return () => {
      document.removeEventListener("mousedown", onDocMouseDown);
      document.removeEventListener("keydown", onDocKeyDown);
    };
  }, [emojiOpen]);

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
      setEmojiOpen(false);
      return;
    }
    const ctrl = new AbortController();
    setLoadingMsgs(true);
    setSelectedMsgIds([]);
    setPendingFiles([]);
    setEmojiOpen(false);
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

  function inserirEmoji(emoji) {
    const el = inputRef.current;
    if (!el) {
      setDraft((prev) => prev + emoji);
      return;
    }
    const start = el.selectionStart ?? draft.length;
    const end = el.selectionEnd ?? draft.length;
    const next = draft.slice(0, start) + emoji + draft.slice(end);
    setDraft(next);
    requestAnimationFrame(() => {
      el.focus();
      const pos = start + emoji.length;
      el.setSelectionRange(pos, pos);
    });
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

  async function enviarMensagem(event) {
    event?.preventDefault();
    const content = draft.trim();
    const filesToSend = pendingFiles;
    if ((!content && filesToSend.length === 0) || !activeConvId || sending) return;

    // Se houver anexos, envia via REST (que salva os arquivos e faz broadcast via WebSocket).
    if (filesToSend.length === 0) {
      setDraft("");
      setEmojiOpen(false);
      const sentViaWs = wsSend?.({
        type: "dm_send",
        conversation_id: activeConvId,
        content,
      });
      if (sentViaWs) return;
    }

    setSending(true);
    setEmojiOpen(false);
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
                              ? summarizeLastMessage(conv.last_message, user?.id)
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
                                        onClick={() => abrirAnexo(anexo, false)}
                                      >
                                        Ver
                                      </button>
                                    )}
                                    <button
                                      type="button"
                                      className="btn btn-ghost btn-sm"
                                      onClick={() => abrirAnexo(anexo, true)}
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

            <div className="chat-composer-wrap">
              {pendingFiles.length > 0 && (
                <div className="chat-pending-files">
                  {pendingFiles.map((file) => (
                    <div key={file.id} className="chat-pending-chip">
                      <span aria-hidden="true">{fileIcon(file.content_type)}</span>
                      <span className="chat-pending-name" title={file.nome_arquivo}>
                        {file.nome_arquivo}
                      </span>
                      <span className="chat-pending-size">{fmtBytes(file.tamanho_bytes)}</span>
                      <button
                        type="button"
                        className="chat-pending-rm"
                        aria-label={`Remover ${file.nome_arquivo}`}
                        onClick={() => removerArquivoPendente(file.id)}
                      >
                        ✕
                      </button>
                    </div>
                  ))}
                </div>
              )}

              <form className="chat-composer" onSubmit={enviarMensagem}>
                <input
                  ref={fileInputRef}
                  type="file"
                  multiple
                  hidden
                  accept=".pdf,.png,.jpg,.jpeg,.webp,.gif,.txt,.csv,.docx,.xlsx,.pptx,application/pdf,image/png,image/jpeg,image/webp,image/gif,text/plain,text/csv"
                  onChange={(e) => {
                    adicionarArquivos(e.target.files);
                    e.target.value = "";
                  }}
                />
                <div className="chat-composer-tools">
                  <button
                    type="button"
                    className="btn btn-ghost btn-sm chat-tool-btn"
                    title="Anexar arquivo (PDF, imagem, TXT, CSV, DOCX, XLSX, PPTX — até 5 MB)"
                    aria-label="Anexar arquivo"
                    disabled={sending || pendingFiles.length >= MAX_CHAT_FILES}
                    onClick={() => fileInputRef.current?.click()}
                  >
                    📎
                  </button>
                  <div className="chat-emoji-wrap" ref={emojiWrapRef}>
                    <button
                      type="button"
                      className={`btn btn-ghost btn-sm chat-tool-btn ${emojiOpen ? "active" : ""}`}
                      title="Inserir emoji"
                      aria-label="Inserir emoji"
                      aria-expanded={emojiOpen}
                      onClick={() => setEmojiOpen((open) => !open)}
                    >
                      😊
                    </button>
                    {emojiOpen && (
                      <EmojiPickerPopover
                        activeTab={emojiTab}
                        query={emojiQuery}
                        onTabChange={setEmojiTab}
                        onQueryChange={setEmojiQuery}
                        onSelect={inserirEmoji}
                      />
                    )}
                  </div>
                </div>

                <textarea
                  ref={inputRef}
                  className="ft chat-composer-input"
                  rows={2}
                  maxLength={4000}
                  placeholder={`Mensagem para ${activeConv.display_name}… (Enter envia, Shift+Enter quebra linha, Ctrl+V cola imagem)`}
                  value={draft}
                  onChange={(e) => setDraft(e.target.value)}
                  onPaste={(e) => {
                    const files = Array.from(e.clipboardData?.files || []);
                    if (files.length > 0) {
                      e.preventDefault();
                      adicionarArquivos(files);
                    }
                  }}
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
                  disabled={sending || (!draft.trim() && pendingFiles.length === 0)}
                >
                  {sending ? "…" : "Enviar"}
                </button>
              </form>
            </div>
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

      {previewAttachment && (
        <Modal
          title={previewAttachment.nome_arquivo}
          wide
          onClose={fecharPreview}
          footer={<>
            <button
              type="button"
              className="btn btn-ghost btn-sm"
              onClick={() => abrirAnexo(previewAttachment, true)}
            >
              Baixar arquivo
            </button>
            <button type="button" className="btn btn-primary btn-sm" onClick={fecharPreview}>
              Fechar
            </button>
          </>}
        >
          {previewAttachment.content_type === "application/pdf" ? (
            <iframe
              className="attachment-preview-pdf"
              src={previewAttachment.url}
              title={previewAttachment.nome_arquivo}
            />
          ) : (
            <div className="attachment-preview-img-wrap">
              <img
                className="attachment-preview-img"
                src={previewAttachment.url}
                alt={previewAttachment.nome_arquivo}
              />
            </div>
          )}
        </Modal>
      )}
    </div>
  );
}

function EmojiPickerPopover({ activeTab, query, onTabChange, onQueryChange, onSelect }) {
  const normalized = query
    .trim()
    .toLowerCase()
    .normalize("NFD")
    .replace(/[\u0300-\u036f]/g, "");

  const items = useMemo(() => {
    if (normalized) {
      const seen = new Set();
      const matched = [];
      for (const cat of EMOJI_CATEGORIES) {
        for (const item of cat.items) {
          if (seen.has(item.e)) continue;
          if (item.k.includes(normalized) || item.e.includes(normalized)) {
            seen.add(item.e);
            matched.push(item);
          }
        }
      }
      return matched;
    }
    const cat = EMOJI_CATEGORIES.find((c) => c.id === activeTab) || EMOJI_CATEGORIES[0];
    return cat.items;
  }, [activeTab, normalized]);

  return (
    <div className="emoji-popover" role="dialog" aria-label="Seletor de emojis">
      <div className="emoji-search-wrap">
        <input
          type="search"
          className="input emoji-search-input"
          placeholder="Buscar emoji (ex.: ok, fogo, cafe…)"
          value={query}
          onChange={(e) => onQueryChange(e.target.value)}
          autoFocus
        />
      </div>
      {!normalized && (
        <div className="emoji-tabs" role="tablist">
          {EMOJI_CATEGORIES.map((cat) => (
            <button
              key={cat.id}
              type="button"
              role="tab"
              aria-selected={activeTab === cat.id}
              className={`emoji-tab ${activeTab === cat.id ? "active" : ""}`}
              title={cat.label}
              onClick={() => onTabChange(cat.id)}
            >
              {cat.icon}
            </button>
          ))}
        </div>
      )}
      <div className="emoji-grid">
        {items.length === 0 ? (
          <div className="emoji-empty">Nenhum emoji encontrado.</div>
        ) : (
          items.map((item, idx) => (
            <button
              key={`${item.e}-${idx}`}
              type="button"
              className="emoji-btn"
              title={item.k.split(" ")[0]}
              onClick={() => onSelect(item.e)}
            >
              {item.e}
            </button>
          ))
        )}
      </div>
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
