import { useEffect, useState } from "react";
import { api } from "../../services/api";
import { useToast } from "../ui/Toasts";

export default function DepartamentoCard({ depto, canUpdate, isMaster, onEdit, onUpdated }) {
  const toast = useToast();
  const [slaHoras, setSlaHoras] = useState(depto.sla_horas ?? "");
  const [saving, setSaving] = useState(false);

  useEffect(() => {
    setSlaHoras(depto.sla_horas ?? "");
  }, [depto.sla_horas]);

  async function salvarSla(solicitarAprovacao = false) {
    const body = {
      sla_horas: slaHoras === "" ? null : Number(slaHoras),
      solicitar_aprovacao: solicitarAprovacao,
    };
    setSaving(true);
    try {
      const result = await api.patch(`/departamentos/${depto.chave}`, body);
      if (result && result.executado === false && result.aprovacao_pendente) {
        toast(result.mensagem || "Alteração enviada para aprovação humana.", "info");
      } else {
        toast("SLA atualizado");
      }
      onUpdated();
    } catch (error) {
      toast(error.message, "error");
    } finally {
      setSaving(false);
    }
  }

  async function alternarAutoAtribuicao(nextValue) {
    setSaving(true);
    try {
      const result = await api.patch(`/departamentos/${depto.chave}`, {
        auto_atribuicao: nextValue,
      });
      if (result && result.executado === false && result.aprovacao_pendente) {
        toast(result.mensagem || "Alteração enviada para aprovação humana.", "info");
      } else {
        toast(
          nextValue
            ? `Atribuição automática ativada em ${depto.nome}.`
            : `Atribuição automática desativada em ${depto.nome}.`,
        );
      }
      onUpdated();
    } catch (error) {
      toast(error.message, "error");
    } finally {
      setSaving(false);
    }
  }

  return (
    <article className="entity-card" style={{ opacity: depto.ativo === false ? 0.65 : 1 }}>
      <div className="organic-card-top">
        <span className="entity-icon-pill" aria-hidden="true">{depto.icone || "🏢"}</span>
        <div style={{ flex: 1, minWidth: 0 }}>
          <div className="organic-card-title">{depto.nome}</div>
          <code className="organic-card-code">{depto.chave}</code>
        </div>
        {depto.ativo === false ? (
          <span className="badge b-red"><span className="bd" />Inativo</span>
        ) : depto.sla_horas ? (
          <span className="badge b-grn"><span className="bd" />{depto.sla_horas} h úteis</span>
        ) : (
          <span className="badge b-gray"><span className="bd" />Sem SLA</span>
        )}
      </div>

      {depto.descricao && <p className="organic-card-desc">{depto.descricao}</p>}

      <div className="organic-meta-list">
        <div className="organic-meta-row">
          <span aria-hidden="true">📞</span>
          <span>Ramal</span>
          <strong>{depto.ramal || "—"}</strong>
        </div>
        <div className="organic-meta-row">
          <span aria-hidden="true">📧</span>
          <span>E-mail</span>
          <strong className="organic-meta-ellipsis">{depto.email || "—"}</strong>
        </div>
        <div className="organic-meta-row">
          <span aria-hidden="true">🕐</span>
          <span>Horário</span>
          <strong>{depto.horario || "—"}</strong>
        </div>
        <div className="organic-meta-row">
          <span aria-hidden="true">⚖️</span>
          <span>Distribuição</span>
          <strong>{depto.auto_atribuicao ? "Automática (menor carga)" : "Manual"}</strong>
        </div>
      </div>

      {(isMaster || canUpdate) && (
        <div className="organic-card-footer">
          {isMaster && (
            <button
              type="button"
              className="btn btn-primary btn-sm"
              style={{ width: "100%", justifyContent: "center" }}
              onClick={onEdit}
            >
              Editar configurações do setor
            </button>
          )}
          {canUpdate && depto.ativo !== false && (
            <>
              <label className="role-permission" style={{ paddingTop: 2, fontSize: 12.5 }}>
                <input
                  type="checkbox"
                  checked={Boolean(depto.auto_atribuicao)}
                  disabled={saving}
                  onChange={(event) => alternarAutoAtribuicao(event.target.checked)}
                />
                <span>Atribuir automaticamente por menor carga</span>
              </label>
              <div className="depto-sla-inline">
                <label className="fl" htmlFor={`sla-${depto.chave}`} style={{ marginBottom: 4 }}>
                  SLA (horas úteis)
                </label>
                <div className="depto-sla-controls">
                  <input
                    id={`sla-${depto.chave}`}
                    className="input"
                    type="number"
                    min="1"
                    max="8760"
                    step="1"
                    placeholder="Sem SLA"
                    value={slaHoras}
                    onChange={(event) => setSlaHoras(event.target.value)}
                  />
                  <button className="btn btn-ghost btn-sm" onClick={() => salvarSla(false)} disabled={saving}>
                    {saving ? "…" : "Salvar"}
                  </button>
                  <button
                    type="button"
                    className="btn btn-ghost btn-sm"
                    title="Enviar alteração para aprovação humana"
                    onClick={() => salvarSla(true)}
                    disabled={saving}
                  >
                    Aprovar
                  </button>
                </div>
              </div>
            </>
          )}
        </div>
      )}
    </article>
  );
}
