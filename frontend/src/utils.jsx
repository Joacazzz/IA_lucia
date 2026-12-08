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
