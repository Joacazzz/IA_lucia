import { useCallback, useEffect, useState } from "react";
import { api } from "../api";
import { useToast } from "../components/Toasts";
import { fmtDate } from "../utils";

const CATEGORY_LABELS = {
  fato: "Fato",
  decisao: "Decisão",
  preferencia: "Preferência",
  pendencia: "Pendência",
  resumo: "Resumo",
};

const SCOPE_LABELS = {
  global: "Global (regras)",
  usuario: "Privado (usuário)",
  departamento: "Departamento",
  protocolo: "Protocolo",
};

const TRIGGER_BADGE = {
  pausado: "b-amb",
  encerrado: "b-grn",
  manual: "b-acc",
};

export default function Memoria({
  deptos,
  user,
  canWrite,
  canGlobalManage,
  canAudit,
  refreshKey,
  onOpenProtocol,
}) {
  const toast = useToast();
  const isAdmin = ["admin", "master"].includes(user?.papel);
  const defaultDept = user?.departamento_chave || deptos[0]?.chave || "";
  const [auditData, setAuditData] = useState(null);

  const [scopeType, setScopeType] = useState("usuario");
  const [scopeId, setScopeId] = useState("");
  const [shortItems, setShortItems] = useState([]);
  const [shortInput, setShortInput] = useState("");
  const [consolidateTitle, setConsolidateTitle] = useState("");

  const [longItems, setLongItems] = useState([]);
  const [longForm, setLongForm] = useState({
    scope_type: "usuario",
    scope_id: "",
    categoria: "decisao",
    titulo: "",
    conteudo: "",
  });

  const [snapshots, setSnapshots] = useState([]);
  const [searchQuery, setSearchQuery] = useState("");
  const [searchScope, setSearchScope] = useState("");
  const [searchHits, setSearchHits] = useState(null);
  const [busy, setBusy] = useState(false);

  const effectiveScopeId = scopeType === "usuario"
    ? ""
    : scopeType === "departamento"
      ? (scopeId || defaultDept)
      : scopeId.trim();

  const loadShortTerm = useCallback(() => {
    if (scopeType === "protocolo" && !effectiveScopeId) {
      setShortItems([]);
      return;
    }
    const params = new URLSearchParams({ scope_type: scopeType });
    if (effectiveScopeId) params.set("scope_id", effectiveScopeId);
    api.get(`/memoria/curto-prazo?${params}`)
      .then(setShortItems)
      .catch(() => setShortItems([]));
  }, [scopeType, effectiveScopeId]);

  const loadPersistent = useCallback(() => {
    Promise.all([
      api.get("/memoria/longo-prazo?limit=50"),
      api.get("/memoria/snapshots?limit=20"),
    ])
      .then(([memories, snaps]) => {
        setLongItems(memories);
        setSnapshots(snaps);
      })
      .catch((error) => toast(error.message, "error"));
  }, [toast]);

  useEffect(() => {
    loadShortTerm();
  }, [loadShortTerm, refreshKey]);

  useEffect(() => {
    loadPersistent();
  }, [loadPersistent, refreshKey]);

  useEffect(() => {
    if (!canAudit) {
      setAuditData(null);
      return;
    }
    api.get("/admin/memories/audit?limit=100")
      .then(setAuditData)
      .catch((error) => toast(error.message, "error"));
  }, [canAudit, refreshKey, toast]);

  async function aprovarGlobal(id) {
    setBusy(true);
    try {
      await api.post(`/memoria/global/${id}/aprovar`, {});
      toast("Regra global aprovada para injeção silenciosa.");
      loadPersistent();
      if (canAudit) {
        api.get("/admin/memories/audit?limit=100").then(setAuditData).catch(() => {});
      }
    } catch (error) {
      toast(error.message, "error");
    } finally {
      setBusy(false);
    }
  }

  async function addShortTerm(event) {
    event.preventDefault();
    if (!shortInput.trim()) return;
    if (scopeType === "protocolo" && !effectiveScopeId) {
      toast("Informe o número do protocolo.", "error");
      return;
    }
    setBusy(true);
    try {
      await api.post("/memoria/curto-prazo", {
        scope_type: scopeType,
        scope_id: effectiveScopeId || null,
        role: "user",
        conteudo: shortInput.trim(),
      });
      setShortInput("");
      loadShortTerm();
    } catch (error) {
      toast(error.message, "error");
    } finally {
      setBusy(false);
    }
  }

  async function consolidarCurto() {
    if (!consolidateTitle.trim()) {
      toast("Informe um título para consolidar a memória de curto prazo.", "error");
      return;
    }
    setBusy(true);
    try {
      await api.post("/memoria/consolidar", {
        scope_type: scopeType,
        scope_id: effectiveScopeId || null,
        categoria: "decisao",
        titulo: consolidateTitle.trim(),
        limpar_curto_prazo: true,
      });
      setConsolidateTitle("");
      toast("Contexto consolidado em memória de longo prazo.");
      loadShortTerm();
      loadPersistent();
    } catch (error) {
      toast(error.message, "error");
    } finally {
      setBusy(false);
    }
  }

  async function gerarSnapshot() {
    if (scopeType === "protocolo" && !effectiveScopeId) {
      toast("Informe o número do protocolo para gerar o snapshot.", "error");
      return;
    }
    setBusy(true);
    try {
      await api.post("/memoria/snapshots", {
        scope_type: scopeType,
        scope_id: effectiveScopeId || null,
        gatilho: "pausado",
        limpar_curto_prazo: true,
      });
      toast("Snapshot estruturado gerado.");
      loadShortTerm();
      loadPersistent();
    } catch (error) {
      toast(error.message, "error");
    } finally {
      setBusy(false);
    }
  }

  async function limparCurto() {
    setBusy(true);
    try {
      const params = new URLSearchParams({ scope_type: scopeType });
      if (effectiveScopeId) params.set("scope_id", effectiveScopeId);
      await api.del(`/memoria/curto-prazo?${params}`);
      toast("Memória efêmera limpa.");
      loadShortTerm();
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
      loadPersistent();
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
      loadPersistent();
      if (searchHits) {
        setSearchHits((current) => current.filter((hit) => hit.memoria.id !== id));
      }
    } catch (error) {
      toast(error.message, "error");
    } finally {
      setBusy(false);
    }
  }

  async function buscarSemantica(event) {
    event.preventDefault();
    if (!searchQuery.trim()) {
      setSearchHits(null);
      return;
    }
    setBusy(true);
    try {
      const hits = await api.post("/memoria/buscar", {
        query: searchQuery.trim(),
        scope_type: searchScope || null,
        limit: 10,
      });
      setSearchHits(hits);
    } catch (error) {
      toast(error.message, "error");
    } finally {
      setBusy(false);
    }
  }

  return (
    <div style={{ display: "grid", gap: 16 }}>
      <section className="card">
        <div className="card-hd">
          <div>
            <div className="card-title">Busca semântica com isolamento de escopo</div>
            <div className="card-sub">
              Tenant <code>{user?.tenant_key || "default"}</code> · Setor{" "}
              <code>{user?.departamento_chave || (isAdmin ? "todos (admin)" : "sem setor")}</code> ·
              Consultas respeitam rigorosamente o JWT.
            </div>
          </div>
        </div>
        <form onSubmit={buscarSemantica} style={{ padding: 16, display: "flex", gap: 8, flexWrap: "wrap" }}>
          <input
            className="fi"
            style={{ flex: 1, minWidth: 220 }}
            type="search"
            placeholder="Busque fatos, decisões ou resumos por similaridade semântica…"
            value={searchQuery}
            onChange={(event) => setSearchQuery(event.target.value)}
          />
          <select className="select" value={searchScope} onChange={(event) => setSearchScope(event.target.value)}>
            <option value="">Todos os escopos permitidos</option>
            <option value="usuario">Privado (usuário)</option>
            <option value="departamento">Departamento</option>
            <option value="protocolo">Protocolo</option>
          </select>
          <button className="btn btn-primary btn-sm" type="submit" disabled={busy}>
            Buscar
          </button>
          {searchHits && (
            <button className="btn btn-ghost btn-sm" type="button" onClick={() => { setSearchHits(null); setSearchQuery(""); }}>
              Limpar
            </button>
          )}
        </form>
        {searchHits && (
          <div className="role-list" style={{ paddingTop: 0 }}>
            {searchHits.length === 0 ? (
              <div className="empty-text">Nenhuma memória compatível encontrada no seu escopo.</div>
            ) : (
              searchHits.map((hit) => (
                <article className="role-item" key={hit.memoria.id}>
                  <div className="role-item-head" style={{ flexWrap: "wrap" }}>
                    <strong>{hit.memoria.titulo}</strong>
                    <div style={{ display: "flex", gap: 6, flexWrap: "wrap" }}>
                      <span className="badge b-acc">{Math.round(hit.similaridade * 100)}% similar</span>
                      <span className="trigger-pill">{CATEGORY_LABELS[hit.memoria.categoria] || hit.memoria.categoria}</span>
                      <span className="trigger-pill">{SCOPE_LABELS[hit.memoria.scope_type]} · {hit.memoria.scope_id}</span>
                    </div>
                  </div>
                  <p style={{ whiteSpace: "pre-wrap" }}>{hit.memoria.conteudo}</p>
                </article>
              ))
            )}
          </div>
        )}
      </section>

      <div className="roles-grid">
        <section className="card">
          <div className="card-hd">
            <div>
              <div className="card-title">Memória de Curto Prazo (Efêmera)</div>
              <div className="card-sub">Contexto volátil da sessão atual, separado dos fatos consolidados</div>
            </div>
          </div>
          <div className="role-form" style={{ display: "grid", gap: 10 }}>
            <div className="g2">
              <div className="fg" style={{ marginBottom: 0 }}>
                <label className="fl" htmlFor="st-scope-type">Escopo</label>
                <select
                  id="st-scope-type"
                  className="fs"
                  value={scopeType}
                  onChange={(event) => {
                    const next = event.target.value;
                    setScopeType(next);
                    setScopeId(next === "departamento" ? defaultDept : "");
                  }}
                >
                  <option value="usuario">Privado (meu usuário)</option>
                  <option value="departamento">Departamento</option>
                  <option value="protocolo">Protocolo</option>
                </select>
              </div>
              {scopeType === "departamento" && (
                <div className="fg" style={{ marginBottom: 0 }}>
                  <label className="fl" htmlFor="st-dept">Setor</label>
                  <select
                    id="st-dept"
                    className="fs"
                    value={effectiveScopeId}
                    disabled={!isAdmin}
                    onChange={(event) => setScopeId(event.target.value)}
                  >
                    {deptos.map((d) => <option key={d.chave} value={d.chave}>{d.nome}</option>)}
                  </select>
                </div>
              )}
              {scopeType === "protocolo" && (
                <div className="fg" style={{ marginBottom: 0 }}>
                  <label className="fl" htmlFor="st-proto">Nº do protocolo</label>
                  <input
                    id="st-proto"
                    className="fi"
                    placeholder="20261208-0001"
                    value={scopeId}
                    onChange={(event) => setScopeId(event.target.value)}
                  />
                </div>
              )}
            </div>

            {canWrite && (
              <form onSubmit={addShortTerm} style={{ display: "flex", gap: 8 }}>
                <input
                  className="fi"
                  placeholder="Adicionar nota/turno efêmero na sessão…"
                  value={shortInput}
                  onChange={(event) => setShortInput(event.target.value)}
                />
                <button className="btn btn-primary btn-sm" type="submit" disabled={busy || !shortInput.trim()}>
                  Registrar
                </button>
              </form>
            )}

            {shortItems.length === 0 ? (
              <div className="empty-text" style={{ padding: "12px 0" }}>Nenhum contexto efêmero ativo neste escopo.</div>
            ) : (
              <div style={{ display: "grid", gap: 8 }}>
                {shortItems.map((item) => (
                  <div className="protocol-history-item" key={item.id}>
                    <div className="protocol-history-head">
                      <strong>{item.role} · {item.canal}</strong>
                      <span>{fmtDate(item.criado_em)}</span>
                    </div>
                    <div style={{ marginTop: 4, fontSize: 13 }}>{item.conteudo}</div>
                  </div>
                ))}
              </div>
            )}

            {canWrite && (
              <div style={{ display: "grid", gap: 8, borderTop: "1px solid var(--b)", paddingTop: 10 }}>
                <input
                  className="fi"
                  placeholder="Título para consolidar curto → longo prazo…"
                  value={consolidateTitle}
                  onChange={(event) => setConsolidateTitle(event.target.value)}
                />
                <div className="workflow-actions">
                  <button
                    type="button"
                    className="btn btn-primary btn-sm"
                    disabled={busy || shortItems.length === 0}
                    onClick={consolidarCurto}
                  >
                    Consolidar em Longo Prazo
                  </button>
                  <button
                    type="button"
                    className="btn btn-ghost btn-sm"
                    disabled={busy}
                    onClick={gerarSnapshot}
                  >
                    Pausar e Gerar Snapshot
                  </button>
                  {shortItems.length > 0 && (
                    <button type="button" className="btn btn-danger btn-sm" disabled={busy} onClick={limparCurto}>
                      Limpar
                    </button>
                  )}
                </div>
              </div>
            )}
          </div>
        </section>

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
      </div>

      <section className="card">
        <div className="card-hd">
          <div>
            <div className="card-title">Snapshots Automáticos de Sessões (Retomada Rápida)</div>
            <div className="card-sub">
              Gerados automaticamente ao pausar (AGUARDANDO_DADO / BLOQUEADO) ou encerrar (CONCLUIDO) protocolos.
            </div>
          </div>
        </div>
        {snapshots.length === 0 ? (
          <div className="empty">
            <div className="empty-text">Nenhum snapshot gerado ainda. Pause ou conclua um protocolo para gerar automaticamente.</div>
          </div>
        ) : (
          <div className="role-list">
            {snapshots.map((snap) => (
              <article className="approval-card" key={snap.id}>
                <div className="role-item-head" style={{ flexWrap: "wrap" }}>
                  <div style={{ display: "flex", gap: 8, alignItems: "center", flexWrap: "wrap" }}>
                    <strong>Snapshot #{snap.id}</strong>
                    <span className={`badge ${TRIGGER_BADGE[snap.gatilho] || "b-gray"}`}>
                      <span className="bd" />
                      {snap.gatilho}
                    </span>
                    <span className="trigger-pill">{SCOPE_LABELS[snap.scope_type]} · {snap.scope_id}</span>
                    {snap.protocolo_numero && (
                      <button
                        type="button"
                        className="auth-link"
                        onClick={() => onOpenProtocol(snap.protocolo_numero)}
                      >
                        Abrir {snap.protocolo_numero}
                      </button>
                    )}
                  </div>
                  <span className="card-sub">{fmtDate(snap.criado_em)}</span>
                </div>
                <p style={{ margin: "8px 0 10px", color: "var(--t)" }}>{snap.resumo}</p>
                <div className="snapshot-grid">
                  <div>
                    <div className="fl">Decisões tomadas</div>
                    {snap.decisoes.length === 0 ? <div className="card-sub">Nenhuma</div> : (
                      <ul className="snapshot-list">{snap.decisoes.map((d, i) => <li key={i}>{d}</li>)}</ul>
                    )}
                  </div>
                  <div>
                    <div className="fl">Pendências</div>
                    {snap.pendencias.length === 0 ? <div className="card-sub">Nenhuma</div> : (
                      <ul className="snapshot-list">{snap.pendencias.map((p, i) => <li key={i}>{p}</li>)}</ul>
                    )}
                  </div>
                  <div>
                    <div className="fl">Próximos passos</div>
                    {snap.proximos_passos.length === 0 ? <div className="card-sub">Nenhum</div> : (
                      <ul className="snapshot-list">{snap.proximos_passos.map((n, i) => <li key={i}>{n}</li>)}</ul>
                    )}
                  </div>
                </div>
              </article>
            ))}
          </div>
        )}
      </section>
      {canAudit && auditData && (
        <section className="card">
          <div className="card-hd">
            <div>
              <div className="card-title">Auditoria Detalhada de Memórias (Exclusivo MASTER)</div>
              <div className="card-sub">
                {auditData.total_memorias} memória(s) · {auditData.total_globais_aprovadas} global(is) aprovada(s) ·{" "}
                {auditData.total_individuais} individual(is) · {auditData.total_snapshots} snapshot(s)
              </div>
            </div>
          </div>
          <table>
            <thead>
              <tr>
                <th>ID</th>
                <th>Escopo</th>
                <th>Título</th>
                <th>Aprovação</th>
                <th>Dimensões</th>
                <th>Atualizado</th>
              </tr>
            </thead>
            <tbody>
              {auditData.memorias.map((m) => (
                <tr key={m.id}>
                  <td className="mono">#{m.id}</td>
                  <td><span className="trigger-pill">{m.scope_type} · {m.scope_id}</span></td>
                  <td style={{ color: "var(--t)" }}>{m.titulo}</td>
                  <td>
                    {m.scope_type === "global"
                      ? (m.aprovada ? `Aprovada (${m.aprovada_por_role})` : "Pendente")
                      : (m.ativo ? "Ativa" : "Arquivada")}
                  </td>
                  <td className="mono">{m.embedding_dims}d</td>
                  <td>{fmtDate(m.atualizado_em)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </section>
      )}
    </div>
  );
}
