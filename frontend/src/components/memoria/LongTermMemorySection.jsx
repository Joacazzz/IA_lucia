import { useState } from "react";
import { api } from "../../services/api";
import { fmtDate } from "../../utils/format";
import { useToast } from "../ui/Toasts";
import { CATEGORY_LABELS, SCOPE_LABELS } from "./constants";

export default function LongTermMemorySection({
  deptos,
  defaultDept,
  user,
  isAdmin,
  canWrite,
  canGlobalManage,
  longItems,
  busy,
  setBusy,
  onReloadPersistent,
  onReloadAudit,
  onArchived,
}) {
  const toast = useToast();
  const [longForm, setLongForm] = useState({
    scope_type: "usuario",
    scope_id: "",
    categoria: "decisao",
    titulo: "",
    conteudo: "",
  });

  async function aprovarGlobal(id) {
    setBusy(true);
    try {
      await api.post(`/memoria/global/${id}/aprovar`, {});
      toast("Regra global aprovada para injeção silenciosa.");
      onReloadPersistent();
      onReloadAudit();
    } catch (error) {
      toast(error.message, "error");
    } finally {
      setBusy(false);
    }
  }

  async function criarLongTerm(event) {
    event.preventDefault();
    const targetScopeId = longForm.scope_type === "usuario" || longForm.scope_type === "global"
      ? null
      : longForm.scope_type === "departamento"
        ? (longForm.scope_id || defaultDept)
        : longForm.scope_id.trim();
    if (longForm.scope_type === "protocolo" && !targetScopeId) {
      toast("Informe o número do protocolo.", "error");
      return;
    }
    setBusy(true);
    try {
      await api.post("/memoria/longo-prazo", {
        scope_type: longForm.scope_type,
        scope_id: targetScopeId,
        categoria: longForm.categoria,
        titulo: longForm.titulo.trim(),
        conteudo: longForm.conteudo.trim(),
      });
      setLongForm((current) => ({ ...current, titulo: "", conteudo: "" }));
      toast("Memória de longo prazo gravada com embedding.");
      onReloadPersistent();
    } catch (error) {
      toast(error.message, "error");
    } finally {
      setBusy(false);
    }
  }

  async function arquivarMemoria(id) {
    setBusy(true);
    try {
      await api.del(`/memoria/longo-prazo/${id}`);
      toast("Memória arquivada.");
      onReloadPersistent();
      onArchived(id);
    } catch (error) {
      toast(error.message, "error");
    } finally {
      setBusy(false);
    }
  }

  return (
    <section className="card">
      <div className="card-hd">
        <div>
          <div className="card-title">Memória de Longo Prazo (Persistente)</div>
          <div className="card-sub">{longItems.length} fato(s)/decisão(ões) no seu escopo</div>
        </div>
      </div>

      {canWrite && (
        <form className="role-form" onSubmit={criarLongTerm} style={{ borderBottom: "1px solid var(--b)" }}>
          <div className="g2">
            <div className="fg">
              <label className="fl" htmlFor="lt-scope">Escopo</label>
              <select
                id="lt-scope"
                className="fs"
                value={longForm.scope_type}
                onChange={(event) => setLongForm((current) => ({
                  ...current,
                  scope_type: event.target.value,
                  scope_id: event.target.value === "departamento" ? defaultDept : "",
                }))}
              >
                <option value="usuario">Privado (meu usuário)</option>
                {canGlobalManage && <option value="global">Global (regra aprovada)</option>}
                <option value="departamento">Departamento</option>
                <option value="protocolo">Protocolo</option>
              </select>
            </div>
            <div className="fg">
              <label className="fl" htmlFor="lt-cat">Categoria</label>
              <select
                id="lt-cat"
                className="fs"
                value={longForm.categoria}
                onChange={(event) => setLongForm((current) => ({ ...current, categoria: event.target.value }))}
              >
                <option value="fato">Fato</option>
                <option value="decisao">Decisão</option>
                <option value="preferencia">Preferência</option>
                <option value="pendencia">Pendência</option>
              </select>
            </div>
          </div>
          {longForm.scope_type === "departamento" && (
            <div className="fg">
              <label className="fl" htmlFor="lt-dept">Departamento</label>
              <select
                id="lt-dept"
                className="fs"
                disabled={!isAdmin}
                value={longForm.scope_id || defaultDept}
                onChange={(event) => setLongForm((current) => ({ ...current, scope_id: event.target.value }))}
              >
                {deptos.map((d) => <option key={d.chave} value={d.chave}>{d.nome}</option>)}
              </select>
            </div>
          )}
          {longForm.scope_type === "protocolo" && (
            <div className="fg">
              <label className="fl" htmlFor="lt-proto">Número do protocolo</label>
              <input
                id="lt-proto"
                className="fi"
                placeholder="20261208-0001"
                value={longForm.scope_id}
                onChange={(event) => setLongForm((current) => ({ ...current, scope_id: event.target.value }))}
              />
            </div>
          )}
          <div className="fg">
            <label className="fl" htmlFor="lt-title">Título *</label>
            <input
              id="lt-title"
              className="fi"
              required
              minLength={2}
              maxLength={200}
              value={longForm.titulo}
              onChange={(event) => setLongForm((current) => ({ ...current, titulo: event.target.value }))}
            />
          </div>
          <div className="fg">
            <label className="fl" htmlFor="lt-body">Fato ou decisão consolidada *</label>
            <textarea
              id="lt-body"
              className="ft"
              required
              value={longForm.conteudo}
              onChange={(event) => setLongForm((current) => ({ ...current, conteudo: event.target.value }))}
            />
          </div>
          <button className="btn btn-primary btn-sm" type="submit" disabled={busy}>
            Salvar em Longo Prazo
          </button>
        </form>
      )}

      <div className="role-list">
        {longItems.length === 0 ? (
          <div className="empty-text">Nenhuma memória persistente gravada neste escopo.</div>
        ) : (
          longItems.map((item) => (
            <article className="role-item" key={item.id}>
              <div className="role-item-head" style={{ flexWrap: "wrap" }}>
                <strong>{item.titulo}</strong>
                <div style={{ display: "flex", gap: 6, flexWrap: "wrap", alignItems: "center" }}>
                  <span className="trigger-pill">{CATEGORY_LABELS[item.categoria] || item.categoria}</span>
                  <span className="trigger-pill">{SCOPE_LABELS[item.scope_type]} · {item.scope_id}</span>
                  {item.scope_type === "global" && (
                    <span className={`badge ${item.aprovada ? "b-grn" : "b-amb"}`}>
                      <span className="bd" />
                      {item.aprovada ? `Aprovada (${item.aprovada_por_role})` : "Pendente"}
                    </span>
                  )}
                </div>
              </div>
              <p style={{ whiteSpace: "pre-wrap" }}>{item.conteudo}</p>
              <div className="role-item-head">
                <span className="card-sub">{fmtDate(item.atualizado_em)}</span>
                <div className="filters">
                  {canGlobalManage && item.scope_type === "global" && !item.aprovada && (
                    <button
                      type="button"
                      className="btn btn-primary btn-sm"
                      disabled={busy}
                      onClick={() => aprovarGlobal(item.id)}
                    >
                      Aprovar regra
                    </button>
                  )}
                  {canWrite && (item.owner_user_id === user?.id || (isAdmin && item.scope_type !== "usuario")) && (
                    <button
                      type="button"
                      className="btn btn-ghost btn-sm"
                      disabled={busy}
                      onClick={() => arquivarMemoria(item.id)}
                    >
                      Arquivar
                    </button>
                  )}
                </div>
              </div>
            </article>
          ))
        )}
      </div>
    </section>
  );
}
