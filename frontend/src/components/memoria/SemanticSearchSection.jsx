import { useState } from "react";
import { api } from "../../services/api";
import { useToast } from "../ui/Toasts";
import { CATEGORY_LABELS, SCOPE_LABELS } from "./constants";

export default function SemanticSearchSection({ user, isAdmin, busy, setBusy, searchHits, setSearchHits }) {
  const toast = useToast();
  const [searchQuery, setSearchQuery] = useState("");
  const [searchScope, setSearchScope] = useState("");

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
          <button
            className="btn btn-ghost btn-sm"
            type="button"
            onClick={() => { setSearchHits(null); setSearchQuery(""); }}
          >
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
  );
}
