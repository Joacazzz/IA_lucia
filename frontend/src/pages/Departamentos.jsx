import { useCallback, useEffect, useState } from "react";
import { api } from "../api";
import Modal from "../components/Modal";
import { useToast } from "../components/Toasts";

const EMPTY_CREATE = {
  chave: "",
  nome: "",
  icone: "🏢",
  ramal: "",
  email: "",
  horario: "",
  descricao: "",
  sla_horas: "",
};

export default function Departamentos({ deptos, canUpdate, isMaster, onUpdated }) {
  const toast = useToast();
  const [showInactive, setShowInactive] = useState(false);
  const [allDeptos, setAllDeptos] = useState(null);
  const [creating, setCreating] = useState(false);
  const [createForm, setCreateForm] = useState(EMPTY_CREATE);
  const [editing, setEditing] = useState(null);
  const [editForm, setEditForm] = useState(null);
  const [saving, setSaving] = useState(false);

  const loadAllForMaster = useCallback(() => {
    if (!isMaster || !showInactive) {
      setAllDeptos(null);
      return;
    }
    api.get("/departamentos?incluir_inativos=true")
      .then(setAllDeptos)
      .catch((error) => toast(error.message, "error"));
  }, [isMaster, showInactive, toast]);

  useEffect(() => {
    loadAllForMaster();
  }, [loadAllForMaster, deptos]);

  const lista = showInactive && allDeptos ? allDeptos : deptos;
  const comSla = lista.filter((d) => d.ativo && d.sla_horas != null).length;

  function abrirEdicaoMaster(depto) {
    setEditing(depto);
    setEditForm({
      nome: depto.nome || "",
      icone: depto.icone || "🏢",
      ramal: depto.ramal || "",
      email: depto.email || "",
      horario: depto.horario || "",
      descricao: depto.descricao || "",
      sla_horas: depto.sla_horas ?? "",
      ativo: depto.ativo !== false,
    });
  }

  async function criarDepartamento(event) {
    event.preventDefault();
    setSaving(true);
    try {
      await api.post("/departamentos", {
        chave: createForm.chave.trim().toLowerCase(),
        nome: createForm.nome.trim(),
        icone: createForm.icone.trim() || "🏢",
        ramal: createForm.ramal.trim() || null,
        email: createForm.email.trim() || null,
        horario: createForm.horario.trim() || null,
        descricao: createForm.descricao.trim() || null,
        sla_horas: createForm.sla_horas === "" ? null : Number(createForm.sla_horas),
      });
      toast("Departamento criado com sucesso.");
      setCreating(false);
      setCreateForm(EMPTY_CREATE);
      onUpdated();
      loadAllForMaster();
    } catch (error) {
      toast(error.message, "error");
    } finally {
      setSaving(false);
    }
  }

  async function salvarEdicaoMaster(event) {
    event.preventDefault();
    if (!editing || !editForm) return;
    setSaving(true);
    try {
      await api.patch(`/departamentos/${editing.chave}`, {
        nome: editForm.nome.trim(),
        icone: editForm.icone.trim() || "🏢",
        ramal: editForm.ramal.trim() || null,
        email: editForm.email.trim() || null,
        horario: editForm.horario.trim() || null,
        descricao: editForm.descricao.trim() || null,
        sla_horas: editForm.sla_horas === "" ? null : Number(editForm.sla_horas),
        ativo: editForm.ativo,
      });
      toast(`Departamento ${editForm.nome.trim()} atualizado.`);
      setEditing(null);
      setEditForm(null);
      onUpdated();
      loadAllForMaster();
    } catch (error) {
      toast(error.message, "error");
    } finally {
      setSaving(false);
    }
  }

  return (
    <div style={{ display: "grid", gap: 16 }}>
      <section className="card section-head-card">
        <div>
          <div className="section-head-title">Departamentos</div>
          <div className="card-sub">
            {lista.filter((d) => d.ativo).length} ativo(s) · {comSla} com SLA configurado
          </div>
        </div>
        <div className="filters">
          {isMaster && (
            <>
              <button
                type="button"
                className={`btn btn-sm ${showInactive ? "btn-primary" : "btn-ghost"}`}
                onClick={() => setShowInactive((v) => !v)}
              >
                {showInactive ? "Ocultar inativos" : "Mostrar inativos"}
              </button>
              <button
                type="button"
                className="btn btn-primary btn-sm"
                onClick={() => { setCreateForm(EMPTY_CREATE); setCreating(true); }}
              >
                + Novo departamento
              </button>
            </>
          )}
        </div>
      </section>

      <div className="deptos-organic-grid">
        {lista.map((depto) => (
          <DepartamentoCard
            key={depto.chave}
            depto={depto}
            canUpdate={canUpdate}
            isMaster={isMaster}
            onEdit={() => abrirEdicaoMaster(depto)}
            onUpdated={() => { onUpdated(); loadAllForMaster(); }}
          />
        ))}
      </div>

      {creating && (
        <Modal
          title="Novo departamento"
          onClose={() => setCreating(false)}
          footer={<>
            <button className="btn btn-ghost btn-sm" onClick={() => setCreating(false)} disabled={saving}>
              Cancelar
            </button>
            <button className="btn btn-primary btn-sm" type="submit" form="create-dept-form" disabled={saving}>
              {saving ? "Criando…" : "Criar departamento"}
            </button>
          </>}
        >
          <form id="create-dept-form" className="role-form" style={{ padding: 0 }} onSubmit={criarDepartamento}>
            <div className="g2">
              <div className="fg">
                <label className="fl" htmlFor="new-dept-key">Chave *</label>
                <input
                  id="new-dept-key"
                  className="fi"
                  required
                  pattern="[a-z][a-z0-9_-]{1,39}"
                  placeholder="ex.: logistica"
                  value={createForm.chave}
                  onChange={(e) => setCreateForm((c) => ({ ...c, chave: e.target.value }))}
                />
              </div>
              <div className="fg">
                <label className="fl" htmlFor="new-dept-icon">Ícone</label>
                <input
                  id="new-dept-icon"
                  className="fi"
                  maxLength={10}
                  value={createForm.icone}
                  onChange={(e) => setCreateForm((c) => ({ ...c, icone: e.target.value }))}
                />
              </div>
            </div>
            <div className="fg">
              <label className="fl" htmlFor="new-dept-name">Nome do setor *</label>
              <input
                id="new-dept-name"
                className="fi"
                required
                minLength={2}
                maxLength={200}
                placeholder="ex.: Logística e Frota"
                value={createForm.nome}
                onChange={(e) => setCreateForm((c) => ({ ...c, nome: e.target.value }))}
              />
            </div>
            <div className="g2">
              <div className="fg">
                <label className="fl" htmlFor="new-dept-ramal">Ramal</label>
                <input
                  id="new-dept-ramal"
                  className="fi"
                  maxLength={40}
                  placeholder="ex.: 1010"
                  value={createForm.ramal}
                  onChange={(e) => setCreateForm((c) => ({ ...c, ramal: e.target.value }))}
                />
              </div>
              <div className="fg">
                <label className="fl" htmlFor="new-dept-sla">SLA (horas)</label>
                <input
                  id="new-dept-sla"
                  className="fi"
                  type="number"
                  min="1"
                  max="8760"
                  placeholder="Sem SLA"
                  value={createForm.sla_horas}
                  onChange={(e) => setCreateForm((c) => ({ ...c, sla_horas: e.target.value }))}
                />
              </div>
            </div>
            <div className="fg">
              <label className="fl" htmlFor="new-dept-email">E-mail</label>
              <input
                id="new-dept-email"
                className="fi"
                type="email"
                placeholder="setor@empresa.com.br"
                value={createForm.email}
                onChange={(e) => setCreateForm((c) => ({ ...c, email: e.target.value }))}
              />
            </div>
            <div className="fg">
              <label className="fl" htmlFor="new-dept-horario">Horário de funcionamento</label>
              <input
                id="new-dept-horario"
                className="fi"
                maxLength={200}
                placeholder="ex.: Seg-Sex 08h-18h"
                value={createForm.horario}
                onChange={(e) => setCreateForm((c) => ({ ...c, horario: e.target.value }))}
              />
            </div>
            <div className="fg">
              <label className="fl" htmlFor="new-dept-desc">Descrição</label>
              <textarea
                id="new-dept-desc"
                className="ft"
                style={{ minHeight: 68 }}
                maxLength={1000}
                value={createForm.descricao}
                onChange={(e) => setCreateForm((c) => ({ ...c, descricao: e.target.value }))}
              />
            </div>
          </form>
        </Modal>
      )}

      {editing && editForm && (
        <Modal
          title={`Editar setor: ${editing.nome}`}
          onClose={() => setEditing(null)}
          footer={<>
            <button className="btn btn-ghost btn-sm" onClick={() => setEditing(null)} disabled={saving}>
              Cancelar
            </button>
            <button className="btn btn-primary btn-sm" type="submit" form="edit-dept-form" disabled={saving}>
              {saving ? "Salvando…" : "Salvar alterações"}
            </button>
          </>}
        >
          <form id="edit-dept-form" className="role-form" style={{ padding: 0 }} onSubmit={salvarEdicaoMaster}>
            <div className="g2">
              <div className="fg">
                <label className="fl" htmlFor="edit-dept-name">Nome *</label>
                <input
                  id="edit-dept-name"
                  className="fi"
                  required
                  minLength={2}
                  maxLength={200}
                  value={editForm.nome}
                  onChange={(e) => setEditForm((cur) => ({ ...cur, nome: e.target.value }))}
                />
              </div>
              <div className="fg">
                <label className="fl" htmlFor="edit-dept-icon">Ícone</label>
                <input
                  id="edit-dept-icon"
                  className="fi"
                  maxLength={10}
                  value={editForm.icone}
                  onChange={(e) => setEditForm((cur) => ({ ...cur, icone: e.target.value }))}
                />
              </div>
            </div>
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
                style={{ minHeight: 68 }}
                maxLength={1000}
                value={editForm.descricao}
                onChange={(e) => setEditForm((cur) => ({ ...cur, descricao: e.target.value }))}
              />
            </div>

            <label className="role-permission" style={{ paddingTop: 2 }}>
              <input
                type="checkbox"
                checked={editForm.ativo}
                onChange={(e) => setEditForm((cur) => ({ ...cur, ativo: e.target.checked }))}
              />
              <span>Setor ativo (visível para novos protocolos)</span>
            </label>
          </form>
        </Modal>
      )}
    </div>
  );
}

function DepartamentoCard({ depto, canUpdate, isMaster, onEdit, onUpdated }) {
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
              Editar configurações do setor
            </button>
          )}
          {canUpdate && depto.ativo !== false && (
            <div className="depto-sla-inline">
              <label className="fl" htmlFor={`sla-${depto.chave}`} style={{ marginBottom: 4 }}>
                SLA (horas)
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
