import { useEffect, useState } from "react";
import { api } from "../api";
import { useToast } from "../components/Toasts";

const EMPTY_FORM = { chave: "", nome: "", descricao: "", permissoes: [] };

export default function Roles() {
  const toast = useToast();
  const [roles, setRoles] = useState([]);
  const [permissions, setPermissions] = useState([]);
  const [form, setForm] = useState(EMPTY_FORM);
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [recursoFiltro, setRecursoFiltro] = useState("");

  useEffect(() => {
    Promise.all([api.get("/roles"), api.get("/roles/permissoes")])
      .then(([roleList, permissionList]) => {
        setRoles(roleList);
        setPermissions(permissionList);
      })
      .catch((e) => toast(e.message, "error"))
      .finally(() => setLoading(false));
  }, [toast]);

  const setField = (field) => (event) => {
    const value = event.target.value;
    setForm((current) => ({ ...current, [field]: value }));
  };

  const togglePermission = (code) => {
    setForm((current) => ({
      ...current,
      permissoes: current.permissoes.includes(code)
        ? current.permissoes.filter((permission) => permission !== code)
        : [...current.permissoes, code],
    }));
  };

  const resources = [...new Set(permissions.map((permission) => permission.codigo.split(".")[0]))].sort();
  const visiblePermissions = permissions.filter((permission) => (
    !recursoFiltro || permission.codigo.startsWith(`${recursoFiltro}.`)
  ));
  const visibleSelected = visiblePermissions.filter((permission) => form.permissoes.includes(permission.codigo));
  const toggleVisiblePermissions = () => {
    const allSelected = visiblePermissions.length > 0 && visibleSelected.length === visiblePermissions.length;
    setForm((current) => ({
      ...current,
      permissoes: allSelected
        ? current.permissoes.filter((code) => !visiblePermissions.some((permission) => permission.codigo === code))
        : [...new Set([...current.permissoes, ...visiblePermissions.map((permission) => permission.codigo)])],
    }));
  };

  async function createRole(event) {
    event.preventDefault();
    setSaving(true);
    try {
      const created = await api.post("/roles", form);
      setRoles((current) => [...current, created].sort((a, b) => a.nome.localeCompare(b.nome)));
      setForm(EMPTY_FORM);
      toast("Role criada.");
    } catch (e) {
      toast(e.message, "error");
    } finally {
      setSaving(false);
    }
  }

  if (loading) return <div className="loading-line">Carregando roles…</div>;

  return (
    <div className="roles-grid">
      <section className="card">
        <div className="card-hd">
          <div>
            <div className="card-title">Roles cadastradas</div>
            <div className="card-sub">{roles.length} papel(is) disponíveis</div>
          </div>
        </div>
        {roles.length === 0 ? (
          <div className="empty"><div className="empty-text">Nenhuma role cadastrada</div></div>
        ) : (
          <div className="role-list">
            {roles.map((role) => (
              <article className="role-item" key={role.chave}>
                <div className="role-item-head">
                  <strong>{role.nome}</strong>
                  {role.sistema && <span className="depto-tag">Sistema</span>}
                </div>
                <code>{role.chave}</code>
                {role.descricao && <p>{role.descricao}</p>}
                <div className="card-sub">{role.permissoes.length} permissões</div>
              </article>
            ))}
          </div>
        )}
      </section>

      <section className="card">
        <div className="card-hd">
          <div>
            <div className="card-title">Criar role</div>
            <div className="card-sub">Disponível somente para os setores de TI e Dev</div>
          </div>
        </div>
        <form className="role-form" onSubmit={createRole}>
          <div className="fg">
            <label className="fl" htmlFor="role-key">Chave *</label>
            <input id="role-key" className="fi" required pattern="[a-z][a-z0-9_-]{1,39}"
                   placeholder="ex.: supervisor" value={form.chave} onChange={setField("chave")} />
          </div>
          <div className="fg">
            <label className="fl" htmlFor="role-name">Nome *</label>
            <input id="role-name" className="fi" required minLength={2} maxLength={80}
                   placeholder="Supervisor" value={form.nome} onChange={setField("nome")} />
          </div>
          <div className="fg">
            <label className="fl" htmlFor="role-description">Descrição</label>
            <textarea id="role-description" className="ft" maxLength={300}
                      value={form.descricao} onChange={setField("descricao")} />
          </div>
          <fieldset className="role-permissions">
            <legend className="fl">Permissões</legend>
            <div className="filters" style={{ marginBottom: 10 }}>
              <label className="fl" htmlFor="permission-resource-filter" style={{ margin: 0 }}>Recurso</label>
              <select id="permission-resource-filter" className="select" value={recursoFiltro}
                      onChange={(event) => setRecursoFiltro(event.target.value)}>
                <option value="">Todos os recursos</option>
                {resources.map((resource) => <option key={resource} value={resource}>{resource}.*</option>)}
              </select>
              <button className="btn btn-ghost btn-sm" type="button" onClick={toggleVisiblePermissions}
                      disabled={visiblePermissions.length === 0}>
                {visiblePermissions.length > 0 && visibleSelected.length === visiblePermissions.length
                  ? "Desmarcar visíveis" : "Selecionar visíveis"}
              </button>
              <span className="card-sub">{visibleSelected.length} de {visiblePermissions.length} visíveis</span>
            </div>
            {visiblePermissions.map((permission) => (
              <label className="role-permission" key={permission.codigo}>
                <input type="checkbox" checked={form.permissoes.includes(permission.codigo)}
                       onChange={() => togglePermission(permission.codigo)} />
                <span>{permission.descricao}<code>{permission.codigo}</code></span>
              </label>
            ))}
          </fieldset>
          <button className="btn btn-primary" type="submit" disabled={saving}>
            {saving ? "Criando…" : "Criar role"}
          </button>
        </form>
      </section>
    </div>
  );
}
