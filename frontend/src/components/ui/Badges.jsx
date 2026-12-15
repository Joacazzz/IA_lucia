import { WORKFLOW_STATE_LABELS, getPresence } from "../../utils/constants";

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
