import { useCallback, useEffect, useMemo, useState } from "react";
import { api } from "../api";
import { useToast } from "../components/Toasts";
import NewProtocolModal from "../components/protocolos/NewProtocolModal";
import ProtocolDetail from "../components/protocolos/ProtocolDetail";
import ProtocolTable from "../components/protocolos/ProtocolTable";
import {
  PAGE_SIZE,
  STATE_DOT_COLOR,
  belongsToDepartment,
  isProtocolClosed,
} from "../components/protocolos/constants";
import { WORKFLOW_STATES, deptoLabel, useDebounced } from "../utils";

export default function Protocolos({
  deptos,
  deptosByKey,
  refreshKey,
  onChanged,
  permissions,
  user,
  focusProtocolNumber,
  onProtocolFocused,
}) {
  const toast = useToast();
  const [fDepto, setFDepto] = useState("");
  const [fEstado, setFEstado] = useState("");
  const [fArquivados, setFArquivados] = useState("ativos");
  const [fAtrasados, setFAtrasados] = useState(false);
  const [ordenacao, setOrdenacao] = useState("atualizacao");
  const [meus, setMeus] = useState(false);
  const [busca, setBusca] = useState("");
  const q = useDebounced(busca.trim(), 350);
  const [page, setPage] = useState(0);
  const [data, setData] = useState({ items: [], total: 0 });
  const [loading, setLoading] = useState(true);
  const [exporting, setExporting] = useState(false);
  const [archivingNumber, setArchivingNumber] = useState(null);
  const [protocolTabs, setProtocolTabs] = useState([]);
  const [activeProtocolNumber, setActiveProtocolNumber] = useState(null);
  const [novo, setNovo] = useState(false);

  const canCreate = permissions.includes("protocolos.create") || permissions.includes("protocol:own");
  const canUpdate = permissions.includes("protocolos.update") || permissions.includes("protocol:queue");
  const isAdmin = ["admin", "master"].includes(user?.papel);
  const adminDept = isAdmin ? user?.departamento_chave : null;

  const openProtocolTab = useCallback((protocol) => {
    setProtocolTabs((tabs) => (
      tabs.some((tab) => tab.numero === protocol.numero)
        ? tabs.map((tab) => (tab.numero === protocol.numero ? protocol : tab))
        : [...tabs, protocol]
    ));
    setActiveProtocolNumber(protocol.numero);
  }, []);

  function closeProtocolTab(numero) {
    const index = protocolTabs.findIndex((tab) => tab.numero === numero);
    const remaining = protocolTabs.filter((tab) => tab.numero !== numero);
    setProtocolTabs(remaining);
    if (activeProtocolNumber === numero) {
      setActiveProtocolNumber(
        remaining[Math.min(index, remaining.length - 1)]?.numero ?? null,
      );
    }
  }

  function updateProtocolTab(protocol) {
    setProtocolTabs((tabs) => tabs.map((tab) => (
      tab.numero === protocol.numero ? protocol : tab
    )));
    onChanged();
  }

  // Mudou filtro → volta para a primeira página.
  useEffect(() => {
    setPage(0);
  }, [fDepto, fEstado, fArquivados, fAtrasados, ordenacao, q, meus]);

  useEffect(() => {
    const ctrl = new AbortController();
    const params = new URLSearchParams({
      limit: String(PAGE_SIZE),
      offset: String(page * PAGE_SIZE),
      arquivados: fArquivados,
      ordenar: ordenacao,
      priorizar_meu_setor: "true",
    });
    if (fDepto) params.set("departamento", fDepto);
    if (fEstado === "Cancelado") {
      params.set("status", "Cancelado");
    } else if (fEstado) {
      params.set("workflow_state", fEstado);
    }
    if (fAtrasados) params.set("atrasados", "true");
    if (meus) params.set("meus", "true");
    if (q) params.set("q", q);
    setLoading(true);
    api.list(`/protocolos?${params}`, { signal: ctrl.signal })
      .then((r) => { setData(r); setLoading(false); })
      .catch((e) => {
        if (e.name === "AbortError") return;
        toast(e.message, "error");
        setLoading(false);
      });
    return () => ctrl.abort();
  }, [fDepto, fEstado, fArquivados, fAtrasados, ordenacao, meus, q, page, refreshKey, toast]);

  useEffect(() => {
    if (!focusProtocolNumber) return undefined;
    let active = true;
    api.get(`/protocolos/${encodeURIComponent(focusProtocolNumber)}`)
      .then((protocol) => {
        if (active) openProtocolTab(protocol);
      })
      .catch((error) => {
        if (active) toast(error.message, "error");
      })
      .finally(() => {
        if (active) onProtocolFocused();
      });
    return () => { active = false; };
  }, [focusProtocolNumber, onProtocolFocused, openProtocolTab, toast]);

  async function toggleArchive(protocol) {
    setArchivingNumber(protocol.numero);
    try {
      const action = protocol.arquivado ? "desarquivar" : "arquivar";
      const updated = await api.post(`/protocolos/${encodeURIComponent(protocol.numero)}/${action}`, {});
      toast(updated.arquivado
        ? `Protocolo ${updated.numero} arquivado.`
        : `Protocolo ${updated.numero} restaurado do arquivo.`);
      updateProtocolTab(updated);
    } catch (error) {
      toast(error.message, "error");
    } finally {
      setArchivingNumber(null);
    }
  }

  const shouldSplitAdminSector = Boolean(adminDept && !fDepto);
  const { ownSectorItems, otherSectorItems } = useMemo(() => {
    if (!shouldSplitAdminSector) {
      return { ownSectorItems: [], otherSectorItems: data.items };
    }
    const own = [];
    const others = [];
    for (const item of data.items) {
      if (belongsToDepartment(item, adminDept)) {
        own.push(item);
      } else {
        others.push(item);
      }
    }
    return { ownSectorItems: own, otherSectorItems: others };
  }, [data.items, adminDept, shouldSplitAdminSector]);

  const pages = Math.max(1, Math.ceil(data.total / PAGE_SIZE));

  async function exportarCsv() {
    setExporting(true);
    try {
      const params = new URLSearchParams({
        limit: "200",
        offset: "0",
        arquivados: fArquivados,
        ordenar: ordenacao,
      });
      if (fDepto) params.set("departamento", fDepto);
      if (fEstado === "Cancelado") {
        params.set("status", "Cancelado");
      } else if (fEstado) {
        params.set("workflow_state", fEstado);
      }
      if (fAtrasados) params.set("atrasados", "true");
      if (meus) params.set("meus", "true");
      if (q) params.set("q", q);
      const rows = [];
      let total = data.total;
      while (rows.length < total) {
        params.set("offset", String(rows.length));
        const pageResult = await api.list(`/protocolos?${params}`);
        rows.push(...pageResult.items);
        total = pageResult.total;
        if (pageResult.items.length === 0) break;
      }
      const columns = [
        ["Número", (item) => item.numero],
        ["Aberto por", (item) => item.criado_por_nome],
        ["Origem", (item) => deptoLabel(deptosByKey, item.departamento_origem_chave)],
        ["Destino", (item) => deptoLabel(deptosByKey, item.departamento_chave)],
        ["Responsável", (item) => item.responsavel_nome],
        ["Estado", (item) => item.workflow_state || item.status],
        ["Status", (item) => item.status],
        ["Arquivado", (item) => (item.arquivado ? "Sim" : "Não")],
        ["Descrição", (item) => item.descricao],
        ["Última atualização", (item) => item.atualizado_em],
        ["Data de abertura", (item) => item.criado_em],
      ];
      const csvValue = (value) => `"${String(value ?? "").replaceAll('"', '""')}"`;
      const csv = [columns.map(([label]) => csvValue(label)).join(";"),
        ...rows.map((item) => columns.map(([, getValue]) => csvValue(getValue(item))).join(";"))]
        .join("\r\n");
      const blob = new Blob(["\uFEFF", csv], { type: "text/csv;charset=utf-8" });
      const url = URL.createObjectURL(blob);
      const link = document.createElement("a");
      link.href = url;
      link.download = `protocolos-${fArquivados}-${new Date().toISOString().slice(0, 10)}.csv`;
      link.click();
      window.setTimeout(() => URL.revokeObjectURL(url), 1000);
      toast(`${rows.length} protocolo(s) exportado(s).`);
    } catch (error) {
      toast(error.message, "error");
    } finally {
      setExporting(false);
    }
  }

  const canArchiveProtocol = (p) => (
    canUpdate
    && isProtocolClosed(p)
    && (isAdmin || user?.departamento_chave === p.departamento_chave)
  );

  const tableSharedProps = {
    loading,
    deptosByKey,
    archivingNumber,
    canArchiveProtocol,
    onOpen: openProtocolTab,
    onToggleArchive: toggleArchive,
  };

  return (
    <>
      <div className="protocol-tab-strip" role="tablist" aria-label="Janelas de protocolos abertas">
        <button
          className="protocol-tab-button"
          id="protocol-list-tab"
          type="button"
          role="tab"
          aria-selected={activeProtocolNumber === null}
          aria-controls="protocol-list-panel"
          onClick={() => setActiveProtocolNumber(null)}
        >
          <span aria-hidden="true">▤</span>
          Lista de protocolos
        </button>
        {protocolTabs.map((protocol) => (
          <div
            className={`protocol-tab ${activeProtocolNumber === protocol.numero ? "protocol-tab-active" : ""}`}
            role="presentation"
            key={protocol.numero}
          >
            <button
              className="protocol-tab-button"
              id={`protocol-tab-${protocol.numero}`}
              type="button"
              role="tab"
              aria-selected={activeProtocolNumber === protocol.numero}
              aria-controls={`protocol-panel-${protocol.numero}`}
              onClick={() => setActiveProtocolNumber(protocol.numero)}
            >
              <span
                className="tab-state-dot"
                style={{ background: STATE_DOT_COLOR[protocol.workflow_state] || "var(--acc)" }}
                aria-hidden="true"
              />
              <span className="mono">{protocol.numero}</span>
            </button>
            <button
              className="protocol-tab-close"
              type="button"
              aria-label={`Fechar janela do protocolo ${protocol.numero}`}
              onClick={() => closeProtocolTab(protocol.numero)}
            >
              ×
            </button>
          </div>
        ))}
      </div>

      <div
        id="protocol-list-panel"
        className="card protocol-tab-panel"
        role="tabpanel"
        aria-labelledby="protocol-list-tab"
        hidden={activeProtocolNumber !== null}
      >
        <div className="card-hd">
          <div>
            <div className="card-title">
              {fArquivados === "arquivados" ? "Protocolos arquivados" : (meus ? "Meus protocolos" : "Protocolos")}
            </div>
            <div className="card-sub">
              {data.total} registro(s)
              {shouldSplitAdminSector && (
                <> · Priorizando seu setor ({deptoLabel(deptosByKey, adminDept)})</>
              )}
            </div>
          </div>
          <div className="filters">
            <button
              className="btn btn-ghost btn-sm"
              onClick={exportarCsv}
              disabled={exporting || loading || data.total === 0}
            >
              {exporting ? "Exportando…" : "Exportar CSV"}
            </button>
            {canCreate && (
              <button className="btn btn-primary btn-sm" onClick={() => setNovo(true)}>
                + Novo protocolo
              </button>
            )}
          </div>
        </div>

        <div className="protocol-toolbar">
          <div className="protocol-toolbar-row">
            <div className="segmented-pills" role="group" aria-label="Visualização de arquivo">
              <button
                type="button"
                className={`segmented-pill ${fArquivados === "ativos" ? "active" : ""}`}
                onClick={() => setFArquivados("ativos")}
              >
                Ativos
              </button>
              <button
                type="button"
                className={`segmented-pill ${fArquivados === "arquivados" ? "active" : ""}`}
                onClick={() => setFArquivados("arquivados")}
              >
                Arquivados
              </button>
            </div>
            <button
              type="button"
              className={`btn btn-sm ${meus ? "btn-primary" : "btn-ghost"}`}
              aria-pressed={meus}
              onClick={() => setMeus((value) => !value)}
            >
              Meus
            </button>
            <button
              type="button"
              className={`btn btn-sm ${fAtrasados ? "btn-primary" : "btn-ghost"}`}
              aria-pressed={fAtrasados}
              onClick={() => setFAtrasados((value) => !value)}
            >
              Atrasados
            </button>
          </div>

          <div className="protocol-toolbar-row">
            <input
              className="input protocol-search"
              type="search"
              placeholder="Buscar por número ou descrição…"
              value={busca}
              onChange={(e) => setBusca(e.target.value)}
            />
            <select className="select" value={fDepto} onChange={(e) => setFDepto(e.target.value)}>
              <option value="">Todos os setores</option>
              {deptos.map((d) => <option key={d.chave} value={d.chave}>{d.nome}</option>)}
            </select>
            <select
              className="select"
              aria-label="Filtrar por estado"
              value={fEstado}
              onChange={(e) => setFEstado(e.target.value)}
            >
              <option value="">Todos os estados</option>
              {WORKFLOW_STATES.map((state) => <option key={state} value={state}>{state}</option>)}
              <option value="Cancelado">Cancelado</option>
            </select>
            <select
              className="select"
              aria-label="Ordenar protocolos"
              value={ordenacao}
              onChange={(event) => setOrdenacao(event.target.value)}
            >
              <option value="atualizacao">Mais recentes</option>
              <option value="sla">SLA mais próximo</option>
            </select>
          </div>
        </div>

        {loading && data.items.length === 0 ? (
          <div className="loading-line">Carregando…</div>
        ) : data.items.length === 0 ? (
          <div className="empty">
            <div className="empty-icon">{fArquivados === "arquivados" ? "📦" : "📋"}</div>
            <div className="empty-text">
              {fArquivados === "arquivados"
                ? "Nenhum protocolo arquivado encontrado."
                : "Nenhum protocolo encontrado com os filtros atuais."}
            </div>
          </div>
        ) : shouldSplitAdminSector ? (
          <div>
            <div className="sector-group-hd sector-group-hd-own">
              <span>Meu setor · {deptoLabel(deptosByKey, adminDept)}</span>
              <span className="sector-group-count">{ownSectorItems.length}</span>
            </div>
            {ownSectorItems.length > 0 ? (
              <ProtocolTable items={ownSectorItems} {...tableSharedProps} />
            ) : (
              <div className="sector-group-empty">
                Nenhum protocolo do seu setor neste filtro.
              </div>
            )}

            {otherSectorItems.length > 0 && (
              <>
                <div className="sector-group-hd">
                  <span>Demais setores</span>
                  <span className="sector-group-count">{otherSectorItems.length}</span>
                </div>
                <ProtocolTable items={otherSectorItems} {...tableSharedProps} />
              </>
            )}
          </div>
        ) : (
          <ProtocolTable items={data.items} {...tableSharedProps} />
        )}

        {data.total > PAGE_SIZE && (
          <div className="pager">
            <span>Página {page + 1} de {pages}</span>
            <div className="pager-btns">
              <button className="btn btn-ghost btn-sm" disabled={page === 0} onClick={() => setPage((p) => p - 1)}>
                ← Anterior
              </button>
              <button className="btn btn-ghost btn-sm" disabled={page + 1 >= pages} onClick={() => setPage((p) => p + 1)}>
                Próxima →
              </button>
            </div>
          </div>
        )}
      </div>

      {protocolTabs.map((protocol) => (
        <div
          className="protocol-tab-panel"
          id={`protocol-panel-${protocol.numero}`}
          role="tabpanel"
          aria-labelledby={`protocol-tab-${protocol.numero}`}
          hidden={activeProtocolNumber !== protocol.numero}
          key={protocol.numero}
        >
          <ProtocolDetail
            proto={protocol}
            deptosByKey={deptosByKey}
            canUpdate={canUpdate && (isAdmin || user?.departamento_chave === protocol.departamento_chave)}
            canComment={canUpdate || canCreate}
            canReadMemory={permissions.includes("memoria.read")}
            canWriteMemory={permissions.includes("memoria.write")}
            onClose={() => closeProtocolTab(protocol.numero)}
            onSaved={updateProtocolTab}
            onToggleArchive={() => toggleArchive(protocol)}
            archiving={archivingNumber === protocol.numero}
          />
        </div>
      ))}

      {novo && canCreate && (
        <NewProtocolModal
          deptos={deptos}
          user={user}
          isAdmin={isAdmin}
          onClose={() => setNovo(false)}
          onCreated={() => { setNovo(false); onChanged(); }}
        />
      )}
    </>
  );
}
