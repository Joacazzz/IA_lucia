import { useEffect, useRef, useState } from "react";
import { api } from "../../services/api";
import { PRESENCE_STATUSES } from "../../utils/constants";
import { resizeImageToDataUrl } from "../../utils/files";
import { formatCpf, formatPhone, onlyDigits } from "../../utils/format";
import { UserAvatar } from "../ui/Badges";
import Modal from "../ui/Modal";
import { useToast } from "../ui/Toasts";

const EMPTY_FORM = {
  nome: "",
  email: "",
  telefone: "",
  cpf: "",
  senha: "",
  papel: "user",
  departamento_chave: "",
};

function toEditForm(account) {
  return {
    nome: account.nome,
    email: account.email,
    telefone: account.telefone ? formatPhone(account.telefone) : "",
    cpf: account.cpf ? formatCpf(account.cpf) : "",
    foto_perfil: account.foto_perfil || null,
    status_presenca: account.status_presenca || "disponivel",
    papel: account.papel,
    departamento_chave: account.departamento_chave || "",
  };
}

export function CreateUserModal({ assignableRoles, deptos, isMaster, onClose, onCreated }) {
  const toast = useToast();
  const defaultRole = assignableRoles.some((r) => r.chave === "user")
    ? "user"
    : (assignableRoles[0]?.chave || "user");
  const [form, setForm] = useState({ ...EMPTY_FORM, papel: defaultRole });
  const [saving, setSaving] = useState(false);

  const setField = (field, formatter) => (event) => {
    const raw = event.target.value;
    const value = formatter ? formatter(raw) : raw;
    setForm((current) => ({ ...current, [field]: value }));
  };

  async function createUser(event) {
    event.preventDefault();
    setSaving(true);
    try {
      const payload = {
        nome: form.nome.trim(),
        email: form.email.trim(),
        telefone: onlyDigits(form.telefone) || null,
        cpf: onlyDigits(form.cpf) || null,
        senha: form.senha,
        papel: form.papel,
        departamento_chave: form.departamento_chave || null,
      };
      const created = await api.post("/usuarios", payload);
      toast("Usuário criado com sucesso.");
      onCreated(created);
      onClose();
    } catch (e) {
      toast(e.message, "error");
    } finally {
      setSaving(false);
    }
  }

  return (
    <Modal
      title="Cadastrar novo usuário"
      onClose={onClose}
      footer={<>
        <button className="btn btn-ghost btn-sm" onClick={onClose} disabled={saving}>
          Cancelar
        </button>
        <button
          className="btn btn-primary btn-sm"
          type="submit"
          form="create-user-form"
          disabled={saving || assignableRoles.length === 0}
        >
          {saving ? "Cadastrando…" : "Cadastrar usuário"}
        </button>
      </>}
    >
      <form id="create-user-form" className="role-form" style={{ padding: 0 }} onSubmit={createUser}>
        <div className="fg">
          <label className="fl" htmlFor="user-name">Nome completo *</label>
          <input id="user-name" className="fi" required value={form.nome} onChange={setField("nome")} autoFocus />
        </div>
        <div className="fg">
          <label className="fl" htmlFor="user-email">E-mail *</label>
          <input id="user-email" className="fi" type="email" required value={form.email} onChange={setField("email")} />
        </div>
        <div className="g2">
          <div className="fg">
            <label className="fl" htmlFor="user-phone">Telefone</label>
            <input
              id="user-phone"
              className="fi"
              type="tel"
              inputMode="numeric"
              placeholder="(11) 99999-9999"
              maxLength={15}
              value={form.telefone}
              onChange={setField("telefone", formatPhone)}
            />
          </div>
          <div className="fg">
            <label className="fl" htmlFor="user-cpf">CPF</label>
            <input
              id="user-cpf"
              className="fi"
              type="text"
              inputMode="numeric"
              placeholder="000.000.000-00"
              maxLength={14}
              value={form.cpf}
              onChange={setField("cpf", formatCpf)}
            />
          </div>
        </div>
        <div className="fg">
          <label className="fl" htmlFor="user-password">Senha inicial *</label>
          <input
            id="user-password"
            className="fi"
            type="password"
            minLength={8}
            maxLength={72}
            placeholder="Mínimo 8 caracteres"
            required
            value={form.senha}
            onChange={setField("senha")}
          />
        </div>
        <div className="g2">
          <div className="fg">
            <label className="fl" htmlFor="user-role">Role *</label>
            <select id="user-role" className="fs" required value={form.papel} onChange={setField("papel")}>
              {assignableRoles.map((role) => (
                <option key={role.chave} value={role.chave}>{role.nome}</option>
              ))}
            </select>
          </div>
          <div className="fg">
            <label className="fl" htmlFor="user-sector">Setor</label>
            <select
              id="user-sector"
              className="fs"
              value={form.departamento_chave}
              onChange={setField("departamento_chave")}
            >
              <option value="">Sem setor</option>
              {deptos.map((department) => (
                <option key={department.chave} value={department.chave}>{department.nome}</option>
              ))}
            </select>
          </div>
        </div>
        {!isMaster && (
          <div className="form-hint">Como ADMIN, você pode criar contas com as roles USER e OPERATOR.</div>
        )}
      </form>
    </Modal>
  );
}

export function EditUserModal({ editing, assignableRoles, deptos, currentUserId, onClose, onUpdated, onUserUpdated, onLogout }) {
  const toast = useToast();
  const [editForm, setEditForm] = useState(() => toEditForm(editing));
  const [saving, setSaving] = useState(false);
  const editPhotoRef = useRef(null);

  useEffect(() => {
    setEditForm(toEditForm(editing));
  }, [editing]);

  async function selecionarFotoEdicao(event) {
    const file = event.target.files?.[0];
    event.target.value = "";
    if (!file) return;
    try {
      const dataUrl = await resizeImageToDataUrl(file, 256);
      setEditForm((current) => ({ ...current, foto_perfil: dataUrl }));
    } catch (error) {
      toast(error.message, "error");
    }
  }

  async function saveUser(event) {
    event.preventDefault();
    setSaving(true);
    try {
      const payload = {
        ...editForm,
        telefone: onlyDigits(editForm.telefone) || null,
        cpf: onlyDigits(editForm.cpf) || null,
        foto_perfil: editForm.foto_perfil || null,
        departamento_chave: editForm.departamento_chave || null,
      };
      const updated = await api.patch(`/usuarios/${editing.id}`, payload);
      onUpdated(updated);
      toast("Usuário atualizado.");
      const accountChanged = editing.id === currentUserId;
      const accessChanged = payload.email.trim().toLowerCase() !== editing.email
        || payload.papel !== editing.papel
        || payload.departamento_chave !== (editing.departamento_chave || null);
      onClose();
      if (accountChanged) {
        onUserUpdated(updated);
        if (accessChanged) onLogout();
      }
    } catch (e) {
      toast(e.message, "error");
    } finally {
      setSaving(false);
    }
  }

  return (
    <Modal
      title={`Editar usuário: ${editing.nome}`}
      onClose={onClose}
      footer={<>
        <button className="btn btn-ghost btn-sm" onClick={onClose}>Cancelar</button>
        <button className="btn btn-primary btn-sm" type="submit" form="edit-user-form" disabled={saving}>
          {saving ? "Salvando…" : "Salvar alterações"}
        </button>
      </>}
    >
      <form id="edit-user-form" className="role-form" style={{ padding: 0 }} onSubmit={saveUser}>
        <div className="fg" style={{ display: "flex", alignItems: "center", gap: 14 }}>
          <UserAvatar
            user={{ ...editing, nome: editForm.nome, foto_perfil: editForm.foto_perfil, status_presenca: editForm.status_presenca }}
            size={56}
            showStatus
          />
          <input
            ref={editPhotoRef}
            type="file"
            accept="image/png,image/jpeg,image/webp"
            hidden
            onChange={selecionarFotoEdicao}
          />
          <div className="filters">
            <button
              type="button"
              className="btn btn-ghost btn-sm"
              onClick={() => editPhotoRef.current?.click()}
            >
              {editForm.foto_perfil ? "Trocar foto" : "Adicionar foto"}
            </button>
            {editForm.foto_perfil && (
              <button
                type="button"
                className="btn btn-ghost btn-sm"
                onClick={() => setEditForm((current) => ({ ...current, foto_perfil: null }))}
              >
                Remover
              </button>
            )}
          </div>
        </div>
        <div className="g2">
          <div className="fg">
            <label className="fl" htmlFor="edit-user-name">Nome *</label>
            <input
              id="edit-user-name"
              className="fi"
              required
              value={editForm.nome}
              onChange={(event) => setEditForm((current) => ({ ...current, nome: event.target.value }))}
            />
          </div>
          <div className="fg">
            <label className="fl" htmlFor="edit-user-status">Status de presença</label>
            <select
              id="edit-user-status"
              className="fs"
              value={editForm.status_presenca}
              onChange={(event) => setEditForm((current) => ({ ...current, status_presenca: event.target.value }))}
            >
              {PRESENCE_STATUSES.map((item) => (
                <option key={item.key} value={item.key}>{item.label}</option>
              ))}
            </select>
          </div>
        </div>
        <div className="fg">
          <label className="fl" htmlFor="edit-user-email">E-mail *</label>
          <input
            id="edit-user-email"
            className="fi"
            type="email"
            required
            value={editForm.email}
            onChange={(event) => setEditForm((current) => ({ ...current, email: event.target.value }))}
          />
        </div>
        <div className="g2">
          <div className="fg">
            <label className="fl" htmlFor="edit-user-phone">Telefone</label>
            <input
              id="edit-user-phone"
              className="fi"
              type="tel"
              inputMode="numeric"
              placeholder="(11) 99999-9999"
              maxLength={15}
              value={editForm.telefone}
              onChange={(event) => setEditForm((current) => ({
                ...current,
                telefone: formatPhone(event.target.value),
              }))}
            />
          </div>
          <div className="fg">
            <label className="fl" htmlFor="edit-user-cpf">CPF</label>
            <input
              id="edit-user-cpf"
              className="fi"
              type="text"
              inputMode="numeric"
              placeholder="000.000.000-00"
              maxLength={14}
              value={editForm.cpf}
              onChange={(event) => setEditForm((current) => ({
                ...current,
                cpf: formatCpf(event.target.value),
              }))}
            />
          </div>
        </div>
        <div className="g2">
          <div className="fg">
            <label className="fl" htmlFor="edit-user-role">Role *</label>
            <select
              id="edit-user-role"
              className="fs"
              required
              value={editForm.papel}
              onChange={(event) => setEditForm((current) => ({ ...current, papel: event.target.value }))}
            >
              {!assignableRoles.some((role) => role.chave === editForm.papel) && (
                <option value={editForm.papel}>{editing.papel_nome || editForm.papel}</option>
              )}
              {assignableRoles.map((role) => (
                <option key={role.chave} value={role.chave}>{role.nome}</option>
              ))}
            </select>
          </div>
          <div className="fg">
            <label className="fl" htmlFor="edit-user-sector">Setor</label>
            <select
              id="edit-user-sector"
              className="fs"
              value={editForm.departamento_chave}
              onChange={(event) => setEditForm((current) => ({ ...current, departamento_chave: event.target.value }))}
            >
              <option value="">Sem setor</option>
              {deptos.map((department) => (
                <option key={department.chave} value={department.chave}>{department.nome}</option>
              ))}
            </select>
          </div>
        </div>
      </form>
    </Modal>
  );
}
