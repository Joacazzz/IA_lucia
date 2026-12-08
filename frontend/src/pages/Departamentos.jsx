import { useEffect, useState } from "react";
import { api } from "../api";
import Modal from "../components/Modal";
import { useToast } from "../components/Toasts";

const CARD_TONES = [
  "teal",
  "sky",
  "violet",
  "amber",
  "emerald",
  "coral",
];

export default function Departamentos({ deptos, canUpdate, isMaster, onUpdated }) {
  const toast = useToast();
  const [editing, setEditing] = useState(null);
  const [editForm, setEditForm] = useState(null);
  const [savingEdit, setSavingEdit] = useState(false);

  const comSla = deptos.filter((d) => d.sla_horas != null).length;

  function abrirEdicaoMaster(depto) {
    setEditing(depto);
    setEditForm({
      ramal: depto.ramal || "",
      email: depto.email || "",
      horario: depto.horario || "",
      descricao: depto.descricao || "",
      sla_horas: depto.sla_horas ?? "",
    });
  }

  async function salvarEdicaoMaster(event) {
    event.preventDefault();
    if (!editing || !editForm) return;
    setSavingEdit(true);
    try {
      const payload = {
        ramal: editForm.ramal.trim() || null,
        email: editForm.email.trim() || null,
        horario: editForm.horario.trim() || null,
        descricao: editForm.descricao.trim() || null,
        sla_horas: editForm.sla_horas === "" ? null : Number(editForm.sla_horas),
      };
      await api.patch(`/departamentos/${editing.chave}`, payload);
      toast(`Departamento ${editing.nome} atualizado.`);
      setEditing(null);
      setEditForm(null);
      onUpdated();
    } catch (error) {
      toast(error.message, "error");
    } finally {
      setSavingEdit(false);
    }
  }

  return (
    <div className="dash-organic">
      <section className="dash-hero page-hero-deptos">
        <div className="dash-hero-copy">
          <span className="dash-hero-eyebrow">Estrutura organizacional</span>
          <h2>Departamentos, canais e SLAs</h2>
          <p>
            Visualize os setores ativos, horários de atendimento, contatos diretos e prazos de resposta.
            {isMaster && " Como MASTER, você pode editar ramal, e-mail e horário de cada setor."}
          </p>
        </div>
        <div className="dash-hero-pills">
          <div className="dash-hero-pill">
            <span className="dash-hero-pill-val">{deptos.length}</span>
            <span className="dash-hero-pill-lbl">Setores ativos</span>
          </div>
          <div className="dash-hero-pill">
            <span className="dash-hero-pill-val">{comSla}</span>
            <span className="dash-hero-pill-lbl">Com SLA definido</span>
          </div>
        </div>
      </section>

      <div className="deptos-organic-grid">
        {deptos.map((depto, idx) => (
          <DepartamentoCard
            key={depto.chave}
            depto={depto}
            tone={CARD_TONES[idx % CARD_TONES.length]}
            canUpdate={canUpdate}
            isMaster={isMaster}
            onEdit={() => abrirEdicaoMaster(depto)}
            onUpdated={onUpdated}
          />
        ))}
      </div>

      {editing && editForm && (
        <Modal
          title={`Editar departamento: ${editing.icone ? `${editing.icone} ` : ""}${editing.nome}`}
          onClose={() => setEditing(null)}
          footer={<>
            <button className="btn btn-ghost btn-sm" onClick={() => setEditing(null)} disabled={savingEdit}>
              Cancelar
            </button>
            <button className="btn btn-primary btn-sm" type="submit" form="edit-dept-form" disabled={savingEdit}>
              {savingEdit ? "Salvando…" : "Salvar departamento"}
            </button>
          </>}
        >
          <form id="edit-dept-form" className="role-form" style={{ padding: 0 }} onSubmit={salvarEdicaoMaster}>
            <div className="g2">
              <div className="fg">
                <label className="fl" htmlFor="edit-dept-ramal">Ramal</label>
                <input
                  id="edit-dept-ramal"
                  className="fi"
                  maxLength={40}
                  placeholder="ex.: 1001"
                  value={editForm.ramal}
                  onChange={(e) => setEditForm((cur) => ({ ...cur, ramal: e.target.value }))}
                />
              </div>
              <div className="fg">
                <label className="fl" htmlFor="edit-dept-sla">SLA (horas corridas)</label>
                <input
                  id="edit-dept-sla"
                  className="fi"
                  type="number"
                  min="1"
                  max="8760"
                  step="1"
                  placeholder="Sem SLA"
                  value={editForm.sla_horas}
                  onChange={(e) => setEditForm((cur) => ({ ...cur, sla_horas: e.target.value }))}
                />
              </div>
            </div>

            <div className="fg">
              <label className="fl" htmlFor="edit-dept-email">E-mail do setor</label>
              <input
                id="edit-dept-email"
                className="fi"
                type="email"
                placeholder="setor@empresa.com.br"
                value={editForm.email}
                onChange={(e) => setEditForm((cur) => ({ ...cur, email: e.target.value }))}
              />
            </div>

            <div className="fg">
              <label className="fl" htmlFor="edit-dept-horario">Horário de funcionamento</label>
              <input
                id="edit-dept-horario"
                className="fi"
                maxLength={200}
                placeholder="ex.: Seg-Sex 08h-18h"
                value={editForm.horario}
                onChange={(e) => setEditForm((cur) => ({ ...cur, horario: e.target.value }))}
              />
            </div>

            <div className="fg">
              <label className="fl" htmlFor="edit-dept-desc">Descrição</label>
              <textarea
                id="edit-dept-desc"
                className="ft"
                maxLength={1000}
                value={editForm.descricao}
                onChange={(e) => setEditForm((cur) => ({ ...cur, descricao: e.target.value }))}
              />
            </div>
          </form>
        </Modal>
      )}
    </div>
  );
}

function DepartamentoCard({ depto, tone, canUpdate, isMaster, onEdit, onUpdated }) {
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
    <article className={`organic-card organic-tone-${tone}`}>
      <div className="organic-card-top">
        <span className="organic-icon-pill" aria-hidden="true">{depto.icone || "🏢"}</span>
        <div style={{ flex: 1, minWidth: 0 }}>
          <div className="organic-card-title">{depto.nome}</div>
          <code className="organic-card-code">{depto.chave}</code>
        </div>
        {depto.sla_horas ? (
          <span className="badge b-grn"><span className="bd" />{depto.sla_horas} h</span>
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
              Editar setor (ramal, e-mail, horário)
            </button>
          )}
          {canUpdate && (
            <div className="depto-sla-inline">
              <label className="fl" htmlFor={`sla-${depto.chave}`} style={{ marginBottom: 4 }}>
                Ajuste rápido de SLA (horas)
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
          )}
        </div>
      )}
    </article>
  );
}
