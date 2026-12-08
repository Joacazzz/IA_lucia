import { useEffect, useMemo, useState } from "react";
import { api } from "../api";
import Modal from "../components/Modal";
import { useToast } from "../components/Toasts";

const EMPTY_FORM = { chave: "", nome: "", descricao: "", permissoes: [] };

const ROLE_VISUALS = {
  master: { tone: "violet", icon: "👑" },
  admin: { tone: "sky", icon: "🛡️" },
  operator: { tone: "emerald", icon: "⚡" },
  atendente: { tone: "teal", icon: "🎧" },
  user: { tone: "amber", icon: "👤" },
};

const FALLBACK_TONES = ["coral", "teal", "violet", "sky", "amber", "emerald"];

export default function Roles({ canCreate = true }) {
  const toast = useToast();
  const [roles, setRoles] = useState([]);
  const [permissions, setPermissions] = useState([]);
  const [creating, setCreating] = useState(false);
  const [form, setForm] = useState(EMPTY_FORM);
  const [expanded, setExpanded] = useState({});
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [recursoFiltro, setRecursoFiltro] = useState("");
  const [busca, setBusca] = useState("");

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

  const resources = useMemo(
    () => [...new Set(permissions.map((p) => p.codigo.split(/[.:]/)[0]))].sort(),
    [permissions],
  );

  const visiblePermissions = useMemo(
    () => permissions.filter((p) => !recursoFiltro || p.codigo.startsWith(`${recursoFiltro}.`) || p.codigo.startsWith(`${recursoFiltro}:`)),
    [permissions, recursoFiltro],
  );

  const visibleSelected = visiblePermissions.filter((p) => form.permissoes.includes(p.codigo));

  const toggleVisiblePermissions = () => {
    const allSelected = visiblePermissions.length > 0 && visibleSelected.length === visiblePermissions.length;
    setForm((current) => ({
      ...current,
      permissoes: allSelected
        ? current.permissoes.filter((code) => !visiblePermissions.some((p) => p.codigo === code))
        : [...new Set([...current.permissoes, ...visiblePermissions.map((p) => p.codigo)])],
    }));
  };

  async function createRole(event) {
    event.preventDefault();
    setSaving(true);
    try {
      const created = await api.post("/roles", form);
      setRoles((current) => [...current, created].sort((a, b) => a.nome.localeCompare(b.nome)));
      setForm(EMPTY_FORM);
      setCreating(false);
      toast("Role criada com sucesso.");
    } catch (e) {
      toast(e.message, "error");
    } finally {
      setSaving(false);
    }
  }

  const orderedRoles = useMemo(() => {
    const q = busca.trim().toLocaleLowerCase();
    return roles
      .filter((r) => !q || [r.nome, r.chave, r.descricao || "", ...(r.permissoes || [])].some((v) => v.toLocaleLowerCase().includes(q)))
      .sort((a, b) => (b.permissoes?.length || 0) - (a.permissoes?.length || 0) || a.nome.localeCompare(b.nome));
  }, [roles, busca]);

  if (loading) return <div className="loading-line">Carregando roles…</div>;

  const totalPerms = Math.max(1, permissions.length);

  return (
    <div className="dash-organic">
      <section className="dash-hero page-hero-roles">
        <div className="dash-hero-copy">
          <span className="dash-hero-eyebrow">Governança & RBAC</span>
          <h2>Roles e matriz de permissões</h2>
          <p>
            Controle claro dos níveis de acesso da operação, escopos de memória e auditoria.
          </p>
        </div>
        <div className="dash-hero-pills">
          <div className="dash-hero-pill">
            <span className="dash-hero-pill-val">{roles.length}</span>
            <span className="dash-hero-pill-lbl">Roles ativas</span>
          </div>
          <div className="dash-hero-pill">
            <span className="dash-hero-pill-val">{permissions.length}</span>
            <span className="dash-hero-pill-lbl">Permissões</span>
          </div>
          {canCreate && (
            <button
              type="button"
              className="btn btn-primary"
              style={{ alignSelf: "center", borderRadius: 14, padding: "10px 18px" }}
              onClick={() => { setForm(EMPTY_FORM); setRecursoFiltro(""); setCreating(true); }}
            >
              + Nova role
            </button>
          )}
        </div>
      </section>

      <div className="card dash-card" style={{ padding: "12px 18px", display: "flex", gap: 10, alignItems: "center", flexWrap: "wrap" }}>
        <input
          className="input protocol-search"
          type="search"
          placeholder="Buscar role por nome, chave ou código de permissão…"
          value={busca}
          onChange={(e) => setBusca(e.target.value)}
        />
        <span className="card-sub">{orderedRoles.length} de {roles.length} papel(is)</span>
      </div>

      {orderedRoles.length === 0 ? (
        <div className="card dash-card">
          <div className="empty"><div className="empty-text">Nenhuma role encontrada</div></div>
        </div>
      ) : (
        <div className="deptos-organic-grid">
          {orderedRoles.map((role, idx) => {
            const visual = ROLE_VISUALS[role.chave] || {
              tone: FALLBACK_TONES[idx % FALLBACK_TONES.length],
              icon: "🔐",
            };
            const permList = role.permissoes || [];
            const coverage = Math.round((permList.length / totalPerms) * 100);
            const isExpanded = Boolean(expanded[role.chave]);
            const shownPerms = isExpanded ? permList : permList.slice(0, 6);

            return (
              <article className={`organic-card organic-tone-${visual.tone}`} key={role.chave}>
                <div className="organic-card-top">
                  <span className="organic-icon-pill" aria-hidden="true">{visual.icon}</span>
                  <div style={{ flex: 1, minWidth: 0 }}>
                    <div className="organic-card-title">{role.nome}</div>
                    <code className="organic-card-code">{role.chave}</code>
                  </div>
                  <span className={`badge ${role.sistema ? "b-pur" : "b-acc"}`}>
                    <span className="bd" />
                    {role.sistema ? "Sistema" : "Custom"}
                  </span>
                </div>

                {role.descricao && <p className="organic-card-desc">{role.descricao}</p>}

                <div>
                  <div className="sla-health-foot" style={{ marginBottom: 6 }}>
                    <span><strong>{permList.length}</strong> de {permissions.length} permissões</span>
                    <strong>{coverage}%</strong>
                  </div>
                  <div className="sla-health-bar-track">
                    <div className={`sla-health-bar-fill organic-fill-${visual.tone}`} style={{ width: `${Math.max(permList.length > 0 ? 6 : 0, coverage)}%` }} />
                  </div>
                </div>

                <div className="role-chips-wrap">
                  {shownPerms.map((code) => (
                    <span className="role-perm-chip" key={code}>{code}</span>
                  ))}
                  {permList.length > 6 && (
                    <button
                      type="button"
                      className="auth-link"
                      style={{ fontSize: 11.5 }}
                      onClick={() => setExpanded((cur) => ({ ...cur, [role.chave]: !cur[role.chave] }))}
                    >
                      {isExpanded ? "Mostrar menos" : `+${permList.length - 6} ver todas`}
                    </button>
                  )}
                </div>
              </article>
            );
          })}
        </div>
      )}

      {creating && (
        <Modal
          title="Criar nova role"
          wide
          onClose={() => setCreating(false)}
          footer={<>
            <button className="btn btn-ghost btn-sm" onClick={() => setCreating(false)} disabled={saving}>
              Cancelar
            </button>
            <button className="btn btn-primary btn-sm" type="submit" form="create-role-form" disabled={saving}>
              {saving ? "Criando…" : "Criar role"}
            </button>
          </>}
        >
          <form id="create-role-form" className="role-form" style={{ padding: 0 }} onSubmit={createRole}>
            <div className="card-sub" style={{ marginBottom: 12 }}>
              Disponível para os setores de TI e Dev.
            </div>
            <div className="g2">
              <div className="fg">
                <label className="fl" htmlFor="role-key">Chave *</label>
                <input
                  id="role-key"
                  className="fi"
                  required
                  pattern="[a-z][a-z0-9_-]{1,39}"
                  placeholder="ex.: supervisor"
                  value={form.chave}
                  onChange={setField("chave")}
                />
              </div>
              <div className="fg">
                <label className="fl" htmlFor="role-name">Nome *</label>
                <input
                  id="role-name"
                  className="fi"
                  required
                  minLength={2}
                  maxLength={80}
                  placeholder="Supervisor"
                  value={form.nome}
                  onChange={setField("nome")}
                />
              </div>
            </div>
            <div className="fg">
              <label className="fl" htmlFor="role-description">Descrição</label>
              <textarea
                id="role-description"
                className="ft"
                style={{ minHeight: 68 }}
                maxLength={300}
                value={form.descricao}
                onChange={setField("descricao")}
              />
            </div>
            <fieldset className="role-permissions">
              <legend className="fl">Permissões ({form.permissoes.length} selecionadas)</legend>
              <div className="filters" style={{ marginBottom: 10 }}>
                <select
                  id="permission-resource-filter"
                  className="select"
                  value={recursoFiltro}
                  onChange={(event) => setRecursoFiltro(event.target.value)}
                >
                  <option value="">Todos os grupos</option>
                  {resources.map((resource) => <option key={resource} value={resource}>{resource}</option>)}
                </select>
                <button
                  className="btn btn-ghost btn-sm"
                  type="button"
                  onClick={toggleVisiblePermissions}
                  disabled={visiblePermissions.length === 0}
                >
                  {visiblePermissions.length > 0 && visibleSelected.length === visiblePermissions.length
                    ? "Desmarcar visíveis" : "Selecionar visíveis"}
                </button>
                <span className="card-sub">{visibleSelected.length} de {visiblePermissions.length} visíveis</span>
              </div>
              {visiblePermissions.map((permission) => (
                <label className="role-permission" key={permission.codigo}>
                  <input
                    type="checkbox"
                    checked={form.permissoes.includes(permission.codigo)}
                    onChange={() => togglePermission(permission.codigo)}
                  />
                  <span>{permission.descricao}<code>{permission.codigo}</code></span>
                </label>
              ))}
            </fieldset>
          </form>
        </Modal>
      )}
    </div>
  );
}
