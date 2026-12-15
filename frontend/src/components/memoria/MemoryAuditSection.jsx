import { fmtDate } from "../../utils/format";

export default function MemoryAuditSection({ auditData }) {
  return (
    <section className="card">
      <div className="card-hd">
        <div>
          <div className="card-title">Auditoria Detalhada de Memórias (Exclusivo MASTER)</div>
          <div className="card-sub">
            {auditData.total_memorias} memória(s) · {auditData.total_globais_aprovadas} global(is) aprovada(s) ·{" "}
            {auditData.total_individuais} individual(is) · {auditData.total_snapshots} snapshot(s)
          </div>
        </div>
      </div>
      <table>
        <thead>
          <tr>
            <th>ID</th>
            <th>Escopo</th>
            <th>Título</th>
            <th>Aprovação</th>
            <th>Dimensões</th>
            <th>Atualizado</th>
          </tr>
        </thead>
        <tbody>
          {auditData.memorias.map((m) => (
            <tr key={m.id}>
              <td className="mono">#{m.id}</td>
              <td><span className="trigger-pill">{m.scope_type} · {m.scope_id}</span></td>
              <td style={{ color: "var(--t)" }}>{m.titulo}</td>
              <td>
                {m.scope_type === "global"
                  ? (m.aprovada ? `Aprovada (${m.aprovada_por_role})` : "Pendente")
                  : (m.ativo ? "Ativa" : "Arquivada")}
              </td>
              <td className="mono">{m.embedding_dims}d</td>
              <td>{fmtDate(m.atualizado_em)}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </section>
  );
}
