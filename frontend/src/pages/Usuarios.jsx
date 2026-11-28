import { useEffect, useState } from "react";
import { api } from "../api";
import { useToast } from "../components/Toasts";

const EMPTY_FORM = {
  nome: "",
  email: "",
  senha: "",
  papel: "atendente",
  departamento_chave: "",
};

export default function Usuarios({ deptos }) {
  const toast = useToast();
  const [usuarios, setUsuarios] = useState([]);
  const [roles, setRoles] = useState([]);
  const [form, setForm] = useState(EMPTY_FORM);
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);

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

  if (loading) return <div className="loading-line">Carregando usuários…</div>;

  return (
    <div className="roles-grid">
      <section className="card">
        <div className="card-hd">
          <div>
            <div className="card-title">Usuários</div>
            <div className="card-sub">{usuarios.length} usuário(s) ativo(s)</div>
          </div>
        </div>
        {usuarios.length === 0 ? (
          <div className="empty"><div className="empty-text">Nenhum usuário cadastrado</div></div>
        ) : (
          <div className="role-list">
            {usuarios.map((usuario) => (
              <article className="role-item" key={usuario.id}>
                <div className="role-item-head"><strong>{usuario.nome}</strong></div>
                <p>{usuario.email}</p>
                <div className="card-sub">
                  {usuario.papel_nome || usuario.papel}
                  {usuario.departamento_chave ? ` · ${usuario.departamento_chave}` : ""}
                </div>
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
              {roles.map((role) => <option key={role.chave} value={role.chave}>{role.nome}</option>)}
            </select>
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
    </div>
  );
}
