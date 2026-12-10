import { useEffect, useMemo, useRef, useState } from "react";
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
  telefone: "",
  cpf: "",
  senha: "",
  papel: "user",
  departamento_chave: "",
};

const ADMIN_MANAGEABLE = new Set(["user", "operator", "atendente"]);
const ELEVATED_ROLES = new Set(["admin", "master"]);

const ROLE_BADGE_CLASS = {
  master: "b-pur",
  admin: "b-acc",
  operator: "b-grn",
  atendente: "b-grn",
  user: "b-gray",
};

const ROLE_ORDER = { master: 0, admin: 1, operator: 2, atendente: 3, user: 4 };

export default function Usuarios({ deptos, canUpdate, user, onLogout, onUserUpdated }) {
  const toast = useToast();
  const [usuarios, setUsuarios] = useState([]);
  const [roles, setRoles] = useState([]);
  const [creating, setCreating] = useState(false);
  const [form, setForm] = useState(EMPTY_FORM);
  const [editing, setEditing] = useState(null);
  const [editForm, setEditForm] = useState(null);
  const [resetting, setResetting] = useState(null);
  const [newPassword, setNewPassword] = useState("");
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [busca, setBusca] = useState("");
  const [fAtivo, setFAtivo] = useState("ativos");
  const [fRole, setFRole] = useState("");
  const [fDepto, setFDepto] = useState("");
  const [confirmingDeactivation, setConfirmingDeactivation] = useState(null);
  const [approving, setApproving] = useState(null);
  const [approveForm, setApproveForm] = useState({ departamento_chave: "", papel: "user" });
  const [rejecting, setRejecting] = useState(null);
  const editPhotoRef = useRef(null);

  const isMaster = user?.papel === "master" && user?.permissoes?.includes("users:manage_all");
  const assignableRoles = useMemo(
    () => (isMaster ? roles : roles.filter((role) => ADMIN_MANAGEABLE.has(role.chave))),
    [isMaster, roles],
  );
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

  const setField = (field, formatter) => (event) => {
    const raw = event.target.value;
    const value = formatter ? formatter(raw) : raw;
    setForm((current) => ({ ...current, [field]: value }));
  };

  function abrirNovoUsuario() {
    const defaultRole = assignableRoles.some((r) => r.chave === "user")
      ? "user"
      : (assignableRoles[0]?.chave || "user");
    setForm({ ...EMPTY_FORM, papel: defaultRole });
    setCreating(true);
  }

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
      setUsuarios((current) => [...current, created]);
      setCreating(false);
      setForm(EMPTY_FORM);
      toast("Usuário criado com sucesso.");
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

  function startApproving(account) {
    const defaultRole = assignableRoles.some((r) => r.chave === account.papel)
      ? account.papel
      : (assignableRoles[0]?.chave || "user");
    setApproving(account);
    setApproveForm({
      departamento_chave: account.departamento_chave || "",
      papel: defaultRole,
    });
  }

  async function confirmApprove(event) {
    event.preventDefault();
    if (!approveForm.departamento_chave) {
      toast("Selecione um setor para aprovar o cadastro.", "error");
      return;
    }
    setSaving(true);
    try {
      const updated = await api.post(`/usuarios/${approving.id}/aprovar`, {
        departamento_chave: approveForm.departamento_chave,
        papel: approveForm.papel || undefined,
      });
      setUsuarios((current) => current.map((item) => item.id === updated.id ? updated : item));
      setApproving(null);
      toast(`Cadastro de ${updated.nome} aprovado.`);
    } catch (e) {
      toast(e.message, "error");
    } finally {
      setSaving(false);
    }
  }

  async function confirmReject(account) {
    setSaving(true);
    try {
      await api.del(`/usuarios/${account.id}`);
      setUsuarios((current) => current.filter((item) => item.id !== account.id));
      setRejecting(null);
      toast(`Solicitação de ${account.nome} rejeitada e removida.`);
    } catch (e) {
      toast(e.message, "error");
    } finally {
      setSaving(false);
    }
  }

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

  const stats = useMemo(() => {
    const pendentes = usuarios.filter((a) => a.pendente_aprovacao).length;
    const ativos = usuarios.filter((a) => a.ativo).length;
    const inativos = usuarios.filter((a) => !a.ativo && !a.pendente_aprovacao).length;
    const semSetor = usuarios.filter((a) => a.ativo && !a.departamento_chave).length;
    return { total: usuarios.length, pendentes, ativos, inativos, semSetor };
  }, [usuarios]);

  const usuariosFiltrados = useMemo(() => {
    const query = busca.trim().toLocaleLowerCase();
    const queryDigits = onlyDigits(busca);
    return usuarios
      .filter((account) => {
        if (fAtivo === "pendentes" && !account.pendente_aprovacao) return false;
        if (fAtivo === "ativos" && !account.ativo) return false;
        if (fAtivo === "inativos" && (account.ativo || account.pendente_aprovacao)) return false;
        if (fRole && account.papel !== fRole) return false;
        if (fDepto === "__none__" && account.departamento_chave) return false;
        if (fDepto && fDepto !== "__none__" && account.departamento_chave !== fDepto) return false;
        if (!query) return true;
        const matchesText = [
          account.nome,
          account.email,
          account.telefone || "",
          account.cpf || "",
          account.papel_nome || account.papel,
          account.departamento_chave || "",
          account.departamento_nome || "",
          deptos.find((d) => d.chave === account.departamento_chave)?.nome || "",
        ].some((value) => value.toLocaleLowerCase().includes(query));
        const matchesDigits = queryDigits && [account.telefone || "", account.cpf || ""]
          .some((value) => value.includes(queryDigits));
        return matchesText || matchesDigits;
      })
      .sort((a, b) => {
        if (a.pendente_aprovacao !== b.pendente_aprovacao) return a.pendente_aprovacao ? -1 : 1;
        if (a.ativo !== b.ativo) return a.ativo ? -1 : 1;
        const ra = ROLE_ORDER[a.papel] ?? 99;
        const rb = ROLE_ORDER[b.papel] ?? 99;
        if (ra !== rb) return ra - rb;
        return a.nome.localeCompare(b.nome);
      });
  }, [usuarios, busca, fAtivo, fRole, fDepto, deptos]);

  if (loading) return <div className="loading-line">Carregando usuários…</div>;

  const hasActiveFilters = Boolean(busca.trim() || fRole || fDepto || fAtivo !== "ativos");

  return (
    <div style={{ display: "grid", gap: 16 }}>
      <div className="stats-grid" style={{ marginBottom: 0 }}>
        <div className="stat-card">
          <div className="stat-acc" style={{ background: "var(--acc)" }} />
          <div className="stat-lbl">Total de contas</div>
          <div className="stat-val" style={{ color: "var(--acc)" }}>{stats.total}</div>
          <div className="stat-sub">cadastradas no sistema</div>
        </div>
        <div className="stat-card">
          <div className="stat-acc" style={{ background: "var(--grn)" }} />
          <div className="stat-lbl">Ativos</div>
          <div className="stat-val" style={{ color: "var(--grn)" }}>{stats.ativos}</div>
          <div className="stat-sub">com acesso liberado</div>
        </div>
        <div className="stat-card">
          <div className="stat-acc" style={{ background: "var(--t3)" }} />
          <div className="stat-lbl">Inativos</div>
          <div className="stat-val" style={{ color: "var(--t2)" }}>{stats.inativos}</div>
          <div className="stat-sub">contas desativadas</div>
        </div>
        <div
          className="stat-card"
          role="button"
          tabIndex={0}
          style={{ cursor: "pointer" }}
          onClick={() => setFAtivo("pendentes")}
          onKeyDown={(e) => { if (e.key === "Enter" || e.key === " ") setFAtivo("pendentes"); }}
        >
          <div className="stat-acc" style={{ background: "var(--amb)" }} />
          <div className="stat-lbl">Pendentes</div>
          <div className="stat-val" style={{ color: "var(--amb)" }}>{stats.pendentes}</div>
          <div className="stat-sub">aguardando aprovação e setor</div>
        </div>
      </div>

      <section className="card">
        <div className="card-hd">
          <div>
            <div className="card-title">Usuários</div>
            <div className="card-sub">
              Exibindo {usuariosFiltrados.length} de {usuarios.length} conta(s)
            </div>
          </div>
          {canUpdate && (
            <button
              type="button"
              className="btn btn-primary btn-sm"
              onClick={abrirNovoUsuario}
              disabled={assignableRoles.length === 0}
            >
              + Novo usuário
            </button>
          )}
        </div>

        <div className="protocol-toolbar">
          <div className="protocol-toolbar-row">
            <div className="segmented-pills" role="group" aria-label="Filtrar por situação da conta">
              {[
                { key: "ativos", label: `Ativos (${stats.ativos})` },
                { key: "pendentes", label: `Pendentes (${stats.pendentes})` },
                { key: "inativos", label: `Inativos (${stats.inativos})` },
                { key: "todos", label: `Todos (${stats.total})` },
              ].map((opt) => (
                <button
                  key={opt.key}
                  type="button"
                  className={`segmented-pill ${fAtivo === opt.key ? "active" : ""}`}
                  onClick={() => setFAtivo(opt.key)}
                >
                  {opt.label}
                </button>
              ))}
            </div>
            {hasActiveFilters && (
              <button
                type="button"
                className="btn btn-ghost btn-sm"
                onClick={() => {
                  setBusca("");
                  setFRole("");
                  setFDepto("");
                  setFAtivo("ativos");
                }}
              >
                Limpar filtros
              </button>
            )}
          </div>

          <div className="protocol-toolbar-row">
            <input
              className="input protocol-search"
              type="search"
              aria-label="Buscar usuários por nome, e-mail, CPF, telefone ou setor"
              placeholder="Buscar nome, e-mail, telefone, CPF ou setor…"
              value={busca}
              onChange={(event) => setBusca(event.target.value)}
            />
            <select
              className="select"
              aria-label="Filtrar por role"
              value={fRole}
              onChange={(event) => setFRole(event.target.value)}
            >
              <option value="">Todas as roles</option>
              {roles.map((role) => (
                <option key={role.chave} value={role.chave}>{role.nome}</option>
              ))}
            </select>
            <select
              className="select"
              aria-label="Filtrar por setor"
              value={fDepto}
              onChange={(event) => setFDepto(event.target.value)}
            >
              <option value="">Todos os setores</option>
              <option value="__none__">Sem setor</option>
              {deptos.map((d) => (
                <option key={d.chave} value={d.chave}>{d.nome}</option>
              ))}
            </select>
          </div>
        </div>

        {usuariosFiltrados.length === 0 ? (
          <div className="empty">
            <div className="empty-icon">👥</div>
            <div className="empty-text">Nenhum usuário corresponde aos filtros selecionados.</div>
          </div>
        ) : (
          <table>
            <thead>
              <tr>
                <th>Usuário</th>
                <th>Role</th>
                <th>Setor</th>
                <th>Presença / Conta</th>
                <th style={{ width: 220 }}></th>
              </tr>
            </thead>
            <tbody>
              {usuariosFiltrados.map((account) => {
                const contactParts = [
                  account.telefone ? formatPhone(account.telefone) : null,
                  account.cpf ? `CPF ${formatCpf(account.cpf)}` : null,
                ].filter(Boolean);
                const deptoObj = account.departamento_chave
                  ? deptos.find((d) => d.chave === account.departamento_chave)
                  : null;
                const setorNome = account.departamento_nome || deptoObj?.nome || account.departamento_chave;
                const setorIcone = account.departamento_icone || deptoObj?.icone || "";
                const touchable = canTouchAccount(account);

                return (
                  <tr key={account.id} style={{ opacity: account.ativo ? 1 : 0.65 }}>
                    <td>
                      <div className="user-table-cell">
                        <UserAvatar user={account} size={36} showStatus />
                        <div style={{ minWidth: 0 }}>
                          <div className="cell-primary">
                            <strong style={{ color: "var(--t)" }}>{account.nome}</strong>
                            {account.id === user?.id && <span className="trigger-pill">Você</span>}
                          </div>
                          <div className="cell-sub">{account.email}</div>
                          {contactParts.length > 0 && (
                            <div className="cell-sub">{contactParts.join(" · ")}</div>
                          )}
                        </div>
                      </div>
                    </td>
                    <td>
                      <span className={`badge ${ROLE_BADGE_CLASS[account.papel] || "b-gray"}`}>
                        <span className="bd" />
                        {account.papel_nome || account.papel}
                      </span>
                    </td>
                    <td>
                      {setorNome ? (
                        <span className="depto-tag">
                          {setorIcone ? `${setorIcone} ` : ""}{setorNome}
                        </span>
                      ) : (
                        <span className="cell-sub">Sem setor</span>
                      )}
                    </td>
                    <td>
                      <div style={{ display: "flex", flexDirection: "column", gap: 4, alignItems: "flex-start" }}>
                        {account.pendente_aprovacao ? (
                          <span className="badge b-amb">
                            <span className="bd" />
                            Pendente de aprovação
                          </span>
                        ) : (
                          <>
                            <PresenceBadge status={account.status_presenca} />
                            <span
                              className="cell-sub"
                              style={{ color: account.ativo ? "var(--grn)" : "var(--red)", marginTop: 0 }}
                            >
                              {account.ativo ? "Conta ativa" : "Conta inativa"}
                            </span>
                          </>
                        )}
                      </div>
                    </td>
                    <td>
                      {canUpdate && touchable ? (
                        <div className="row-actions">
                          {account.pendente_aprovacao ? (
                            <>
                              <button
                                type="button"
                                className="btn btn-primary btn-sm"
                                onClick={() => startApproving(account)}
                                disabled={saving}
                              >
                                Aprovar
                              </button>
                              <button
                                type="button"
                                className="btn btn-danger btn-sm"
                                onClick={() => setRejecting(account)}
                                disabled={saving}
                              >
                                Rejeitar
                              </button>
                            </>
                          ) : (
                            <>
                              <button
                                type="button"
                                className="btn btn-ghost btn-sm"
                                onClick={() => startEditing(account)}
                              >
                                Editar
                              </button>
                              <button
                                type="button"
                                className="btn btn-ghost btn-sm"
                                onClick={() => {
                                  setResetting(account);
                                  setNewPassword("");
                                }}
                              >
                                Senha
                              </button>
                              {account.id !== user?.id && (
                                <button
                                  type="button"
                                  className={account.ativo ? "btn btn-danger btn-sm" : "btn btn-ghost btn-sm"}
                                  onClick={() => toggleActive(account)}
                                  disabled={saving}
                                >
                                  {account.ativo ? "Desativar" : "Reativar"}
                                </button>
                              )}
                            </>
                          )}
                        </div>
                      ) : canUpdate ? (
                        <div className="row-actions">
                          <span className="trigger-pill" title="Gerenciamento exclusivo de MASTER">
                            Protegido (MASTER)
                          </span>
                        </div>
                      ) : null}
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        )}
      </section>

      {creating && (
        <Modal
          title="Cadastrar novo usuário"
          onClose={() => setCreating(false)}
          footer={<>
            <button className="btn btn-ghost btn-sm" onClick={() => setCreating(false)} disabled={saving}>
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
      )}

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
          <form id="reset-user-form" className="role-form" style={{ padding: 0 }} onSubmit={resetPassword}>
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

      {approving && (
        <Modal
          title={`Aprovar cadastro: ${approving.nome}`}
          onClose={() => setApproving(null)}
          footer={<>
            <button className="btn btn-ghost btn-sm" onClick={() => setApproving(null)} disabled={saving}>
              Cancelar
            </button>
            <button
              className="btn btn-primary btn-sm"
              type="submit"
              form="approve-user-form"
              disabled={saving || !approveForm.departamento_chave}
            >
              {saving ? "Aprovando…" : "Aprovar e liberar acesso"}
            </button>
          </>}
        >
          <form id="approve-user-form" className="role-form" style={{ padding: 0 }} onSubmit={confirmApprove}>
            <div className="card-sub" style={{ marginBottom: 12 }}>
              <strong>{approving.nome}</strong> ({approving.email})
              {approving.cpf ? ` · CPF ${formatCpf(approving.cpf)}` : ""}
            </div>
            <div className="g2">
              <div className="fg">
                <label className="fl" htmlFor="approve-user-sector">Setor *</label>
                <select
                  id="approve-user-sector"
                  className="fs"
                  required
                  value={approveForm.departamento_chave}
                  onChange={(event) => setApproveForm((cur) => ({ ...cur, departamento_chave: event.target.value }))}
                  autoFocus
                >
                  <option value="">Selecione o setor…</option>
                  {deptos.map((department) => (
                    <option key={department.chave} value={department.chave}>
                      {department.icone ? `${department.icone} ` : ""}{department.nome}
                    </option>
                  ))}
                </select>
              </div>
              <div className="fg">
                <label className="fl" htmlFor="approve-user-role">Role *</label>
                <select
                  id="approve-user-role"
                  className="fs"
                  required
                  value={approveForm.papel}
                  onChange={(event) => setApproveForm((cur) => ({ ...cur, papel: event.target.value }))}
                >
                  {assignableRoles.map((role) => (
                    <option key={role.chave} value={role.chave}>{role.nome}</option>
                  ))}
                </select>
              </div>
            </div>
            <div className="form-hint">
              Ao aprovar, a conta será ativada imediatamente e o usuário poderá entrar com a senha cadastrada.
            </div>
          </form>
        </Modal>
      )}

      {rejecting && (
        <Modal
          title="Rejeitar solicitação de cadastro"
          onClose={() => setRejecting(null)}
          footer={<>
            <button className="btn btn-ghost btn-sm" onClick={() => setRejecting(null)} disabled={saving}>
              Cancelar
            </button>
            <button
              className="btn btn-danger btn-sm"
              onClick={() => confirmReject(rejecting)}
              disabled={saving}
            >
              {saving ? "Removendo…" : "Rejeitar e excluir"}
            </button>
          </>}
        >
          <p>
            Deseja rejeitar e remover a solicitação de cadastro de <strong>{rejecting.nome}</strong> ({rejecting.email})?
          </p>
        </Modal>
      )}

      {confirmingDeactivation && (
        <Modal
          title="Desativar usuário"
          onClose={() => setConfirmingDeactivation(null)}
          footer={<>
            <button className="btn btn-ghost btn-sm" onClick={() => setConfirmingDeactivation(null)} disabled={saving}>Cancelar</button>
            <button className="btn btn-danger btn-sm" onClick={() => updateActive(confirmingDeactivation, false)} disabled={saving}>
              {saving ? "Desativando…" : "Desativar usuário"}
            </button>
          </>}
        >
          <p>Tem certeza de que deseja desativar a conta de <strong>{confirmingDeactivation.nome}</strong>?</p>
        </Modal>
      )}
    </div>
  );
}
