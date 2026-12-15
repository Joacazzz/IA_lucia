import { fmtDate } from "../../utils/format";
import { SCOPE_LABELS, TRIGGER_BADGE } from "./constants";

export default function SnapshotsSection({ snapshots, onOpenProtocol }) {
  return (
    <section className="card">
      <div className="card-hd">
        <div>
          <div className="card-title">Snapshots Automáticos de Sessões (Retomada Rápida)</div>
          <div className="card-sub">
            Gerados automaticamente ao pausar (AGUARDANDO_DADO / BLOQUEADO) ou encerrar (CONCLUIDO) protocolos.
          </div>
        </div>
      </div>
      {snapshots.length === 0 ? (
        <div className="empty">
          <div className="empty-text">Nenhum snapshot gerado ainda. Pause ou conclua um protocolo para gerar automaticamente.</div>
        </div>
      ) : (
        <div className="role-list">
          {snapshots.map((snap) => (
            <article className="approval-card" key={snap.id}>
              <div className="role-item-head" style={{ flexWrap: "wrap" }}>
                <div style={{ display: "flex", gap: 8, alignItems: "center", flexWrap: "wrap" }}>
                  <strong>Snapshot #{snap.id}</strong>
                  <span className={`badge ${TRIGGER_BADGE[snap.gatilho] || "b-gray"}`}>
                    <span className="bd" />
                    {snap.gatilho}
                  </span>
                  <span className="trigger-pill">{SCOPE_LABELS[snap.scope_type]} · {snap.scope_id}</span>
                  {snap.protocolo_numero && (
                    <button
                      type="button"
                      className="auth-link"
                      onClick={() => onOpenProtocol(snap.protocolo_numero)}
                    >
                      Abrir {snap.protocolo_numero}
                    </button>
                  )}
                </div>
                <span className="card-sub">{fmtDate(snap.criado_em)}</span>
              </div>
              <p style={{ margin: "8px 0 10px", color: "var(--t)" }}>{snap.resumo}</p>
              <div className="snapshot-grid">
                <div>
                  <div className="fl">Decisões tomadas</div>
                  {snap.decisoes.length === 0 ? <div className="card-sub">Nenhuma</div> : (
                    <ul className="snapshot-list">{snap.decisoes.map((d, i) => <li key={i}>{d}</li>)}</ul>
                  )}
                </div>
                <div>
                  <div className="fl">Pendências</div>
                  {snap.pendencias.length === 0 ? <div className="card-sub">Nenhuma</div> : (
                    <ul className="snapshot-list">{snap.pendencias.map((p, i) => <li key={i}>{p}</li>)}</ul>
                  )}
                </div>
                <div>
                  <div className="fl">Próximos passos</div>
                  {snap.proximos_passos.length === 0 ? <div className="card-sub">Nenhum</div> : (
                    <ul className="snapshot-list">{snap.proximos_passos.map((n, i) => <li key={i}>{n}</li>)}</ul>
                  )}
                </div>
              </div>
            </article>
          ))}
        </div>
      )}
    </section>
  );
}
