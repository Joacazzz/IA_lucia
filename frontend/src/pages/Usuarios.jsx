import { useEffect, useMemo, useState } from "react";
import { api } from "../services/api";
import { useToast } from "../components/ui/Toasts";
import { onlyDigits } from "../utils/format";
import UsersTable from "../components/usuarios/UsersTable";
import { CreateUserModal, EditUserModal } from "../components/usuarios/UserFormModal";
import ResetPasswordModal from "../components/usuarios/ResetPasswordModal";
import { ApproveUserModal, DeactivateUserModal, RejectUserModal } from "../components/usuarios/UserActionModals";

const ADMIN_MANAGEABLE = new Set(["user", "operator", "atendente"]);
const ELEVATED_ROLES = new Set(["admin", "master"]);
const ROLE_ORDER = { master: 0, admin: 1, operator: 2, atendente: 3, user: 4 };

export default function Usuarios({ deptos, canUpdate, user, onLogout, onUserUpdated }) {
  const toast = useToast();
  const [usuarios, setUsuarios] = useState([]);
  const [roles, setRoles] = useState([]);
  const [creating, setCreating] = useState(false);
  const [editing, setEditing] = useState(null);
  const [resetting, setResetting] = useState(null);
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [busca, setBusca] = useState("");
  const [fAtivo, setFAtivo] = useState("ativos");
  const [fRole, setFRole] = useState("");
  const [fDepto, setFDepto] = useState("");
  const [confirmingDeactivation, setConfirmingDeactivation] = useState(null);
  const [approving, setApproving] = useState(null);
  const [rejecting, setRejecting] = useState(null);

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

  async function toggleActive(account) {
    const active = !account.ativo;
    if (!active) {
      setConfirmingDeactivation(account);
      return;
    }
    setSaving(true);
    try {
      const updated = await api.patch(`/usuarios/${account.id}`, { ativo: true });
      setUsuarios((current) => current.map((item) => (item.id === updated.id ? updated : item)));
      toast("Usuário reativado.");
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
  const replaceUser = (updated) => {
    setUsuarios((current) => current.map((item) => (item.id === updated.id ? updated : item)));
  };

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
              onClick={() => setCreating(true)}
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

        <UsersTable
          usuarios={usuariosFiltrados}
          deptos={deptos}
          currentUserId={user?.id}
          canUpdate={canUpdate}
          saving={saving}
          canTouchAccount={canTouchAccount}
          onStartApproving={setApproving}
          onReject={setRejecting}
          onStartEditing={setEditing}
          onResetPassword={setResetting}
          onToggleActive={toggleActive}
        />
      </section>

      {creating && (
        <CreateUserModal
          assignableRoles={assignableRoles}
          deptos={deptos}
          isMaster={isMaster}
          onClose={() => setCreating(false)}
          onCreated={(created) => setUsuarios((current) => [...current, created])}
        />
      )}

      {editing && (
        <EditUserModal
          editing={editing}
          assignableRoles={assignableRoles}
          deptos={deptos}
          currentUserId={user?.id}
          onClose={() => setEditing(null)}
          onUpdated={replaceUser}
          onUserUpdated={onUserUpdated}
          onLogout={onLogout}
        />
      )}

      {resetting && (
        <ResetPasswordModal
          resetting={resetting}
          currentUserId={user?.id}
          onClose={() => setResetting(null)}
          onLogout={onLogout}
        />
      )}

      {approving && (
        <ApproveUserModal
          approving={approving}
          assignableRoles={assignableRoles}
          deptos={deptos}
          onClose={() => setApproving(null)}
          onApproved={replaceUser}
        />
      )}

      {rejecting && (
        <RejectUserModal
          rejecting={rejecting}
          onClose={() => setRejecting(null)}
          onRejected={(id) => setUsuarios((current) => current.filter((item) => item.id !== id))}
        />
      )}

      {confirmingDeactivation && (
        <DeactivateUserModal
          account={confirmingDeactivation}
          onClose={() => setConfirmingDeactivation(null)}
          onDeactivated={replaceUser}
        />
      )}
    </div>
  );
}
