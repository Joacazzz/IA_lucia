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
