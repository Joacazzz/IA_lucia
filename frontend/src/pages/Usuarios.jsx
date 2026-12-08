import { useEffect, useRef, useState } from "react";
import { api } from "../api";
import Modal from "../components/Modal";
import { useToast } from "../components/Toasts";
import {
  PRESENCE_STATUSES,
  PresenceBadge,
  UserAvatar,
  formatCpf,
  formatPhone,
  onlyDigits,
  resizeImageToDataUrl,
} from "../utils";

const EMPTY_FORM = {
  nome: "",
  email: "",
  senha: "",
  papel: "user",
  departamento_chave: "",
};

const ADMIN_MANAGEABLE = new Set(["user", "operator", "atendente"]);
const ELEVATED_ROLES = new Set(["admin", "master"]);

export default function Usuarios({ deptos, canUpdate, user, onLogout, onUserUpdated }) {
  const toast = useToast();
  const [usuarios, setUsuarios] = useState([]);
  const [roles, setRoles] = useState([]);
  const [form, setForm] = useState(EMPTY_FORM);
  const [editing, setEditing] = useState(null);
  const [editForm, setEditForm] = useState(null);
  const [resetting, setResetting] = useState(null);
  const [newPassword, setNewPassword] = useState("");
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [busca, setBusca] = useState("");
  const [confirmingDeactivation, setConfirmingDeactivation] = useState(null);
  const editPhotoRef = useRef(null);

  const isMaster = user?.papel === "master" && user?.permissoes?.includes("users:manage_all");
  const assignableRoles = isMaster
    ? roles
    : roles.filter((role) => ADMIN_MANAGEABLE.has(role.chave));
  const canTouchAccount = (account) => isMaster || !ELEVATED_ROLES.has(account.papel);

  useEffect(() => {
    Promise.all([api.get("/usuarios"), api.get("/roles")])
      .then(([userList, roleList]) => {
        setUsuarios(userList);
        setRoles(roleList);
      })
      .catch((e) => toast(e.message, "error"))
      .finally(() => setLoading(false));
  }, [toast]);

  const setField = (field) => (event) => {
    const value = event.target.value;
    setForm((current) => ({ ...current, [field]: value }));
  };

  async function createUser(event) {
    event.preventDefault();
    setSaving(true);
    try {
      const created = await api.post("/usuarios", form);
      setUsuarios((current) => [...current, created].sort((a, b) => a.nome.localeCompare(b.nome)));
      setForm(EMPTY_FORM);
      toast("Usuário criado.");
    } catch (e) {
      toast(e.message, "error");
    } finally {
      setSaving(false);
    }
  }

  function startEditing(account) {
    setEditing(account);
    setEditForm({
      nome: account.nome,
      email: account.email,
      telefone: account.telefone ? formatPhone(account.telefone) : "",
      cpf: account.cpf ? formatCpf(account.cpf) : "",
      foto_perfil: account.foto_perfil || null,
      status_presenca: account.status_presenca || "disponivel",
      papel: account.papel,
      departamento_chave: account.departamento_chave || "",
    });
  }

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
      setUsuarios((current) => current.map((account) => account.id === updated.id ? updated : account));
      toast("Usuário atualizado.");
      const accountChanged = editing.id === user?.id;
      const accessChanged = payload.email.trim().toLowerCase() !== editing.email
        || payload.papel !== editing.papel
        || payload.departamento_chave !== (editing.departamento_chave || null);
      setEditing(null);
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

  async function toggleActive(account) {
    const active = !account.ativo;
    if (!active) {
      setConfirmingDeactivation(account);
      return;
    }
    await updateActive(account, active);
  }

  async function updateActive(account, active) {
    setSaving(true);
    try {
      const updated = await api.patch(`/usuarios/${account.id}`, { ativo: active });
      setUsuarios((current) => current.map((item) => item.id === updated.id ? updated : item));
      setConfirmingDeactivation(null);
      toast(active ? "Usuário reativado." : "Usuário desativado.");
    } catch (e) {
      toast(e.message, "error");
    } finally {
      setSaving(false);
    }
  }

  const query = busca.trim().toLocaleLowerCase();
  const queryDigits = onlyDigits(busca);
  const usuariosFiltrados = usuarios.filter((account) => (
    !query || [
      account.nome,
      account.email,
      account.telefone || "",
      account.cpf || "",
      account.departamento_chave || "",
      deptos.find((department) => department.chave === account.departamento_chave)?.nome || "",
    ]
      .some((value) => value.toLocaleLowerCase().includes(query))
      || (queryDigits && [account.telefone || "", account.cpf || ""].some((value) => value.includes(queryDigits)))
  ));

  async function resetPassword(event) {
    event.preventDefault();
    setSaving(true);
    try {
      await api.post(`/usuarios/${resetting.id}/reset-senha`, { senha_nova: newPassword });
      toast("Senha redefinida. O usuário precisará entrar novamente.");
      const resetOwnAccount = resetting.id === user?.id;
      setResetting(null);
      setNewPassword("");
      if (resetOwnAccount) onLogout();
    } catch (e) {
      toast(e.message, "error");
    } finally {
      setSaving(false);
    }
  }

  if (loading) return <div className="loading-line">Carregando usuários…</div>;

  return (
    <div className="roles-grid">
      <section className="card">
        <div className="card-hd">
          <div>
            <div className="card-title">Usuários</div>
            <div className="card-sub">
              {usuarios.filter((account) => account.ativo).length} ativo(s) · {usuarios.length} conta(s)
            </div>
          </div>
        </div>
        <div className="filters" style={{ padding: "0 16px" }}>
          <input className="input" type="search" aria-label="Buscar usuários por nome, e-mail ou setor"
                 placeholder="Buscar nome, e-mail ou setor..." value={busca}
                 onChange={(event) => setBusca(event.target.value)} />
        </div>
        {usuarios.length === 0 ? (
          <div className="empty"><div className="empty-text">Nenhum usuário cadastrado</div></div>
        ) : (
          usuariosFiltrados.length === 0 ? (
            <div className="empty"><div className="empty-text">Nenhum usuário corresponde à busca</div></div>
          ) : <div className="role-list">
            {usuariosFiltrados.map((account) => (
              <article className="role-item" key={account.id}>
                <div className="role-item-head">
                  <div style={{ display: "flex", alignItems: "center", gap: 10, minWidth: 0 }}>
                    <UserAvatar user={account} size={34} showStatus />
                    <div style={{ minWidth: 0 }}>
                      <strong>{account.nome}</strong>
                      <div style={{ marginTop: 2 }}>
                        <PresenceBadge status={account.status_presenca} />
                      </div>
                    </div>
                  </div>
                  <span style={{ color: account.ativo ? "var(--grn)" : "var(--t3)" }}>
                    {account.ativo ? "Ativo" : "Inativo"}
                  </span>
                </div>
                <p>{account.email}</p>
                {(account.telefone || account.cpf) && (
                  <div className="card-sub" style={{ marginBottom: 4 }}>
                    {[
                      account.telefone ? formatPhone(account.telefone) : null,
                      account.cpf ? `CPF ${formatCpf(account.cpf)}` : null,
                    ].filter(Boolean).join(" · ")}
                  </div>
                )}
                <div className="card-sub" style={{ display: "flex", gap: 6, flexWrap: "wrap", alignItems: "center" }}>
                  <span className="role-tag role-atend">{account.papel_nome || account.papel}</span>
                  <span className="depto-tag">
                    {account.departamento_nome
                      ? `${account.departamento_icone ? `${account.departamento_icone} ` : ""}${account.departamento_nome}`
                      : (account.departamento_chave || "Sem setor")}
                  </span>
                </div>
                {canUpdate && canTouchAccount(account) ? (
                  <div className="filters" style={{ marginTop: 10 }}>
                    <button className="btn btn-ghost btn-sm" onClick={() => startEditing(account)}>Editar</button>
                    <button className="btn btn-ghost btn-sm" onClick={() => {
                      setResetting(account);
                      setNewPassword("");
                    }}>Redefinir senha</button>
                    {account.id !== user?.id && (
                      <button
                        className={account.ativo ? "btn btn-danger btn-sm" : "btn btn-ghost btn-sm"}
                        onClick={() => toggleActive(account)}
                        disabled={saving}
                      >
                        {account.ativo ? "Desativar" : "Reativar"}
                      </button>
                    )}
                  </div>
                ) : canUpdate && (
                  <div className="card-sub" style={{ marginTop: 8 }}>
                    Conta protegida · gerenciamento exclusivo de MASTER
                  </div>
                )}
              </article>
            ))}
          </div>
        )}
      </section>

      <section className="card">
        <div className="card-hd">
          <div>
            <div className="card-title">Cadastrar usuário</div>
            <div className="card-sub">A role e o setor determinam o acesso</div>
          </div>
        </div>
        <form className="role-form" onSubmit={createUser}>
          <div className="fg">
            <label className="fl" htmlFor="user-name">Nome *</label>
            <input id="user-name" className="fi" required value={form.nome} onChange={setField("nome")} />
          </div>
          <div className="fg">
            <label className="fl" htmlFor="user-email">E-mail *</label>
            <input id="user-email" className="fi" type="email" required value={form.email} onChange={setField("email")} />
          </div>
          <div className="fg">
            <label className="fl" htmlFor="user-password">Senha inicial *</label>
            <input id="user-password" className="fi" type="password" minLength={8} maxLength={72}
                   required value={form.senha} onChange={setField("senha")} />
          </div>
          <div className="fg">
            <label className="fl" htmlFor="user-role">Role *</label>
            <select id="user-role" className="fs" required value={form.papel} onChange={setField("papel")}>
              {assignableRoles.map((role) => <option key={role.chave} value={role.chave}>{role.nome}</option>)}
            </select>
            {!isMaster && (
              <div className="form-hint">Como ADMIN, você pode criar contas USER e OPERATOR.</div>
            )}
          </div>
          <div className="fg">
            <label className="fl" htmlFor="user-sector">Setor</label>
            <select id="user-sector" className="fs" value={form.departamento_chave}
                    onChange={setField("departamento_chave")}>
              <option value="">Sem setor</option>
              {deptos.map((department) => (
                <option key={department.chave} value={department.chave}>{department.nome}</option>
              ))}
            </select>
          </div>
          <button className="btn btn-primary" type="submit" disabled={saving || roles.length === 0}>
            {saving ? "Cadastrando…" : "Cadastrar usuário"}
          </button>
        </form>
      </section>
      {editing && editForm && (
        <Modal
          title={`Editar usuário: ${editing.nome}`}
          onClose={() => setEditing(null)}
          footer={<>
            <button className="btn btn-ghost btn-sm" onClick={() => setEditing(null)}>Cancelar</button>
            <button className="btn btn-primary btn-sm" type="submit" form="edit-user-form" disabled={saving}>
              {saving ? "Salvando…" : "Salvar alterações"}
            </button>
          </>}
        >
          <form id="edit-user-form" className="role-form" onSubmit={saveUser}>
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
            <div className="fg">
              <label className="fl" htmlFor="edit-user-name">Nome *</label>
              <input id="edit-user-name" className="fi" required value={editForm.nome}
                     onChange={(event) => setEditForm((current) => ({ ...current, nome: event.target.value }))} />
            </div>
            <div className="fg">
              <label className="fl" htmlFor="edit-user-email">E-mail *</label>
              <input id="edit-user-email" className="fi" type="email" required value={editForm.email}
                     onChange={(event) => setEditForm((current) => ({ ...current, email: event.target.value }))} />
            </div>
            <div className="g2">
              <div className="fg">
                <label className="fl" htmlFor="edit-user-phone">Telefone</label>
                <input id="edit-user-phone" className="fi" type="tel" inputMode="numeric"
                       placeholder="(11) 99999-9999" maxLength={15} value={editForm.telefone}
                       onChange={(event) => setEditForm((current) => ({
                         ...current,
                         telefone: formatPhone(event.target.value),
                       }))} />
              </div>
              <div className="fg">
                <label className="fl" htmlFor="edit-user-cpf">CPF</label>
                <input id="edit-user-cpf" className="fi" type="text" inputMode="numeric"
                       placeholder="000.000.000-00" maxLength={14} value={editForm.cpf}
                       onChange={(event) => setEditForm((current) => ({
                         ...current,
                         cpf: formatCpf(event.target.value),
                       }))} />
              </div>
            </div>
            <div className="fg">
              <label className="fl" htmlFor="edit-user-role">Role *</label>
              <select id="edit-user-role" className="fs" required value={editForm.papel}
                      onChange={(event) => setEditForm((current) => ({ ...current, papel: event.target.value }))}>
                {!assignableRoles.some((role) => role.chave === editForm.papel) && (
                  <option value={editForm.papel}>{editing.papel_nome || editForm.papel}</option>
                )}
                {assignableRoles.map((role) => <option key={role.chave} value={role.chave}>{role.nome}</option>)}
              </select>
            </div>
            <div className="fg">
              <label className="fl" htmlFor="edit-user-sector">Setor</label>
              <select id="edit-user-sector" className="fs" value={editForm.departamento_chave}
                      onChange={(event) => setEditForm((current) => ({ ...current, departamento_chave: event.target.value }))}>
                <option value="">Sem setor</option>
                {deptos.map((department) => (
                  <option key={department.chave} value={department.chave}>{department.nome}</option>
                ))}
              </select>
            </div>
          </form>
        </Modal>
      )}
      {resetting && (
        <Modal
          title={`Redefinir senha: ${resetting.nome}`}
          onClose={() => setResetting(null)}
          footer={<>
            <button className="btn btn-ghost btn-sm" onClick={() => setResetting(null)}>Cancelar</button>
            <button className="btn btn-primary btn-sm" type="submit" form="reset-user-form" disabled={saving || newPassword.length < 8}>
              {saving ? "Salvando…" : "Redefinir senha"}
            </button>
          </>}
        >
          <form id="reset-user-form" className="role-form" onSubmit={resetPassword}>
            <div className="fg">
              <label className="fl" htmlFor="reset-user-password">Nova senha *</label>
              <input
                id="reset-user-password"
                className="fi"
                type="password"
                autoComplete="new-password"
                minLength={8}
                maxLength={72}
                required
                value={newPassword}
                onChange={(event) => setNewPassword(event.target.value)}
              />
            </div>
            <div className="card-sub">As sessões existentes serão encerradas.</div>
          </form>
        </Modal>
      )}
      {confirmingDeactivation && (
        <Modal
          title="Desativar usuário"
          onClose={() => setConfirmingDeactivation(null)}
          footer={<>
            <button className="btn btn-ghost btn-sm" onClick={() => setConfirmingDeactivation(null)} disabled={saving}>Cancelar</button>
            <button className="btn btn-danger btn-sm" onClick={() => updateActive(confirmingDeactivation, false)} disabled={saving}>
              {saving ? "Desativando..." : "Desativar usuário"}
            </button>
          </>}
        >
          <p>Tem certeza de que deseja desativar a conta de <strong>{confirmingDeactivation.nome}</strong>?</p>
        </Modal>
      )}
    </div>
  );
}
