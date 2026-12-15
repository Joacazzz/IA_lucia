import { useState } from "react";
import { WORKFLOW_STATES } from "../../utils/constants";

export default function ProtocolFiltersBar({
  deptos,
  responsaveis,
  modelos,
  canFilterResponsavel,
  fArquivados,
  onArquivadosChange,
  meus,
  onToggleMeus,
  fAtrasados,
  onToggleAtrasados,
  busca,
  onBuscaChange,
  fDepto,
  onDeptoChange,
  fEstado,
  onEstadoChange,
  ordenacao,
  onOrdenacaoChange,
  fPrioridade,
  onPrioridadeChange,
  fResponsavelId,
  onResponsavelChange,
  fModeloId,
  onModeloChange,
  fCriadoDe,
  onCriadoDeChange,
  fCriadoAte,
  onCriadoAteChange,
  onClearAdvanced,
}) {
  const [showAdvanced, setShowAdvanced] = useState(false);

  const activeAdvancedCount = [
    fPrioridade,
    fResponsavelId,
    fModeloId,
    fCriadoDe,
    fCriadoAte,
  ].filter(Boolean).length;

  const visibleModelos = fDepto
    ? modelos.filter((m) => m.departamento_chave === fDepto)
    : modelos;

  return (
    <div className="protocol-toolbar">
      <div className="protocol-toolbar-row">
        <div className="segmented-pills" role="group" aria-label="Visualização de arquivo">
          <button
            type="button"
            className={`segmented-pill ${fArquivados === "ativos" ? "active" : ""}`}
            onClick={() => onArquivadosChange("ativos")}
          >
            Ativos
          </button>
          <button
            type="button"
            className={`segmented-pill ${fArquivados === "arquivados" ? "active" : ""}`}
            onClick={() => onArquivadosChange("arquivados")}
          >
            Arquivados
          </button>
        </div>
        <button
          type="button"
          className={`btn btn-sm ${meus ? "btn-primary" : "btn-ghost"}`}
          aria-pressed={meus}
          onClick={onToggleMeus}
        >
          Meus
        </button>
        <button
          type="button"
          className={`btn btn-sm ${fAtrasados ? "btn-primary" : "btn-ghost"}`}
          aria-pressed={fAtrasados}
          onClick={onToggleAtrasados}
        >
          Atrasados
        </button>
        <button
          type="button"
          className={`btn btn-sm ${showAdvanced || activeAdvancedCount > 0 ? "btn-primary" : "btn-ghost"}`}
          aria-expanded={showAdvanced || activeAdvancedCount > 0}
          onClick={() => setShowAdvanced((open) => !open)}
        >
          Filtros avançados{activeAdvancedCount > 0 ? ` (${activeAdvancedCount})` : ""}
        </button>
        {activeAdvancedCount > 0 && (
          <button
            type="button"
            className="btn btn-ghost btn-sm"
            onClick={onClearAdvanced}
          >
            Limpar avançados
          </button>
        )}
      </div>

      <div className="protocol-toolbar-row">
        <input
          className="input protocol-search"
          type="search"
          placeholder="Buscar por número ou descrição…"
          value={busca}
          onChange={(e) => onBuscaChange(e.target.value)}
        />
        <select className="select" value={fDepto} onChange={(e) => onDeptoChange(e.target.value)}>
          <option value="">Todos os setores</option>
          {deptos.map((d) => <option key={d.chave} value={d.chave}>{d.nome}</option>)}
        </select>
        <select
          className="select"
          aria-label="Filtrar por estado"
          value={fEstado}
          onChange={(e) => onEstadoChange(e.target.value)}
        >
          <option value="">Todos os estados</option>
          {WORKFLOW_STATES.map((state) => <option key={state} value={state}>{state}</option>)}
          <option value="Cancelado">Cancelado</option>
        </select>
        <select
          className="select"
          aria-label="Ordenar protocolos"
          value={ordenacao}
          onChange={(event) => onOrdenacaoChange(event.target.value)}
        >
          <option value="atualizacao">Mais recentes</option>
          <option value="sla">SLA mais próximo</option>
        </select>
      </div>

      {(showAdvanced || activeAdvancedCount > 0) && (
        <div className="protocol-toolbar-row">
          <select
            className="select"
            aria-label="Filtrar por prioridade"
            value={fPrioridade}
            onChange={(e) => onPrioridadeChange(e.target.value)}
          >
            <option value="">Todas as prioridades</option>
            <option value="critica">Crítica</option>
            <option value="alta">Alta</option>
            <option value="normal">Normal</option>
            <option value="baixa">Baixa</option>
          </select>

          {canFilterResponsavel && (
            <select
              className="select"
              aria-label="Filtrar por responsável"
              value={fResponsavelId}
              onChange={(e) => onResponsavelChange(e.target.value)}
            >
              <option value="">Todos os responsáveis</option>
              <option value="0">Sem atribuição</option>
              {responsaveis.map((r) => (
                <option key={r.id} value={r.id}>{r.nome}</option>
              ))}
            </select>
          )}

          {visibleModelos.length > 0 && (
            <select
              className="select"
              aria-label="Filtrar por modelo"
              value={fModeloId}
              onChange={(e) => onModeloChange(e.target.value)}
            >
              <option value="">Todos os modelos</option>
              {visibleModelos.map((m) => (
                <option key={m.id} value={m.id}>{m.nome}</option>
              ))}
            </select>
          )}

          <input
            className="input"
            style={{ width: "auto" }}
            type="date"
            aria-label="Aberto a partir de"
            title="Aberto a partir de"
            value={fCriadoDe}
            onChange={(e) => onCriadoDeChange(e.target.value)}
          />
          <input
            className="input"
            style={{ width: "auto" }}
            type="date"
            aria-label="Aberto até"
            title="Aberto até"
            value={fCriadoAte}
            onChange={(e) => onCriadoAteChange(e.target.value)}
          />
        </div>
      )}
    </div>
  );
}
