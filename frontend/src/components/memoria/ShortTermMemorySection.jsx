import { useCallback, useEffect, useState } from "react";
import { api } from "../../services/api";
import { fmtDate } from "../../utils/format";
import { useToast } from "../ui/Toasts";

export default function ShortTermMemorySection({
  deptos,
  defaultDept,
  isAdmin,
  canWrite,
  busy,
  setBusy,
  refreshKey,
  onConsolidatedOrSnapshot,
}) {
  const toast = useToast();
  const [scopeType, setScopeType] = useState("usuario");
  const [scopeId, setScopeId] = useState("");
  const [shortItems, setShortItems] = useState([]);
  const [shortInput, setShortInput] = useState("");
  const [consolidateTitle, setConsolidateTitle] = useState("");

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

  useEffect(() => {
    loadShortTerm();
  }, [loadShortTerm, refreshKey]);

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
      onConsolidatedOrSnapshot();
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
      onConsolidatedOrSnapshot();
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

  return (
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
  );
}
