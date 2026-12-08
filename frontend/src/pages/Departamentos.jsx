import { useEffect, useState } from "react";
import { api } from "../api";
import { useToast } from "../components/Toasts";

export default function Departamentos({ deptos, canUpdate, onUpdated }) {
  return (
    <div className="deptos-grid">
      {deptos.map((depto) => (
        <DepartamentoCard
          key={depto.chave}
          depto={depto}
          canUpdate={canUpdate}
          onUpdated={onUpdated}
        />
      ))}
    </div>
  );
}

function DepartamentoCard({ depto, canUpdate, onUpdated }) {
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

  return (
    <div className="depto-card" key={depto.chave}>
      <div className="depto-ic">{depto.icone}</div>
      <div className="depto-nm">{depto.nome}</div>
      <div className="depto-ds">{depto.descricao}</div>
      <div className="depto-row">📞 Ramal <strong>{depto.ramal}</strong></div>
      <div className="depto-row">📧 {depto.email}</div>
      <div className="depto-row">🕐 {depto.horario}</div>
      <div className="depto-row">
        ⏱️ SLA <strong>{depto.sla_horas ? `${depto.sla_horas} h` : "Não configurado"}</strong>
      </div>
      {canUpdate && (
        <div className="depto-sla-edit">
          <label className="fl" htmlFor={`sla-${depto.chave}`}>Prazo em horas corridas</label>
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
            <button className="btn btn-primary btn-sm" onClick={() => salvarSla(false)} disabled={saving}>
              {saving ? "Salvando…" : "Salvar"}
            </button>
          </div>
          <button
            type="button"
            className="btn btn-ghost btn-sm"
            style={{ marginTop: 8, width: "100%", justifyContent: "center" }}
            onClick={() => salvarSla(true)}
            disabled={saving}
          >
            Solicitar alteração via aprovação
          </button>
        </div>
      )}
    </div>
  );
}
