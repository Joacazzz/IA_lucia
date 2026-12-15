import { StatusBadge, WorkflowStateBadge } from "../ui/Badges";
import { deptoLabel, fmtDate } from "../../utils/format";
import { isProtocolClosed } from "./constants";

export default function ProtocolTable({
  items,
  loading,
  deptosByKey,
  archivingNumber,
  canArchiveProtocol,
  onOpen,
  onToggleArchive,
}) {
  return (
    <table style={{ opacity: loading ? 0.6 : 1 }}>
      <thead>
        <tr>
          <th>Protocolo</th>
          <th>Fluxo</th>
          <th>Responsável</th>
          <th>Estado</th>
          <th>Prazo / Atualização</th>
          <th style={{ width: 150 }}></th>
        </tr>
      </thead>
      <tbody>
        {items.map((p) => {
          const closed = isProtocolClosed(p);
          const paused = !closed && Boolean(p.sla_paused_at);
          const late = !closed && !paused && p.sla_due_at && new Date(p.sla_due_at) < new Date();
          return (
            <tr key={p.numero} className="protocol-row" onClick={() => onOpen(p)}>
              <td>
                <div className="cell-primary">
                  <span className="mono">{p.numero}</span>
                  {p.critico && <span className="critical-tag">Crítico</span>}
                  {!p.critico && p.prioridade === "alta" && <span className="trigger-pill">Alta</span>}
                  {p.arquivado && <span className="trigger-pill">Arquivado</span>}
                </div>
                <div className="protocol-desc-preview">{p.descricao || "Sem descrição"}</div>
              </td>
              <td>
                <span className="depto-tag">
                  {deptoLabel(deptosByKey, p.departamento_origem_chave)} → {deptoLabel(deptosByKey, p.departamento_chave)}
                </span>
                <div className="cell-sub">Por {p.criado_por_nome || "—"}</div>
              </td>
              <td>
                <span style={{ color: p.responsavel_nome ? "var(--t)" : "var(--t3)" }}>
                  {p.responsavel_nome || "Sem atribuição"}
                </span>
              </td>
              <td>
                {p.status === "Cancelado"
                  ? <StatusBadge status="Cancelado" />
                  : <WorkflowStateBadge state={p.workflow_state} />}
              </td>
              <td>
                <div>
                  {p.sla_due_at ? (
                    closed ? <span className="cell-sub">Encerrado</span> : (
                      paused ? (
                        <span
                          className="trigger-pill"
                          title={`SLA pausado desde ${fmtDate(p.sla_paused_at)}`}
                        >
                          SLA pausado
                        </span>
                      ) : late
                        ? <span className="sla-late">{p.escalonado_em ? "Escalonado" : "Atrasado"}</span>
                        : <span>{fmtDate(p.sla_due_at)}</span>
                    )
                  ) : (p.escalonado_em ? <span className="sla-late">Escalonado</span> : <span className="cell-sub">Sem SLA</span>)}
                </div>
                <div className="cell-sub">Atu. {fmtDate(p.atualizado_em)}</div>
              </td>
              <td onClick={(event) => event.stopPropagation()}>
                <div className="row-actions">
                  <button
                    type="button"
                    className="btn btn-ghost btn-sm"
                    onClick={() => onOpen(p)}
                  >
                    Abrir
                  </button>
                  {canArchiveProtocol(p) && (
                    <button
                      type="button"
                      className="btn btn-ghost btn-sm"
                      disabled={archivingNumber === p.numero}
                      title={p.arquivado ? "Restaurar do arquivo" : "Arquivar protocolo encerrado"}
                      onClick={() => onToggleArchive(p)}
                    >
                      {archivingNumber === p.numero
                        ? "…"
                        : p.arquivado ? "Restaurar" : "Arquivar"}
                    </button>
                  )}
                </div>
              </td>
            </tr>
          );
        })}
      </tbody>
    </table>
  );
}
