import { useState } from "react";
import { WORKFLOW_TRANSITIONS } from "../../utils/constants";
import { deptoLabel } from "../../utils/format";
import { isProtocolClosed } from "./constants";

export default function ProtocolWorkflowPanel({
  proto,
  deptosByKey,
  canUpdate,
  canReadMemory,
  canWriteMemory,
  saving,
  archiving,
  ultimoSnapshot,
  onTransition,
  onExecuteIntent,
  onGenerateSnapshot,
  onRequestCancel,
  onToggleArchive,
}) {
  const [innerTab, setInnerTab] = useState("fluxo");
  const [motivoWorkflow, setMotivoWorkflow] = useState("");
  const [intencaoSelecionada, setIntencaoSelecionada] = useState("");
  const [mensagemIntencao, setMensagemIntencao] = useState("");

  const currentWorkflowState = proto.workflow_state || "ABERTO";
  const nextStates = WORKFLOW_TRANSITIONS[currentWorkflowState] || [];
  const closed = isProtocolClosed(proto);

  async function handleTransition(nextState) {
    const ok = await onTransition(nextState, motivoWorkflow.trim() || null);
    if (ok) setMotivoWorkflow("");
  }

  async function handleIntentSubmit(event) {
    event.preventDefault();
    const ok = await onExecuteIntent(intencaoSelecionada || null, mensagemIntencao.trim() || null);
    if (ok) setMensagemIntencao("");
  }

  return (
    <>
      <div className="inner-tabs" role="tablist" aria-label="Controles do protocolo">
        <button
          type="button"
          role="tab"
          aria-selected={innerTab === "fluxo"}
          className={`inner-tab ${innerTab === "fluxo" ? "active" : ""}`}
          onClick={() => setInnerTab("fluxo")}
        >
          Fluxo & Estado
        </button>
        {canUpdate && (
          <button
            type="button"
            role="tab"
            aria-selected={innerTab === "ia"}
            className={`inner-tab ${innerTab === "ia" ? "active" : ""}`}
            onClick={() => setInnerTab("ia")}
          >
            IA / Intenção
          </button>
        )}
        {canReadMemory && (
          <button
            type="button"
            role="tab"
            aria-selected={innerTab === "resumo"}
            className={`inner-tab ${innerTab === "resumo" ? "active" : ""}`}
            onClick={() => setInnerTab("resumo")}
          >
            Resumo
          </button>
        )}
      </div>

      {innerTab === "fluxo" && (
        <div className="workflow-box" style={{ marginTop: 0 }}>
          {proto.departamento_proximo_chave && canUpdate && !closed && (
            <div className="card-sub">
              Ao concluir esta etapa, o protocolo segue automaticamente para{" "}
              <strong>{deptoLabel(deptosByKey, proto.departamento_proximo_chave)}</strong>.
            </div>
          )}
          {!canUpdate ? (
            <div className="card-sub">Somente o setor de destino pode alterar o estado deste protocolo.</div>
          ) : nextStates.length === 0 ? (
            <div style={{ display: "flex", alignItems: "center", justifyContent: "space-between", gap: 10, flexWrap: "wrap" }}>
              <span className="card-sub">Protocolo encerrado ({currentWorkflowState}).</span>
              <button
                type="button"
                className="btn btn-ghost btn-sm"
                onClick={onToggleArchive}
                disabled={archiving || saving}
              >
                {archiving ? "…" : proto.arquivado ? "Restaurar do arquivo" : "Arquivar protocolo"}
              </button>
            </div>
          ) : (
            <>
              <input
                className="fi"
                type="text"
                maxLength={500}
                placeholder="Motivo da transição (opcional)…"
                value={motivoWorkflow}
                onChange={(event) => setMotivoWorkflow(event.target.value)}
              />
              <div className="workflow-actions">
                {nextStates.map((nextState) => (
                  <button
                    key={nextState}
                    type="button"
                    className={`btn btn-sm ${nextState === "CONCLUIDO" ? "btn-primary" : "btn-ghost"}`}
                    disabled={saving}
                    onClick={() => handleTransition(nextState)}
                  >
                    → {nextState}
                    {nextState === "CONCLUIDO" && proto.critico ? " (aprovação)" : ""}
                  </button>
                ))}
                <button
                  type="button"
                  className="btn btn-danger btn-sm"
                  style={{ marginLeft: "auto" }}
                  disabled={saving}
                  onClick={onRequestCancel}
                >
                  Cancelar
                </button>
              </div>
            </>
          )}
        </div>
      )}

      {innerTab === "ia" && canUpdate && (
        <form className="workflow-box" style={{ marginTop: 0 }} onSubmit={handleIntentSubmit}>
          <div className="card-sub">
            A IA classifica a intenção e o servidor valida e executa a regra determinística.
          </div>
          <select
            className="fs"
            aria-label="Intenção classificada"
            value={intencaoSelecionada}
            onChange={(event) => setIntencaoSelecionada(event.target.value)}
          >
            <option value="">Classificar automaticamente pelo texto</option>
            <option value="iniciar_atendimento">iniciar_atendimento → EM_EXECUCAO</option>
            <option value="solicitar_dados">solicitar_dados → AGUARDANDO_DADO</option>
            <option value="fornecer_dados">fornecer_dados → EM_EXECUCAO</option>
            <option value="bloquear">bloquear → BLOQUEADO</option>
            <option value="desbloquear">desbloquear → EM_EXECUCAO</option>
            <option value="reabrir">reabrir → ABERTO</option>
            <option value="concluir">concluir → CONCLUIDO</option>
            <option value="notificar_externo">notificar_externo → Aprovação humana</option>
          </select>
          <div style={{ display: "flex", gap: 8 }}>
            <input
              className="fi"
              type="text"
              placeholder="Mensagem ou contexto…"
              value={mensagemIntencao}
              onChange={(event) => setMensagemIntencao(event.target.value)}
            />
            <button className="btn btn-primary btn-sm" type="submit" disabled={saving}>
              Executar
            </button>
          </div>
        </form>
      )}

      {innerTab === "resumo" && canReadMemory && (
        <div className="workflow-box" style={{ marginTop: 0 }}>
          <div className="workflow-box-title">
            <span>Último snapshot estruturado</span>
            {canWriteMemory && (
              <button
                type="button"
                className="btn btn-ghost btn-sm"
                disabled={saving}
                onClick={onGenerateSnapshot}
              >
                Gerar snapshot
              </button>
            )}
          </div>
          {!ultimoSnapshot ? (
            <div className="card-sub">
              Nenhum snapshot ainda. Ao pausar ou encerrar o protocolo, o resumo é gerado automaticamente.
            </div>
          ) : (
            <div style={{ display: "grid", gap: 8, fontSize: 12.5 }}>
              <div style={{ color: "var(--t)" }}>{ultimoSnapshot.resumo}</div>
              {ultimoSnapshot.decisoes.length > 0 && (
                <div><strong>Decisões:</strong> {ultimoSnapshot.decisoes.slice(0, 3).join(" · ")}</div>
              )}
              {ultimoSnapshot.pendencias.length > 0 && (
                <div><strong>Pendências:</strong> {ultimoSnapshot.pendencias.join(" · ")}</div>
              )}
              {ultimoSnapshot.proximos_passos.length > 0 && (
                <div><strong>Próximos passos:</strong> {ultimoSnapshot.proximos_passos.slice(0, 2).join(" · ")}</div>
              )}
            </div>
          )}
        </div>
      )}
    </>
  );
}
