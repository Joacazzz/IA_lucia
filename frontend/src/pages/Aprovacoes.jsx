import { useCallback, useEffect, useState } from "react";
import { api } from "../services/api";
import { useToast } from "../components/ui/Toasts";
import { TRIGGER_LABELS } from "../utils/constants";
import { fmtDate } from "../utils/format";

const ACTION_LABELS = {
  encerrar_protocolo_critico: "Encerrar protocolo crítico",
  notificacao_externa: "Notificação externa",
  alterar_configuracao: "Alterar configuração",
};

const STATUS_BADGE = {
  PENDENTE: "b-amb",
  APROVADA: "b-grn",
  REJEITADA: "b-red",
};

export default function Aprovacoes({
  canDecide,
  canScanSla,
  refreshKey,
  onChanged,
  onOpenProtocol,
}) {
  const toast = useToast();
  const [statusFiltro, setStatusFiltro] = useState("PENDENTE");
  const [items, setItems] = useState([]);
  const [loading, setLoading] = useState(true);
  const [busyId, setBusyId] = useState(null);
  const [comentarios, setComentarios] = useState({});
  const [scanning, setScanning] = useState(false);
  const [scanResult, setScanResult] = useState(null);

  const load = useCallback(() => {
    setLoading(true);
    const query = statusFiltro ? `?status=${encodeURIComponent(statusFiltro)}` : "";
    api.get(`/aprovacoes${query}`)
      .then(setItems)
      .catch((error) => toast(error.message, "error"))
      .finally(() => setLoading(false));
  }, [statusFiltro, toast]);

  useEffect(() => {
    load();
  }, [load, refreshKey]);

  async function decidir(item, decisao) {
    setBusyId(item.id);
    try {
      const comentario = (comentarios[item.id] || "").trim() || null;
      await api.post(`/aprovacoes/${item.id}/${decisao}`, { comentario });
      toast(
        decisao === "aprovar"
          ? `Solicitação #${item.id} aprovada e executada.`
          : `Solicitação #${item.id} rejeitada.`,
      );
      setComentarios((current) => {
        const next = { ...current };
        delete next[item.id];
        return next;
      });
      load();
      onChanged();
    } catch (error) {
      toast(error.message, "error");
    } finally {
      setBusyId(null);
    }
  }

  async function verificarSlas() {
    setScanning(true);
    try {
      const result = await api.post("/workflows/sla/verificar", {});
      setScanResult(result);
      toast(
        `Varredura concluída: ${result.verificados} protocolo(s) verificado(s), `
        + `${result.alertas_pre_sla + result.escalonamentos_sla + result.alertas_parados} alerta(s).`,
      );
      onChanged();
    } catch (error) {
      toast(error.message, "error");
    } finally {
      setScanning(false);
    }
  }

  return (
    <div style={{ display: "grid", gap: 16 }}>
      {canScanSla && (
        <section className="card">
          <div className="card-hd">
            <div>
              <div className="card-title">Monitor de SLA, Deadlines e Escalonamento</div>
              <div className="card-sub">
                Worker periódico verifica prazos próximos do vencimento, SLAs estourados e protocolos parados.
              </div>
            </div>
            <button
              className="btn btn-primary btn-sm"
              type="button"
              onClick={verificarSlas}
              disabled={scanning}
            >
              {scanning ? "Verificando…" : "Verificar SLAs agora"}
            </button>
          </div>
          {scanResult && (
            <div style={{ padding: "14px 20px", display: "flex", gap: 18, flexWrap: "wrap", fontSize: 12.5 }}>
              <span>Verificados: <strong>{scanResult.verificados}</strong></span>
              <span>Alertas pré-SLA: <strong>{scanResult.alertas_pre_sla}</strong></span>
              <span>Escalonados por SLA: <strong>{scanResult.escalonamentos_sla}</strong></span>
              <span>Protocolos parados: <strong>{scanResult.alertas_parados}</strong></span>
              <span>Webhooks enviados: <strong>{scanResult.webhooks_enviados}</strong></span>
            </div>
          )}
        </section>
      )}

      <section className="card">
        <div className="card-hd">
          <div>
            <div className="card-title">Aprovação Humana (Human-in-the-Loop)</div>
            <div className="card-sub">
              Ações sensíveis aguardam validação humana antes de serem executadas.
            </div>
          </div>
          <div className="filters">
            {[
              { value: "PENDENTE", label: "Pendentes" },
              { value: "APROVADA", label: "Aprovadas" },
              { value: "REJEITADA", label: "Rejeitadas" },
              { value: "", label: "Todas" },
            ].map((option) => (
              <button
                key={option.label}
                type="button"
                className={`btn btn-sm ${statusFiltro === option.value ? "btn-primary" : "btn-ghost"}`}
                onClick={() => setStatusFiltro(option.value)}
              >
                {option.label}
              </button>
            ))}
          </div>
        </div>

        {loading ? (
          <div className="loading-line">Carregando aprovações…</div>
        ) : items.length === 0 ? (
          <div className="empty">
            <div className="empty-icon">✓</div>
            <div className="empty-text">Nenhuma pendência encontrada para o filtro selecionado.</div>
          </div>
        ) : (
          <div className="role-list">
            {items.map((item) => (
              <article className="approval-card" key={item.id}>
                <div className="role-item-head" style={{ flexWrap: "wrap" }}>
                  <div style={{ display: "flex", alignItems: "center", gap: 8, flexWrap: "wrap" }}>
                    <strong>#{item.id} · {ACTION_LABELS[item.acao] || item.acao}</strong>
                    <span className={`badge ${STATUS_BADGE[item.status] || "b-gray"}`}>
                      <span className="bd" />
                      {item.status}
                    </span>
                    <span className="trigger-pill">
                      {TRIGGER_LABELS[item.solicitante_tipo] || item.solicitante_tipo}
                    </span>
                  </div>
                  <span className="card-sub">{fmtDate(item.criado_em)}</span>
                </div>

                <div className="approval-meta">
                  <span>Solicitante: <strong>{item.solicitante_nome}</strong></span>
                  {item.protocolo_numero && (
                    <button
                      type="button"
                      className="auth-link"
                      onClick={() => onOpenProtocol(item.protocolo_numero)}
                    >
                      Protocolo {item.protocolo_numero}
                    </button>
                  )}
                  {item.departamento_chave && <span>Setor: <code>{item.departamento_chave}</code></span>}
                </div>

                {item.motivo && <p style={{ margin: "8px 0", color: "var(--t)" }}>{item.motivo}</p>}

                {item.payload && Object.keys(item.payload).length > 0 && (
                  <div className="protocol-history-meta" style={{ marginTop: 4 }}>
                    {Object.entries(item.payload)
                      .filter(([, val]) => val !== null && val !== undefined && val !== "")
                      .map(([k, v]) => `${k}: ${typeof v === "object" ? JSON.stringify(v) : v}`)
                      .join(" · ")}
                  </div>
                )}

                {item.aprovador_nome && (
                  <div className="protocol-history-meta" style={{ marginTop: 8 }}>
                    Decidido por <strong>{item.aprovador_nome}</strong> em {fmtDate(item.decidido_em)}
                    {item.decisao_comentario ? ` — "${item.decisao_comentario}"` : ""}
                  </div>
                )}

                {item.status === "PENDENTE" && canDecide && (
                  <div className="approval-actions">
                    <input
                      className="fi"
                      type="text"
                      maxLength={500}
                      placeholder="Comentário da decisão (opcional)…"
                      value={comentarios[item.id] || ""}
                      onChange={(event) => setComentarios((current) => ({
                        ...current,
                        [item.id]: event.target.value,
                      }))}
                    />
                    <button
                      type="button"
                      className="btn btn-primary btn-sm"
                      disabled={busyId === item.id}
                      onClick={() => decidir(item, "aprovar")}
                    >
                      {busyId === item.id ? "Processando…" : "Aprovar e executar"}
                    </button>
                    <button
                      type="button"
                      className="btn btn-danger btn-sm"
                      disabled={busyId === item.id}
                      onClick={() => decidir(item, "rejeitar")}
                    >
                      Rejeitar
                    </button>
                  </div>
                )}
              </article>
            ))}
          </div>
        )}
      </section>
    </div>
  );
}
