export const QUICK_REACTIONS = ["👍", "❤️", "😂", "🔥", "✅", "👀"];

export const ONLINE_BADGE = {
  ONLINE: { cls: "b-grn", label: "ONLINE" },
  OCUPADO: { cls: "b-amb", label: "OCUPADO" },
  OFFLINE: { cls: "b-gray", label: "OFFLINE" },
};

export const MAX_CHAT_FILES = 5;
export const MAX_CHAT_FILE_BYTES = 5 * 1024 * 1024;
export const ALLOWED_CHAT_MIME = new Set([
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

export const EXT_TO_MIME = {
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

export const PREVIEWABLE_MIME = new Set([
  "application/pdf",
  "image/png",
  "image/jpeg",
  "image/webp",
  "image/gif",
]);

export const EMOJI_CATEGORIES = [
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

export function fmtBytes(bytes) {
  if (!bytes && bytes !== 0) return "";
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
}

export function fileIcon(contentType = "") {
  if (contentType.startsWith("image/")) return "🖼️";
  if (contentType === "application/pdf") return "📄";
  if (contentType.includes("spreadsheet") || contentType === "text/csv") return "📊";
  if (contentType.includes("wordprocessing") || contentType === "text/plain") return "📝";
  if (contentType.includes("presentation")) return "📽️";
  return "📎";
}

export function resolveFileMime(file) {
  const raw = (file.type || "").split(";")[0].trim().toLowerCase();
  if (raw && ALLOWED_CHAT_MIME.has(raw)) return raw === "image/jpg" ? "image/jpeg" : raw;
  const ext = (file.name || "").split(".").pop()?.toLowerCase() || "";
  return EXT_TO_MIME[ext] || raw;
}

export function fileToBase64(file) {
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

export function summarizeLastMessage(msg, myId) {
  if (!msg) return "";
  const prefix = msg.sender_user_id === myId ? "Você: " : "";
  if (msg.deleted_at) return `${prefix}Mensagem apagada`;
  if (msg.content) return `${prefix}${msg.content}`;
  const count = msg.anexos?.length || 0;
  if (count === 1) return `${prefix}📎 ${msg.anexos[0].nome_arquivo}`;
  if (count > 1) return `${prefix}📎 ${count} arquivos anexados`;
  return `${prefix}Mensagem`;
}

export function fmtTime(iso) {
  if (!iso) return "";
  try {
    return new Date(iso).toLocaleTimeString("pt-BR", { hour: "2-digit", minute: "2-digit" });
  } catch {
    return "";
  }
}
