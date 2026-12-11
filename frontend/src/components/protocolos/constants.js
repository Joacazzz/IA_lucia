export const PAGE_SIZE = 25;
export const HISTORY_PAGE_SIZE = 20;
export const MAX_COMMENT_FILES = 5;
export const MAX_COMMENT_FILE_BYTES = 5 * 1024 * 1024;
export const ALLOWED_COMMENT_MIME = new Set([
  "application/pdf",
  "image/png",
  "image/jpeg",
  "image/webp",
  "image/gif",
]);

export const STATE_DOT_COLOR = {
  ABERTO: "var(--amb)",
  AGUARDANDO_DADO: "var(--pur)",
  EM_EXECUCAO: "var(--acc)",
  BLOQUEADO: "var(--red)",
  CONCLUIDO: "var(--grn)",
};

export const EVENT_LABELS = {
  created: "Protocolo criado",
  status_changed: "Status alterado",
  workflow_transition: "Estado alterado",
  description_updated: "Descrição atualizada",
  assigned: "Responsável atribuído",
  unassigned: "Responsável removido",
  department_handoff: "Encaminhado de setor",
  comment: "Comentário interno",
  approval_requested: "Aprovação solicitada",
  approval_approved: "Aprovação concedida",
  approval_rejected: "Aprovação rejeitada",
  external_notification_sent: "Notificação externa",
  sla_warning: "Alerta pré-SLA",
  sla_escalated: "Escalonamento SLA",
  protocol_stalled: "Protocolo parado",
  criticality_changed: "Criticidade alterada",
  archived: "Protocolo arquivado",
  unarchived: "Protocolo restaurado",
  csat_submitted: "Avaliação CSAT registrada",
};

export function isProtocolClosed(p) {
  return (
    p.workflow_state === "CONCLUIDO"
    || p.status === "Resolvido"
    || p.status === "Cancelado"
  );
}

export function belongsToDepartment(p, deptKey) {
  if (!deptKey) return false;
  return (
    p.departamento_chave === deptKey
    || p.departamento_origem_chave === deptKey
    || p.departamento_proximo_chave === deptKey
  );
}

export function priorityBadgeClass(prioridade) {
  if (prioridade === "critica") return "b-red";
  if (prioridade === "alta") return "b-amb";
  if (prioridade === "baixa") return "b-gray";
  return "b-acc";
}

export function formatPausedDuration(seconds) {
  if (!seconds || seconds <= 0) return "";
  const totalMin = Math.round(seconds / 60);
  if (totalMin < 1) return "< 1 min";
  const hours = Math.floor(totalMin / 60);
  const mins = totalMin % 60;
  if (hours === 0) return `${mins} min`;
  return mins > 0 ? `${hours}h ${mins}min` : `${hours}h`;
}
