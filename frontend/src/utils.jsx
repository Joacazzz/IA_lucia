export const STATUSES = ["Aberto", "Em andamento", "Resolvido", "Cancelado"];

export const WORKFLOW_STATES = [
  "ABERTO",
  "AGUARDANDO_DADO",
  "EM_EXECUCAO",
  "BLOQUEADO",
  "CONCLUIDO",
];

export const WORKFLOW_STATE_LABELS = {
  ABERTO: "ABERTO",
  AGUARDANDO_DADO: "AGUARDANDO_DADO",
  EM_EXECUCAO: "EM_EXECUCAO",
  BLOQUEADO: "BLOQUEADO",
  CONCLUIDO: "CONCLUIDO",
};

export const WORKFLOW_TRANSITIONS = {
  ABERTO: ["AGUARDANDO_DADO", "EM_EXECUCAO", "BLOQUEADO", "CONCLUIDO"],
  AGUARDANDO_DADO: ["EM_EXECUCAO", "BLOQUEADO", "CONCLUIDO"],
  EM_EXECUCAO: ["AGUARDANDO_DADO", "BLOQUEADO", "CONCLUIDO"],
  BLOQUEADO: ["ABERTO", "AGUARDANDO_DADO", "EM_EXECUCAO"],
  CONCLUIDO: [],
};

export const TRIGGER_LABELS = {
  user: "Usuário",
  ia: "IA",
  worker: "Worker SLA",
  approval: "Aprovação humana",
  webhook: "Webhook",
};

export const PRESENCE_STATUSES = [
  { key: "disponivel", label: "Disponível", icon: "●", color: "var(--grn)" },
  { key: "home_office", label: "Home office", icon: "🏠", color: "var(--acc)" },
  { key: "em_reuniao", label: "Em reunião", icon: "📅", color: "var(--pur)" },
  { key: "volto_ja", label: "Volto já", icon: "⏳", color: "var(--amb)" },
  { key: "horario_almoco", label: "Horário de almoço", icon: "🍽️", color: "var(--amb)" },
  { key: "ausente", label: "Ausente", icon: "⛔", color: "var(--t3)" },
];

export const PRESENCE_BY_KEY = Object.fromEntries(
  PRESENCE_STATUSES.map((item) => [item.key, item]),
);

export function getPresence(key) {
  return PRESENCE_BY_KEY[key] || PRESENCE_STATUSES[0];
}

export function PresenceBadge({ status }) {
  const item = getPresence(status);
  return (
    <span className="presence-badge">
      <span className="presence-dot-inline" style={{ background: item.color }} />
      {item.label}
    </span>
  );
}

export function UserAvatar({ user, size = 32, showStatus = true }) {
  const initial = (user?.nome || "?").trim().charAt(0).toUpperCase() || "?";
  const presence = getPresence(user?.status_presenca);
  const dotSize = Math.max(8, Math.round(size * 0.28));
  return (
    <span
      className="avatar-shell"
      style={{ width: size, height: size, fontSize: Math.max(11, Math.round(size * 0.38)) }}
      title={`${user?.nome || "Usuário"} · ${presence.label}`}
    >
      {user?.foto_perfil ? (
        <img className="avatar-img" src={user.foto_perfil} alt={user.nome || "Foto de perfil"} />
      ) : (
        <span className="avatar-fallback">{initial}</span>
      )}
      {showStatus && (
        <span
          className="avatar-status-dot"
          style={{
            width: dotSize,
            height: dotSize,
            background: presence.color,
          }}
          aria-label={presence.label}
        />
      )}
    </span>
  );
}

export function formatBytes(bytes) {
  const n = Number(bytes || 0);
  if (n < 1024) return `${n} B`;
  if (n < 1024 * 1024) return `${(n / 1024).toFixed(1)} KB`;
  return `${(n / (1024 * 1024)).toFixed(2)} MB`;
}

export function readFileAsDataUrl(file) {
  return new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onerror = () => reject(new Error(`Não foi possível ler o arquivo "${file?.name || ""}".`));
    reader.onload = () => resolve(String(reader.result || ""));
    reader.readAsDataURL(file);
  });
}

export function resizeImageToDataUrl(file, maxSize = 256) {
  return new Promise((resolve, reject) => {
    if (!file || !file.type || !file.type.startsWith("image/")) {
      reject(new Error("Selecione um arquivo de imagem válido (PNG, JPG ou WebP)."));
      return;
    }
    const reader = new FileReader();
    reader.onerror = () => reject(new Error("Não foi possível ler a imagem selecionada."));
    reader.onload = () => {
      const img = new Image();
      img.onerror = () => reject(new Error("Imagem corrompida ou formato não suportado."));
      img.onload = () => {
        const side = Math.min(img.width, img.height);
        const sx = Math.floor((img.width - side) / 2);
        const sy = Math.floor((img.height - side) / 2);
        const canvas = document.createElement("canvas");
        canvas.width = maxSize;
        canvas.height = maxSize;
        const ctx = canvas.getContext("2d");
        ctx.drawImage(img, sx, sy, side, side, 0, 0, maxSize, maxSize);
        let dataUrl = canvas.toDataURL("image/webp", 0.85);
        if (!dataUrl.startsWith("data:image/webp")) {
          dataUrl = canvas.toDataURL("image/jpeg", 0.85);
        }
        resolve(dataUrl);
      };
      img.src = String(reader.result || "");
    };
    reader.readAsDataURL(file);
  });
}

const BADGE = {
  "Aberto": "b-amb",
  "Em andamento": "b-pur",
  "Resolvido": "b-grn",
  "Cancelado": "b-red",
};

const WORKFLOW_BADGE = {
  ABERTO: "b-amb",
  AGUARDANDO_DADO: "b-pur",
  EM_EXECUCAO: "b-acc",
  BLOQUEADO: "b-red",
  CONCLUIDO: "b-grn",
};

export function StatusBadge({ status }) {
  return (
    <span className={`badge ${BADGE[status] || "b-gray"}`}>
      <span className="bd" />
      {status}
    </span>
  );
}

export function WorkflowStateBadge({ state }) {
  const value = state || "ABERTO";
  return (
    <span className={`badge ${WORKFLOW_BADGE[value] || "b-gray"}`}>
      <span className="bd" />
      {WORKFLOW_STATE_LABELS[value] || value}
    </span>
  );
}

const dtf = new Intl.DateTimeFormat("pt-BR", {
  day: "2-digit", month: "2-digit", year: "numeric", hour: "2-digit", minute: "2-digit",
});

export function fmtDate(d) {
  return d ? dtf.format(new Date(d)) : "—";
}

export function deptoLabel(deptosByKey, chave) {
  const d = deptosByKey[chave];
  return d ? `${d.icone} ${d.nome}` : chave;
}

export function onlyDigits(value) {
  return String(value || "").replace(/\D/g, "");
}

export function formatCpf(value) {
  const digits = onlyDigits(value).slice(0, 11);
  if (digits.length <= 3) return digits;
  if (digits.length <= 6) return `${digits.slice(0, 3)}.${digits.slice(3)}`;
  if (digits.length <= 9) return `${digits.slice(0, 3)}.${digits.slice(3, 6)}.${digits.slice(6)}`;
  return `${digits.slice(0, 3)}.${digits.slice(3, 6)}.${digits.slice(6, 9)}-${digits.slice(9)}`;
}

export function isValidCpf(value) {
  const digits = onlyDigits(value);
  if (digits.length !== 11 || /^(\d)\1{10}$/.test(digits)) return false;
  for (const checkPos of [9, 10]) {
    let total = 0;
    for (let i = 0; i < checkPos; i += 1) {
      total += Number(digits[i]) * (checkPos + 1 - i);
    }
    const expected = (total * 10) % 11 === 10 ? 0 : (total * 10) % 11;
    if (Number(digits[checkPos]) !== expected) return false;
  }
  return true;
}

export function formatPhone(value) {
  const digits = onlyDigits(value).slice(0, 11);
  if (digits.length === 0) return "";
  if (digits.length <= 2) return `(${digits}`;
  if (digits.length <= 6) return `(${digits.slice(0, 2)}) ${digits.slice(2)}`;
  if (digits.length <= 10) {
    return `(${digits.slice(0, 2)}) ${digits.slice(2, 6)}-${digits.slice(6)}`;
  }
  return `(${digits.slice(0, 2)}) ${digits.slice(2, 7)}-${digits.slice(7)}`;
}

export function useDebounced(value, ms = 300) {
  const [v, setV] = useState(value);
  useEffect(() => {
    const t = setTimeout(() => setV(value), ms);
    return () => clearTimeout(t);
  }, [value, ms]);
  return v;
}
import { useEffect, useState } from "react";
