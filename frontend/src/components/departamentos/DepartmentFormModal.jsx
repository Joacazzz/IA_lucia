import { useEffect, useState } from "react";
import { api } from "../../services/api";
import Modal from "../ui/Modal";
import { useToast } from "../ui/Toasts";

const EMPTY_CREATE = {
  chave: "",
  nome: "",
  icone: "🏢",
  ramal: "",
  email: "",
  horario: "",
  descricao: "",
  sla_horas: "",
  auto_atribuicao: false,
};

function toEditForm(depto) {
  return {
    nome: depto.nome || "",
    icone: depto.icone || "🏢",
    ramal: depto.ramal || "",
    email: depto.email || "",
    horario: depto.horario || "",
    descricao: depto.descricao || "",
    sla_horas: depto.sla_horas ?? "",
    auto_atribuicao: Boolean(depto.auto_atribuicao),
    ativo: depto.ativo !== false,
  };
}

export function CreateDepartmentModal({ onClose, onCreated }) {
  const toast = useToast();
  const [createForm, setCreateForm] = useState(EMPTY_CREATE);
  const [saving, setSaving] = useState(false);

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
        auto_atribuicao: Boolean(createForm.auto_atribuicao),
      });
      toast("Departamento criado com sucesso.");
      onCreated();
      onClose();
    } catch (error) {
      toast(error.message, "error");
    } finally {
      setSaving(false);
    }
  }

  return (
    <Modal
      title="Novo departamento"
      onClose={onClose}
      footer={<>
        <button className="btn btn-ghost btn-sm" onClick={onClose} disabled={saving}>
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
            <label className="fl" htmlFor="new-dept-sla">SLA (horas úteis)</label>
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
        <label className="role-permission" style={{ paddingTop: 2 }}>
          <input
            type="checkbox"
            checked={createForm.auto_atribuicao}
            onChange={(e) => setCreateForm((c) => ({ ...c, auto_atribuicao: e.target.checked }))}
          />
          <span>Atribuição automática por menor carga (operadores disponíveis)</span>
        </label>
      </form>
    </Modal>
  );
}

export function EditDepartmentModal({ editing, onClose, onUpdated }) {
  const toast = useToast();
  const [editForm, setEditForm] = useState(() => toEditForm(editing));
  const [saving, setSaving] = useState(false);

  useEffect(() => {
    setEditForm(toEditForm(editing));
  }, [editing]);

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
        auto_atribuicao: Boolean(editForm.auto_atribuicao),
        ativo: editForm.ativo,
      });
      toast(`Departamento ${editForm.nome.trim()} atualizado.`);
      onUpdated();
      onClose();
    } catch (error) {
      toast(error.message, "error");
    } finally {
      setSaving(false);
    }
  }

  return (
    <Modal
      title={`Editar setor: ${editing.nome}`}
      onClose={onClose}
      footer={<>
        <button className="btn btn-ghost btn-sm" onClick={onClose} disabled={saving}>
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
            <label className="fl" htmlFor="edit-dept-sla">SLA (horas úteis)</label>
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
          <label className="fl" htmlFor="edit-dept-horario">Horário de funcionamento (usado no SLA)</label>
          <input
            id="edit-dept-horario"
            className="fi"
            maxLength={200}
            placeholder="ex.: Seg-Sex 08h-18h ou Seg-Sex 08h-12h / 13h-17h"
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
            checked={editForm.auto_atribuicao}
            onChange={(e) => setEditForm((cur) => ({ ...cur, auto_atribuicao: e.target.checked }))}
          />
          <span>Atribuição automática por menor carga (operadores disponíveis)</span>
        </label>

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
  );
}
