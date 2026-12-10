import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { api } from "../api";
import Modal from "../components/Modal";
import { useToast } from "../components/Toasts";
import {
  StatusBadge,
  TRIGGER_LABELS,
  WORKFLOW_STATES,
  WORKFLOW_TRANSITIONS,
  WorkflowStateBadge,
  deptoLabel,
  fmtDate,
  formatBytes,
  readFileAsDataUrl,
  useDebounced,
} from "../utils";

const PAGE_SIZE = 25;
const HISTORY_PAGE_SIZE = 20;
const MAX_COMMENT_FILES = 5;
const MAX_COMMENT_FILE_BYTES = 5 * 1024 * 1024;
const ALLOWED_COMMENT_MIME = new Set([
  "application/pdf",
  "image/png",
  "image/jpeg",
  "image/webp",
  "image/gif",
]);

const STATE_DOT_COLOR = {
  ABERTO: "var(--amb)",
  AGUARDANDO_DADO: "var(--pur)",
  EM_EXECUCAO: "var(--acc)",
  BLOQUEADO: "var(--red)",
  CONCLUIDO: "var(--grn)",
};

function isProtocolClosed(p) {
  return (
    p.workflow_state === "CONCLUIDO"
    || p.status === "Resolvido"
    || p.status === "Cancelado"
  );
}

function belongsToDepartment(p, deptKey) {
  if (!deptKey) return false;
  return (
    p.departamento_chave === deptKey
    || p.departamento_origem_chave === deptKey
    || p.departamento_proximo_chave === deptKey
  );
}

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

  function renderTable(items) {
    return (
      <table style={{ opacity: loading ? 0.6 : 1 }}>
        <thead>
          <tr>
            <th>Protocolo</th>
            <th>Fluxo</th>
            <th>Responsável</th>
            <th>Estado</th>
            <th>Prazo / Atualização</th>
            <th style={{ width: 150 }}></th>
          </tr>
        </thead>
        <tbody>
          {items.map((p) => {
            const closed = isProtocolClosed(p);
            const late = !closed && p.sla_due_at && new Date(p.sla_due_at) < new Date();
            return (
              <tr key={p.numero} className="protocol-row" onClick={() => openProtocolTab(p)}>
                <td>
                  <div className="cell-primary">
                    <span className="mono">{p.numero}</span>
                    {p.critico && <span className="critical-tag">Crítico</span>}
                    {p.arquivado && <span className="trigger-pill">Arquivado</span>}
                  </div>
                  <div className="protocol-desc-preview">{p.descricao || "Sem descrição"}</div>
                </td>
                <td>
                  <span className="depto-tag">
                    {deptoLabel(deptosByKey, p.departamento_origem_chave)} → {deptoLabel(deptosByKey, p.departamento_chave)}
                  </span>
                  <div className="cell-sub">Por {p.criado_por_nome || "—"}</div>
                </td>
                <td>
                  <span style={{ color: p.responsavel_nome ? "var(--t)" : "var(--t3)" }}>
                    {p.responsavel_nome || "Sem atribuição"}
                  </span>
                </td>
                <td>
                  {p.status === "Cancelado"
                    ? <StatusBadge status="Cancelado" />
                    : <WorkflowStateBadge state={p.workflow_state} />}
                </td>
                <td>
                  <div>
                    {p.sla_due_at ? (
                      closed ? <span className="cell-sub">Encerrado</span> : (
                        late
                          ? <span className="sla-late">{p.escalonado_em ? "Escalonado" : "Atrasado"}</span>
                          : <span>{fmtDate(p.sla_due_at)}</span>
                      )
                    ) : (p.escalonado_em ? <span className="sla-late">Escalonado</span> : <span className="cell-sub">Sem SLA</span>)}
                  </div>
                  <div className="cell-sub">Atu. {fmtDate(p.atualizado_em)}</div>
                </td>
                <td onClick={(event) => event.stopPropagation()}>
                  <div className="row-actions">
                    <button
                      type="button"
                      className="btn btn-ghost btn-sm"
                      onClick={() => openProtocolTab(p)}
                    >
                      Abrir
                    </button>
                    {canArchiveProtocol(p) && (
                      <button
                        type="button"
                        className="btn btn-ghost btn-sm"
                        disabled={archivingNumber === p.numero}
                        title={p.arquivado ? "Restaurar do arquivo" : "Arquivar protocolo encerrado"}
                        onClick={() => toggleArchive(p)}
                      >
                        {archivingNumber === p.numero
                          ? "…"
                          : p.arquivado ? "Restaurar" : "Arquivar"}
                      </button>
                    )}
                  </div>
                </td>
              </tr>
            );
          })}
        </tbody>
      </table>
    );
  }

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
              renderTable(ownSectorItems)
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
                {renderTable(otherSectorItems)}
              </>
            )}
          </div>
        ) : (
          renderTable(data.items)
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
          <DetalheProtocolo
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
        <ModalNovo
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

function DetalheProtocolo({
  proto,
  deptosByKey,
  canUpdate,
  canComment,
  canReadMemory,
  canWriteMemory,
  onClose,
  onSaved,
  onToggleArchive,
  archiving,
}) {
  const toast = useToast();
  const [innerTab, setInnerTab] = useState("fluxo");
  const [descricao, setDescricao] = useState(proto.descricao || "");
  const [responsavelId, setResponsavelId] = useState(String(proto.responsavel_user_id ?? ""));
  const [responsaveis, setResponsaveis] = useState([]);
  const [mentionUsers, setMentionUsers] = useState([]);
  const [selectedMentions, setSelectedMentions] = useState([]);
  const [mentionQuery, setMentionQuery] = useState(null);
  const [historico, setHistorico] = useState([]);
  const [historyPage, setHistoryPage] = useState(0);
  const [historyHasMore, setHistoryHasMore] = useState(false);
  const [historyLoading, setHistoryLoading] = useState(true);
  const [historyError, setHistoryError] = useState("");
  const [comentario, setComentario] = useState("");
  const [historyKey, setHistoryKey] = useState(0);
  const [saving, setSaving] = useState(false);
  const [confirmarCancelamento, setConfirmarCancelamento] = useState(false);
  const [motivoWorkflow, setMotivoWorkflow] = useState("");
  const [intencaoSelecionada, setIntencaoSelecionada] = useState("");
  const [mensagemIntencao, setMensagemIntencao] = useState("");
  const [ultimoSnapshot, setUltimoSnapshot] = useState(null);
  const [pendingFiles, setPendingFiles] = useState([]);
  const [previewAttachment, setPreviewAttachment] = useState(null);
  const [loadingAttachmentId, setLoadingAttachmentId] = useState(null);
  const commentRef = useRef(null);
  const fileInputRef = useRef(null);

  useEffect(() => () => {
    if (previewAttachment?.url) URL.revokeObjectURL(previewAttachment.url);
  }, [previewAttachment]);

  useEffect(() => {
    setDescricao(proto.descricao || "");
    setResponsavelId(String(proto.responsavel_user_id ?? ""));
  }, [proto.descricao, proto.responsavel_user_id, proto.workflow_state]);

  useEffect(() => {
    if (!canUpdate) return;
    api.get(`/protocolos/responsaveis-disponiveis?departamento=${encodeURIComponent(proto.departamento_chave)}`)
      .then(setResponsaveis)
      .catch((e) => toast(e.message, "error"));
  }, [canUpdate, proto.departamento_chave, toast]);

  useEffect(() => {
    const controller = new AbortController();
    const params = new URLSearchParams({
      limit: String(HISTORY_PAGE_SIZE + 1),
      offset: String(historyPage * HISTORY_PAGE_SIZE),
    });
    setHistoryLoading(true);
    setHistoryError("");
    api.get(
      `/protocolos/${encodeURIComponent(proto.numero)}/historico?${params}`,
      { signal: controller.signal },
    )
      .then((items) => {
        setHistorico(items.slice(0, HISTORY_PAGE_SIZE));
        setHistoryHasMore(items.length > HISTORY_PAGE_SIZE);
      })
      .catch((error) => {
        if (error.name === "AbortError") return;
        setHistoryError(error.message);
        toast(error.message, "error");
      })
      .finally(() => {
        if (!controller.signal.aborted) setHistoryLoading(false);
      });
    return () => controller.abort();
  }, [proto.numero, historyKey, historyPage, toast]);

  useEffect(() => {
    setHistoryPage(0);
  }, [proto.numero]);

  useEffect(() => {
    if (!canReadMemory) return undefined;
    const ctrl = new AbortController();
    api.get(
      `/memoria/contexto?scope_type=protocolo&scope_id=${encodeURIComponent(proto.numero)}`,
      { signal: ctrl.signal },
    )
      .then((ctx) => setUltimoSnapshot(ctx.ultimo_snapshot || null))
      .catch(() => {});
    return () => ctrl.abort();
  }, [canReadMemory, proto.numero, historyKey]);

  useEffect(() => {
    if (!canComment) return;
    api.get(`/protocolos/${proto.numero}/mencionaveis`)
      .then(setMentionUsers)
      .catch((e) => toast(e.message, "error"));
  }, [canComment, proto.numero, toast]);

  function atualizarComentario(event) {
    const value = event.target.value;
    const cursor = event.target.selectionStart;
    const prefix = value.slice(0, cursor);
    const atIndex = prefix.lastIndexOf("@");
    const charBefore = atIndex > 0 ? prefix[atIndex - 1] : "";
    const query = atIndex >= 0 && (!charBefore || /\s/.test(charBefore))
      ? prefix.slice(atIndex + 1)
      : null;
    setComentario(value);
    setSelectedMentions((current) => current.filter(
      (mentioned) => value.toLocaleLowerCase().includes(`@${mentioned.nome}`.toLocaleLowerCase()),
    ));
    setMentionQuery(query !== null && !/\s/.test(query) ? query.toLocaleLowerCase() : null);
  }

  function inserirMencao(user) {
    const input = commentRef.current;
    const cursor = input?.selectionStart ?? comentario.length;
    const prefix = comentario.slice(0, cursor);
    const atIndex = prefix.lastIndexOf("@");
    const charBefore = atIndex > 0 ? prefix[atIndex - 1] : "";
    const start = atIndex >= 0 && (!charBefore || /\s/.test(charBefore))
      ? atIndex
      : cursor;
    const insertion = `@${user.nome} `;
    const updated = `${comentario.slice(0, start)}${insertion}${comentario.slice(cursor)}`;
    setComentario(updated);
    setSelectedMentions((current) => (
      current.some((mentioned) => mentioned.id === user.id)
        ? current
        : [...current, user]
    ));
    setMentionQuery(null);
    requestAnimationFrame(() => {
      input?.focus();
      const position = start + insertion.length;
      input?.setSelectionRange(position, position);
    });
  }

  const mentionSuggestions = mentionQuery === null
    ? []
    : mentionUsers
      .filter((user) => (
        user.nome.toLocaleLowerCase().includes(mentionQuery)
        || user.email.toLocaleLowerCase().includes(mentionQuery)
      ))
      .slice(0, 6);

  const hasFieldChanges = (
    descricao !== (proto.descricao || "")
    || responsavelId !== String(proto.responsavel_user_id ?? "")
  );

  async function salvarCampos() {
    const body = {};
    if (descricao !== (proto.descricao || "")) body.descricao = descricao;
    if (responsavelId !== String(proto.responsavel_user_id ?? "")) {
      body.responsavel_user_id = responsavelId ? Number(responsavelId) : null;
    }
    if (body.descricao !== undefined && !descricao.trim()) {
      toast("A descrição do protocolo não pode ficar vazia.", "error");
      return;
    }
    if (!Object.keys(body).length) return;
    await persistirPatch(body);
  }

  async function persistirPatch(body) {
    setConfirmarCancelamento(false);
    setSaving(true);
    try {
      const updated = await api.patch(`/protocolos/${proto.numero}`, body);
      if (updated && updated.executado === false && updated.aprovacao_pendente) {
        toast(updated.mensagem || "Enviado para aprovação humana.", "info");
        setHistoryKey((key) => key + 1);
        onSaved(updated.protocolo || proto);
      } else {
        toast("Protocolo atualizado");
        setHistoryKey((key) => key + 1);
        onSaved(updated);
      }
    } catch (e) {
      toast(e.message, "error");
    } finally {
      setSaving(false);
    }
  }

  async function transicionarWorkflow(paraEstado) {
    setSaving(true);
    try {
      const result = await api.post(`/protocolos/${proto.numero}/transicoes`, {
        para_estado: paraEstado,
        motivo: motivoWorkflow.trim() || null,
        trigger_type: "user",
      });
      setMotivoWorkflow("");
      setHistoryPage(0);
      setHistoryKey((key) => key + 1);
      if (result.executado === false && result.aprovacao_pendente) {
        toast(result.mensagem || "Solicitação enviada para aprovação humana.", "info");
      } else {
        toast(result.mensagem || `Estado alterado para ${paraEstado}`);
      }
      onSaved(result.protocolo);
    } catch (e) {
      toast(e.message, "error");
    } finally {
      setSaving(false);
    }
  }

  async function executarIntencao(event) {
    event.preventDefault();
    if (!intencaoSelecionada && !mensagemIntencao.trim()) {
      toast("Selecione uma intenção ou informe um texto para classificação.", "error");
      return;
    }
    setSaving(true);
    try {
      const result = await api.post(`/protocolos/${proto.numero}/intencao`, {
        intencao: intencaoSelecionada || null,
        mensagem: mensagemIntencao.trim() || null,
        trigger_type: "ia",
        motivo: mensagemIntencao.trim() || null,
      });
      setMensagemIntencao("");
      setHistoryPage(0);
      setHistoryKey((key) => key + 1);
      toast(
        result.mensagem || `Intenção ${result.intencao_detectada} processada.`,
        result.executado ? "success" : "info",
      );
      onSaved(result.protocolo);
    } catch (e) {
      toast(e.message, "error");
    } finally {
      setSaving(false);
    }
  }

  async function gerarSnapshotProtocolo() {
    setSaving(true);
    try {
      const snap = await api.post("/memoria/snapshots", {
        scope_type: "protocolo",
        scope_id: proto.numero,
        gatilho: "manual",
        limpar_curto_prazo: true,
      });
      setUltimoSnapshot(snap);
      toast(`Snapshot #${snap.id} gerado para retomada rápida.`);
    } catch (error) {
      toast(error.message, "error");
    } finally {
      setSaving(false);
    }
  }

  async function anexarArquivos(fileList) {
    const incoming = Array.from(fileList || []);
    if (!incoming.length) return;
    if (pendingFiles.length + incoming.length > MAX_COMMENT_FILES) {
      toast(`Máximo de ${MAX_COMMENT_FILES} arquivos por comentário.`, "error");
      return;
    }
    const prepared = [];
    for (const file of incoming) {
      const mime = (file.type || "").toLowerCase();
      if (!ALLOWED_COMMENT_MIME.has(mime)) {
        toast(`"${file.name}" não é suportado. Envie apenas PDF ou imagens (PNG, JPG, WebP, GIF).`, "error");
        continue;
      }
      if (file.size > MAX_COMMENT_FILE_BYTES) {
        toast(`"${file.name}" excede o limite de 5 MB.`, "error");
        continue;
      }
      try {
        const dataUrl = await readFileAsDataUrl(file);
        prepared.push({
          id: `${Date.now()}-${Math.random().toString(36).slice(2, 8)}`,
          nome_arquivo: file.name || (mime === "application/pdf" ? "documento.pdf" : "imagem.png"),
          content_type: mime,
          tamanho_bytes: file.size,
          conteudo_base64: dataUrl,
          isImage: mime.startsWith("image/"),
        });
      } catch (error) {
        toast(error.message, "error");
      }
    }
    if (prepared.length) {
      setPendingFiles((current) => [...current, ...prepared].slice(0, MAX_COMMENT_FILES));
    }
  }

  function handlePasteFiles(event) {
    const items = Array.from(event.clipboardData?.items || []);
    const files = items
      .filter((item) => item.kind === "file")
      .map((item) => item.getAsFile())
      .filter(Boolean);
    if (files.length) {
      anexarArquivos(files);
    }
  }

  async function abrirAnexo(anexo, download = false) {
    setLoadingAttachmentId(anexo.id);
    try {
      const urlPath = `/protocolos/${encodeURIComponent(proto.numero)}/anexos/${anexo.id}${download ? "?download=true" : ""}`;
      const blob = await api.blob(urlPath);
      const objectUrl = URL.createObjectURL(blob);
      if (download) {
        const link = document.createElement("a");
        link.href = objectUrl;
        link.download = anexo.nome_arquivo;
        link.click();
        window.setTimeout(() => URL.revokeObjectURL(objectUrl), 1500);
        return;
      }
      setPreviewAttachment((prev) => {
        if (prev?.url) URL.revokeObjectURL(prev.url);
        return { ...anexo, url: objectUrl };
      });
    } catch (error) {
      toast(error.message, "error");
    } finally {
      setLoadingAttachmentId(null);
    }
  }

  function fecharPreview() {
    setPreviewAttachment((prev) => {
      if (prev?.url) URL.revokeObjectURL(prev.url);
      return null;
    });
  }

  async function adicionarComentario() {
    if (!comentario.trim() && pendingFiles.length === 0) return;
    setSaving(true);
    try {
      const mencoesUserIds = selectedMentions
        .filter((mentioned) => comentario.toLocaleLowerCase().includes(
          `@${mentioned.nome}`.toLocaleLowerCase(),
        ))
        .map((mentioned) => mentioned.id);
      await api.post(`/protocolos/${proto.numero}/comentarios`, {
        comentario,
        mencoes_user_ids: mencoesUserIds,
        anexos: pendingFiles.map((file) => ({
          nome_arquivo: file.nome_arquivo,
          content_type: file.content_type,
          conteudo_base64: file.conteudo_base64,
        })),
      });
      setComentario("");
      setSelectedMentions([]);
      setPendingFiles([]);
      setHistoryPage(0);
      setHistoryKey((key) => key + 1);
      toast(pendingFiles.length ? "Comentário e anexo(s) adicionados" : "Comentário interno adicionado");
    } catch (e) {
      toast(e.message, "error");
    } finally {
      setSaving(false);
    }
  }

  const eventLabels = {
    created: "Protocolo criado",
    status_changed: "Status alterado",
    workflow_transition: "Estado alterado",
    description_updated: "Descrição atualizada",
    assigned: "Responsável atribuído",
    unassigned: "Responsável removido",
    department_handoff: "Encaminhado de setor",
    comment: "Comentário interno",
    approval_requested: "Aprovação solicitada",
    approval_approved: "Aprovação concedida",
    approval_rejected: "Aprovação rejeitada",
    external_notification_sent: "Notificação externa",
    sla_warning: "Alerta pré-SLA",
    sla_escalated: "Escalonamento SLA",
    protocol_stalled: "Protocolo parado",
    criticality_changed: "Criticidade alterada",
    archived: "Protocolo arquivado",
    unarchived: "Protocolo restaurado",
  };

  const currentWorkflowState = proto.workflow_state || "ABERTO";
  const nextStates = WORKFLOW_TRANSITIONS[currentWorkflowState] || [];
  const closed = isProtocolClosed(proto);

  return (
    <div className="card protocol-detail-page">
      <div className="protocol-detail-header">
        <div style={{ display: "flex", alignItems: "center", gap: 10, flexWrap: "wrap" }}>
          <div className="card-title">
            Protocolo <span className="mono">{proto.numero}</span>
          </div>
          {proto.status === "Cancelado"
            ? <StatusBadge status="Cancelado" />
            : <WorkflowStateBadge state={currentWorkflowState} />}
          {proto.critico && <span className="critical-tag">Crítico</span>}
          {proto.arquivado && <span className="trigger-pill">Arquivado</span>}
        </div>
        <div className="protocol-detail-actions">
          {canUpdate && hasFieldChanges && (
            <button className="btn btn-primary btn-sm" onClick={salvarCampos} disabled={saving}>
              {saving ? "Salvando…" : "Salvar alterações"}
            </button>
          )}
          {canUpdate && closed && (
            <button
              type="button"
              className="btn btn-ghost btn-sm"
              onClick={onToggleArchive}
              disabled={archiving || saving}
            >
              {archiving ? "…" : proto.arquivado ? "Restaurar do arquivo" : "Arquivar"}
            </button>
          )}
          <button className="btn btn-ghost btn-sm" onClick={onClose} disabled={saving}>
            Fechar janela
          </button>
        </div>
      </div>

      <div className="protocol-detail-content">
        {confirmarCancelamento && (
          <div className="api-banner" role="alert" style={{ justifyContent: "space-between", flexWrap: "wrap" }}>
            <span>Confirma o cancelamento deste protocolo? O histórico será preservado.</span>
            <div className="filters">
              <button className="btn btn-ghost btn-sm" onClick={() => setConfirmarCancelamento(false)} disabled={saving}>
                Voltar
              </button>
              <button
                className="btn btn-danger btn-sm"
                onClick={() => persistirPatch({ status: "Cancelado" })}
                disabled={saving}
              >
                {saving ? "Cancelando…" : "Confirmar cancelamento"}
              </button>
            </div>
          </div>
        )}

        <section className="protocol-detail-fields">
          <div className="meta-grid">
            <div className="meta-item">
              <span className="dk">Fluxo de setores</span>
              <span className="dv">
                {deptoLabel(deptosByKey, proto.departamento_origem_chave)} →{" "}
                <strong>{deptoLabel(deptosByKey, proto.departamento_chave)}</strong>
                {proto.departamento_proximo_chave && (
                  <> → {deptoLabel(deptosByKey, proto.departamento_proximo_chave)}</>
                )}
              </span>
            </div>
            <div className="meta-item">
              <span className="dk">Aberto por</span>
              <span className="dv">{proto.criado_por_nome || "—"}</span>
            </div>
            <div className="meta-item">
              <span className="dk">Prioridade / Modelo</span>
              <span className="dv" style={{ display: "flex", alignItems: "center", gap: 6, flexWrap: "wrap" }}>
                <span className={`badge ${
                  proto.prioridade === "critica" ? "b-red"
                    : proto.prioridade === "alta" ? "b-amb"
                      : proto.prioridade === "baixa" ? "b-gray"
                        : "b-acc"
                }`}>
                  <span className="bd" />
                  {(proto.prioridade || "normal").toUpperCase()}
                </span>
                {proto.modelo_nome && (
                  <span className="trigger-pill">{proto.modelo_nome}</span>
                )}
              </span>
            </div>
            <div className="meta-item">
              <span className="dk">Abertura / Atualização</span>
              <span className="dv">{fmtDate(proto.criado_em)} · {fmtDate(proto.atualizado_em)}</span>
            </div>
            <div className="meta-item">
              <span className="dk">SLA</span>
              <span className="dv">
                {proto.sla_due_at ? (
                  closed ? "Encerrado" : (
                    new Date(proto.sla_due_at) < new Date()
                      ? <span className="sla-late">{proto.escalonado_em ? "Escalonado" : "Atrasado"} ({fmtDate(proto.sla_due_at)})</span>
                      : fmtDate(proto.sla_due_at)
                  )
                ) : "Não configurado"}
              </span>
            </div>
          </div>

          {proto.dados_formulario && Object.keys(proto.dados_formulario).length > 0 && (
            <div className="card" style={{ marginTop: 12, padding: "12px 14px", background: "var(--bg3)" }}>
              <div className="fl" style={{ marginBottom: 8 }}>
                Dados do modelo {proto.modelo_nome ? `· ${proto.modelo_nome}` : ""}
              </div>
              <div className="meta-grid">
                {Object.entries(proto.dados_formulario).map(([k, v]) => (
                  <div key={k} className="meta-item">
                    <span className="dk">{k.replace(/_/g, " ")}</span>
                    <span className="dv" style={{ whiteSpace: "pre-wrap" }}>{String(v)}</span>
                  </div>
                ))}
              </div>
            </div>
          )}

          <div className="fg" style={{ marginTop: 14 }}>
            <label className="fl" htmlFor={`resp-${proto.numero}`}>Responsável</label>
            {canUpdate ? (
              <select
                id={`resp-${proto.numero}`}
                className="fs"
                value={responsavelId}
                onChange={(e) => setResponsavelId(e.target.value)}
              >
                <option value="">Sem atribuição</option>
                {proto.responsavel_user_id && !responsaveis.some((a) => a.id === proto.responsavel_user_id) && (
                  <option value={proto.responsavel_user_id}>{proto.responsavel_nome || "Usuário atual (inativo)"}</option>
                )}
                {responsaveis.map((r) => <option key={r.id} value={r.id}>{r.nome}</option>)}
              </select>
            ) : (
              <div className="dv">{proto.responsavel_nome || "Sem atribuição"}</div>
            )}
          </div>

          <div className="fg">
            <label className="fl" htmlFor={`desc-${proto.numero}`}>Descrição</label>
            {canUpdate ? (
              <textarea
                id={`desc-${proto.numero}`}
                className="ft"
                maxLength={10000}
                value={descricao}
                onChange={(event) => setDescricao(event.target.value)}
              />
            ) : (
              <div className="dv" style={{ whiteSpace: "pre-wrap" }}>{proto.descricao}</div>
            )}
          </div>

          {proto.bloqueio_motivo && (
            <div className="queue-handoff-hint">
              <strong>Motivo atual:</strong> {proto.bloqueio_motivo}
            </div>
          )}

          <div className="inner-tabs" role="tablist" aria-label="Controles do protocolo">
            <button
              type="button"
              role="tab"
              aria-selected={innerTab === "fluxo"}
              className={`inner-tab ${innerTab === "fluxo" ? "active" : ""}`}
              onClick={() => setInnerTab("fluxo")}
            >
              Fluxo & Estado
            </button>
            {canUpdate && (
              <button
                type="button"
                role="tab"
                aria-selected={innerTab === "ia"}
                className={`inner-tab ${innerTab === "ia" ? "active" : ""}`}
                onClick={() => setInnerTab("ia")}
              >
                IA / Intenção
              </button>
            )}
            {canReadMemory && (
              <button
                type="button"
                role="tab"
                aria-selected={innerTab === "resumo"}
                className={`inner-tab ${innerTab === "resumo" ? "active" : ""}`}
                onClick={() => setInnerTab("resumo")}
              >
                Resumo
              </button>
            )}
          </div>

          {innerTab === "fluxo" && (
            <div className="workflow-box" style={{ marginTop: 0 }}>
              {proto.departamento_proximo_chave && canUpdate && !closed && (
                <div className="card-sub">
                  Ao concluir esta etapa, o protocolo segue automaticamente para{" "}
                  <strong>{deptoLabel(deptosByKey, proto.departamento_proximo_chave)}</strong>.
                </div>
              )}
              {!canUpdate ? (
                <div className="card-sub">Somente o setor de destino pode alterar o estado deste protocolo.</div>
              ) : nextStates.length === 0 ? (
                <div style={{ display: "flex", alignItems: "center", justifyContent: "space-between", gap: 10, flexWrap: "wrap" }}>
                  <span className="card-sub">Protocolo encerrado ({currentWorkflowState}).</span>
                  <button
                    type="button"
                    className="btn btn-ghost btn-sm"
                    onClick={onToggleArchive}
                    disabled={archiving || saving}
                  >
                    {archiving ? "…" : proto.arquivado ? "Restaurar do arquivo" : "Arquivar protocolo"}
                  </button>
                </div>
              ) : (
                <>
                  <input
                    className="fi"
                    type="text"
                    maxLength={500}
                    placeholder="Motivo da transição (opcional)…"
                    value={motivoWorkflow}
                    onChange={(event) => setMotivoWorkflow(event.target.value)}
                  />
                  <div className="workflow-actions">
                    {nextStates.map((nextState) => (
                      <button
                        key={nextState}
                        type="button"
                        className={`btn btn-sm ${nextState === "CONCLUIDO" ? "btn-primary" : "btn-ghost"}`}
                        disabled={saving}
                        onClick={() => transicionarWorkflow(nextState)}
                      >
                        → {nextState}
                        {nextState === "CONCLUIDO" && proto.critico ? " (aprovação)" : ""}
                      </button>
                    ))}
                    <button
                      type="button"
                      className="btn btn-danger btn-sm"
                      style={{ marginLeft: "auto" }}
                      disabled={saving}
                      onClick={() => setConfirmarCancelamento(true)}
                    >
                      Cancelar
                    </button>
                  </div>
                </>
              )}
            </div>
          )}

          {innerTab === "ia" && canUpdate && (
            <form className="workflow-box" style={{ marginTop: 0 }} onSubmit={executarIntencao}>
              <div className="card-sub">
                A IA classifica a intenção e o servidor valida e executa a regra determinística.
              </div>
              <select
                className="fs"
                aria-label="Intenção classificada"
                value={intencaoSelecionada}
                onChange={(event) => setIntencaoSelecionada(event.target.value)}
              >
                <option value="">Classificar automaticamente pelo texto</option>
                <option value="iniciar_atendimento">iniciar_atendimento → EM_EXECUCAO</option>
                <option value="solicitar_dados">solicitar_dados → AGUARDANDO_DADO</option>
                <option value="fornecer_dados">fornecer_dados → EM_EXECUCAO</option>
                <option value="bloquear">bloquear → BLOQUEADO</option>
                <option value="desbloquear">desbloquear → EM_EXECUCAO</option>
                <option value="reabrir">reabrir → ABERTO</option>
                <option value="concluir">concluir → CONCLUIDO</option>
                <option value="notificar_externo">notificar_externo → Aprovação humana</option>
              </select>
              <div style={{ display: "flex", gap: 8 }}>
                <input
                  className="fi"
                  type="text"
                  placeholder="Mensagem ou contexto…"
                  value={mensagemIntencao}
                  onChange={(event) => setMensagemIntencao(event.target.value)}
                />
                <button className="btn btn-primary btn-sm" type="submit" disabled={saving}>
                  Executar
                </button>
              </div>
            </form>
          )}

          {innerTab === "resumo" && canReadMemory && (
            <div className="workflow-box" style={{ marginTop: 0 }}>
              <div className="workflow-box-title">
                <span>Último snapshot estruturado</span>
                {canWriteMemory && (
                  <button
                    type="button"
                    className="btn btn-ghost btn-sm"
                    disabled={saving}
                    onClick={gerarSnapshotProtocolo}
                  >
                    Gerar snapshot
                  </button>
                )}
              </div>
              {!ultimoSnapshot ? (
                <div className="card-sub">
                  Nenhum snapshot ainda. Ao pausar ou encerrar o protocolo, o resumo é gerado automaticamente.
                </div>
              ) : (
                <div style={{ display: "grid", gap: 8, fontSize: 12.5 }}>
                  <div style={{ color: "var(--t)" }}>{ultimoSnapshot.resumo}</div>
                  {ultimoSnapshot.decisoes.length > 0 && (
                    <div><strong>Decisões:</strong> {ultimoSnapshot.decisoes.slice(0, 3).join(" · ")}</div>
                  )}
                  {ultimoSnapshot.pendencias.length > 0 && (
                    <div><strong>Pendências:</strong> {ultimoSnapshot.pendencias.join(" · ")}</div>
                  )}
                  {ultimoSnapshot.proximos_passos.length > 0 && (
                    <div><strong>Próximos passos:</strong> {ultimoSnapshot.proximos_passos.slice(0, 2).join(" · ")}</div>
                  )}
                </div>
              )}
            </div>
          )}
        </section>

        <section className="protocol-history" aria-busy={historyLoading}>
          <div className="card-title">Histórico e comentários</div>
          {canComment && (
            <div className="protocol-comment-form">
              <div className="mention-input-wrap">
                <textarea
                  ref={commentRef}
                  className="ft"
                  style={{ minHeight: 88 }}
                  maxLength={5000}
                  placeholder="Escreva um comentário interno… Digite @ para mencionar ou cole uma imagem."
                  value={comentario}
                  onChange={atualizarComentario}
                  onPaste={handlePasteFiles}
                />
                {mentionSuggestions.length > 0 && (
                  <div className="mention-suggestions">
                    {mentionSuggestions.map((mentioned) => (
                      <button
                        type="button"
                        key={mentioned.id}
                        onMouseDown={(event) => event.preventDefault()}
                        onClick={() => inserirMencao(mentioned)}
                      >
                        <strong>{mentioned.nome}</strong>
                        <span>{mentioned.departamento_chave || mentioned.email}</span>
                      </button>
                    ))}
                  </div>
                )}
              </div>

              {pendingFiles.length > 0 && (
                <div className="attachment-queue">
                  {pendingFiles.map((file) => (
                    <div className="attachment-chip" key={file.id}>
                      {file.isImage ? (
                        <img className="attachment-thumb" src={file.conteudo_base64} alt={file.nome_arquivo} />
                      ) : (
                        <span className="attachment-pdf-badge" aria-hidden="true">PDF</span>
                      )}
                      <div className="attachment-chip-info">
                        <span className="attachment-chip-name">{file.nome_arquivo}</span>
                        <span className="attachment-chip-size">{formatBytes(file.tamanho_bytes)}</span>
                      </div>
                      <button
                        type="button"
                        className="attachment-chip-remove"
                        aria-label={`Remover ${file.nome_arquivo}`}
                        onClick={() => setPendingFiles((cur) => cur.filter((f) => f.id !== file.id))}
                      >
                        ×
                      </button>
                    </div>
                  ))}
                </div>
              )}

              <div className="comment-actions-row">
                <input
                  ref={fileInputRef}
                  type="file"
                  accept="application/pdf,image/png,image/jpeg,image/webp,image/gif"
                  multiple
                  hidden
                  onChange={(event) => {
                    anexarArquivos(event.target.files);
                    event.target.value = "";
                  }}
                />
                <button
                  type="button"
                  className="btn btn-ghost btn-sm"
                  disabled={saving || pendingFiles.length >= MAX_COMMENT_FILES}
                  onClick={() => fileInputRef.current?.click()}
                >
                  📎 Anexar PDF / imagem
                </button>
                <span className="card-sub" style={{ marginRight: "auto" }}>
                  Até {MAX_COMMENT_FILES} arquivos (máx. 5 MB)
                </span>
                <button
                  className="btn btn-primary btn-sm"
                  onClick={adicionarComentario}
                  disabled={saving || (!comentario.trim() && pendingFiles.length === 0)}
                >
                  {saving ? "Enviando…" : "Comentar"}
                </button>
              </div>
            </div>
          )}

          {historyLoading && historico.length === 0 ? (
            <div className="loading-line">Carregando histórico…</div>
          ) : historyError && historico.length === 0 ? (
            <div className="login-err" role="alert">{historyError}</div>
          ) : historico.length === 0 ? (
            <div className="empty-text">Nenhum registro no histórico.</div>
          ) : (
            <div className="protocol-history-list" style={{ opacity: historyLoading ? 0.6 : 1 }}>
              {historico.map((item) => (
                <article className="protocol-history-item" key={item.id}>
                  <div className="protocol-history-head">
                    <strong>{eventLabels[item.event] || item.event}</strong>
                    <span>{fmtDate(item.created_at)}</span>
                  </div>
                  <div className="protocol-history-meta" style={{ display: "flex", gap: 6, flexWrap: "wrap", alignItems: "center" }}>
                    <span>{item.actor_nome}</span>
                    {item.trigger_type && item.trigger_type !== "user" && (
                      <span className="trigger-pill">
                        {TRIGGER_LABELS[item.trigger_type] || item.trigger_type}
                      </span>
                    )}
                    {(item.from_state || item.to_state) && (
                      <span className="trigger-pill">
                        {item.from_state || "—"} → {item.to_state || "—"}
                      </span>
                    )}
                  </div>
                  {item.comentario && <p className="protocol-comment">{item.comentario}</p>}
                  {Array.isArray(item.anexos) && item.anexos.length > 0 && (
                    <div className="history-attachments">
                      {item.anexos.map((anexo) => {
                        const isPdf = anexo.content_type === "application/pdf";
                        const busy = loadingAttachmentId === anexo.id;
                        return (
                          <div className="attachment-card" key={anexo.id}>
                            <span className={`attachment-kind ${isPdf ? "is-pdf" : "is-img"}`} aria-hidden="true">
                              {isPdf ? "PDF" : "IMG"}
                            </span>
                            <div className="attachment-chip-info">
                              <span className="attachment-chip-name">{anexo.nome_arquivo}</span>
                              <span className="attachment-chip-size">{formatBytes(anexo.tamanho_bytes)}</span>
                            </div>
                            <div className="filters">
                              <button
                                type="button"
                                className="btn btn-ghost btn-sm"
                                disabled={busy}
                                onClick={() => abrirAnexo(anexo, false)}
                              >
                                {busy ? "…" : "Visualizar"}
                              </button>
                              <button
                                type="button"
                                className="btn btn-ghost btn-sm"
                                disabled={busy}
                                onClick={() => abrirAnexo(anexo, true)}
                              >
                                Baixar
                              </button>
                            </div>
                          </div>
                        );
                      })}
                    </div>
                  )}
                  {item.details?.motivo && (
                    <div className="protocol-history-meta">Motivo: {item.details.motivo}</div>
                  )}
                </article>
              ))}
            </div>
          )}

          {(historyPage > 0 || historyHasMore) && (
            <div className="protocol-history-pager">
              <span>Página {historyPage + 1}</span>
              <div className="pager-btns">
                <button
                  className="btn btn-ghost btn-sm"
                  disabled={historyPage === 0 || historyLoading}
                  onClick={() => setHistoryPage((page) => page - 1)}
                >
                  ← Recentes
                </button>
                <button
                  className="btn btn-ghost btn-sm"
                  disabled={!historyHasMore || historyLoading}
                  onClick={() => setHistoryPage((page) => page + 1)}
                >
                  Antigos →
                </button>
              </div>
            </div>
          )}
        </section>
      </div>

      {previewAttachment && (
        <Modal
          title={previewAttachment.nome_arquivo}
          wide
          onClose={fecharPreview}
          footer={<>
            <button
              type="button"
              className="btn btn-ghost btn-sm"
              onClick={() => abrirAnexo(previewAttachment, true)}
            >
              Baixar arquivo
            </button>
            <button type="button" className="btn btn-primary btn-sm" onClick={fecharPreview}>
              Fechar
            </button>
          </>}
        >
          {previewAttachment.content_type === "application/pdf" ? (
            <iframe
              className="attachment-preview-pdf"
              src={previewAttachment.url}
              title={previewAttachment.nome_arquivo}
            />
          ) : (
            <div className="attachment-preview-img-wrap">
              <img
                className="attachment-preview-img"
                src={previewAttachment.url}
                alt={previewAttachment.nome_arquivo}
              />
            </div>
          )}
        </Modal>
      )}
    </div>
  );
}

function ModalNovo({ deptos, user, isAdmin, onClose, onCreated }) {
  const toast = useToast();
  const [f, setF] = useState({
    departamento_origem_chave: user?.departamento_chave || "",
    departamento_chave: "",
    departamento_proximo_chave: "",
    descricao: "",
    prioridade: "normal",
    critico: false,
  });
  const [modelos, setModelos] = useState([]);
  const [selectedModeloId, setSelectedModeloId] = useState("");
  const [formValues, setFormValues] = useState({});
  const [saving, setSaving] = useState(false);
  const [err, setErr] = useState("");
  const set = (k) => (e) => setF((p) => ({ ...p, [k]: e.target.value }));

  const isOwnUserWithoutSector = user?.papel === "user" && !user?.departamento_chave;

  useEffect(() => {
    setSelectedModeloId("");
    setFormValues({});
    if (!f.departamento_chave) {
      setModelos([]);
      return;
    }
    const ctrl = new AbortController();
    api.get(`/protocolos/modelos?departamento=${encodeURIComponent(f.departamento_chave)}`, { signal: ctrl.signal })
      .then(setModelos)
      .catch(() => {
        if (!ctrl.signal.aborted) setModelos([]);
      });
    return () => ctrl.abort();
  }, [f.departamento_chave]);

  const activeModelo = modelos.find((m) => String(m.id) === String(selectedModeloId)) || null;

  function selecionarModelo(idStr) {
    setSelectedModeloId(idStr);
    setFormValues({});
    const tpl = modelos.find((m) => String(m.id) === String(idStr));
    if (tpl) {
      setF((prev) => ({
        ...prev,
        prioridade: tpl.prioridade || "normal",
        critico: tpl.prioridade === "critica",
      }));
    } else {
      setF((prev) => ({ ...prev, prioridade: "normal", critico: false }));
    }
  }

  async function salvar() {
    if ((!isOwnUserWithoutSector && !f.departamento_origem_chave) || !f.departamento_chave) {
      return setErr("Selecione os departamentos necessários.");
    }
    if (!activeModelo && !f.descricao.trim()) {
      return setErr("Informe a descrição da solicitação.");
    }
    if (activeModelo) {
      const missing = (activeModelo.campos || [])
        .filter((c) => c.required && !String(formValues[c.key] ?? "").trim())
        .map((c) => c.label);
      if (missing.length > 0) {
        return setErr(`Preencha os campos obrigatórios: ${missing.join(", ")}.`);
      }
    }
    if (
      (f.departamento_origem_chave && f.departamento_origem_chave === f.departamento_chave)
      || (f.departamento_proximo_chave && f.departamento_proximo_chave === f.departamento_origem_chave)
      || (f.departamento_proximo_chave && f.departamento_proximo_chave === f.departamento_chave)
    ) {
      return setErr("Origem, destino e próximo setor devem ser diferentes.");
    }
    setSaving(true);
    setErr("");
    try {
      const payload = {
        ...f,
        modelo_id: activeModelo ? activeModelo.id : null,
        dados_formulario: activeModelo ? formValues : {},
      };
      if (!isAdmin && !isOwnUserWithoutSector) delete payload.departamento_origem_chave;
      if (!payload.departamento_origem_chave) delete payload.departamento_origem_chave;
      const p = await api.post("/protocolos", payload);
      toast(`Protocolo ${p.numero} criado`);
      onCreated();
    } catch (e) {
      setErr(e.message);
      setSaving(false);
    }
  }

  return (
    <Modal
      title="Novo protocolo"
      onClose={onClose}
      footer={<>
        <button className="btn btn-ghost btn-sm" onClick={onClose}>Cancelar</button>
        <button className="btn btn-primary btn-sm" onClick={salvar} disabled={saving}>{saving ? "Criando…" : "Criar protocolo"}</button>
      </>}
    >
      {err && <div className="login-err" style={{ marginBottom: 14 }}>{err}</div>}
      {isAdmin ? (
        <div className="fg"><label className="fl">Departamento de origem *</label>
          <select className="fs" value={f.departamento_origem_chave} onChange={(event) => {
            const departamento_origem_chave = event.target.value;
            setF((previous) => ({
              ...previous,
              departamento_origem_chave,
              departamento_chave: previous.departamento_chave === departamento_origem_chave ? "" : previous.departamento_chave,
              departamento_proximo_chave: previous.departamento_proximo_chave === departamento_origem_chave
                ? ""
                : previous.departamento_proximo_chave,
            }));
          }}>
            <option value="">Selecione…</option>
            {deptos.map((d) => <option key={d.chave} value={d.chave}>{d.icone} {d.nome}</option>)}
          </select>
        </div>
      ) : (
        <div className="fg"><label className="fl">Departamento de origem</label>
          <div className="fi" aria-readonly="true">{deptos.find((d) => d.chave === f.departamento_origem_chave)?.nome || "Não informado"}</div>
        </div>
      )}
      <div className="fg"><label className="fl">Departamento de destino *</label>
        <select className="fs" value={f.departamento_chave} onChange={(event) => {
          const departamento_chave = event.target.value;
          setF((previous) => ({
            ...previous,
            departamento_chave,
            departamento_proximo_chave: previous.departamento_proximo_chave === departamento_chave
              ? ""
              : previous.departamento_proximo_chave,
          }));
        }}>
          <option value="">Selecione…</option>
          {deptos.filter((d) => d.chave !== f.departamento_origem_chave).map((d) => <option key={d.chave} value={d.chave}>{d.icone} {d.nome}</option>)}
        </select>
      </div>

      {modelos.length > 0 && (
        <div className="fg">
          <label className="fl" htmlFor="proto-modelo">Modelo do setor (opcional)</label>
          <select
            id="proto-modelo"
            className="fs"
            value={selectedModeloId}
            onChange={(e) => selecionarModelo(e.target.value)}
          >
            <option value="">Solicitação livre (sem modelo)</option>
            {modelos.map((m) => (
              <option key={m.id} value={m.id}>
                {m.nome}
                {m.sla_horas ? ` · SLA ${m.sla_horas}h úteis` : ""}
              </option>
            ))}
          </select>
        </div>
      )}

      {activeModelo && (
        <div className="card" style={{ padding: "12px 14px", marginBottom: 14, background: "var(--bg3)" }}>
          <div style={{ display: "flex", alignItems: "center", justifyContent: "space-between", gap: 8, flexWrap: "wrap", marginBottom: 8 }}>
            <strong style={{ fontSize: 13 }}>{activeModelo.nome}</strong>
            <div style={{ display: "flex", gap: 6, flexWrap: "wrap" }}>
              <span className={`badge ${
                activeModelo.prioridade === "critica" ? "b-red"
                  : activeModelo.prioridade === "alta" ? "b-amb"
                    : "b-acc"
              }`}>
                <span className="bd" />
                Prioridade {(activeModelo.prioridade || "normal").toUpperCase()}
              </span>
              {activeModelo.sla_horas && (
                <span className="badge b-grn">
                  <span className="bd" />
                  SLA {activeModelo.sla_horas}h úteis
                </span>
              )}
            </div>
          </div>
          {activeModelo.descricao && (
            <div className="form-hint" style={{ marginBottom: 10 }}>{activeModelo.descricao}</div>
          )}
          {(activeModelo.campos || []).map((campo) => (
            <div className="fg" key={campo.key}>
              <label className="fl" htmlFor={`tpl-${campo.key}`}>
                {campo.label}{campo.required ? " *" : ""}
              </label>
              {campo.type === "select" ? (
                <select
                  id={`tpl-${campo.key}`}
                  className="fs"
                  required={campo.required}
                  value={formValues[campo.key] ?? ""}
                  onChange={(e) => setFormValues((cur) => ({ ...cur, [campo.key]: e.target.value }))}
                >
                  <option value="">Selecione…</option>
                  {(campo.options || []).map((opt) => (
                    <option key={opt} value={opt}>{opt}</option>
                  ))}
                </select>
              ) : campo.type === "textarea" ? (
                <textarea
                  id={`tpl-${campo.key}`}
                  className="ft"
                  style={{ minHeight: 64 }}
                  placeholder={campo.placeholder || ""}
                  value={formValues[campo.key] ?? ""}
                  onChange={(e) => setFormValues((cur) => ({ ...cur, [campo.key]: e.target.value }))}
                />
              ) : (
                <input
                  id={`tpl-${campo.key}`}
                  className="fi"
                  type={campo.type === "number" ? "number" : campo.type === "date" ? "date" : "text"}
                  placeholder={campo.placeholder || ""}
                  value={formValues[campo.key] ?? ""}
                  onChange={(e) => setFormValues((cur) => ({ ...cur, [campo.key]: e.target.value }))}
                />
              )}
            </div>
          ))}
        </div>
      )}

      <div className="fg"><label className="fl">Próximo setor (opcional)</label>
        <select className="fs" value={f.departamento_proximo_chave} onChange={set("departamento_proximo_chave")}>
          <option value="">Sem segunda etapa</option>
          {deptos.filter((d) => (
            d.chave !== f.departamento_origem_chave
            && d.chave !== f.departamento_chave
          )).map((d) => <option key={d.chave} value={d.chave}>{d.icone} {d.nome}</option>)}
        </select>
      </div>
      <div className="fg">
        <label className="fl">{activeModelo ? "Observações adicionais (opcional)" : "Descrição *"}</label>
        <textarea
          className="ft"
          placeholder={activeModelo ? "Complemente se necessário (os campos do modelo já serão incluídos)…" : "Descreva detalhadamente…"}
          value={f.descricao}
          onChange={set("descricao")}
        />
      </div>
      <div className="fg">
        <label className="fl" htmlFor="proto-prioridade">Prioridade</label>
        <select
          id="proto-prioridade"
          className="fs"
          value={f.prioridade}
          onChange={(e) => {
            const prioridade = e.target.value;
            setF((prev) => ({
              ...prev,
              prioridade,
              critico: prioridade === "critica" ? true : prev.critico,
            }));
          }}
        >
          <option value="baixa">Baixa</option>
          <option value="normal">Normal</option>
          <option value="alta">Alta</option>
          <option value="critica">Crítica (exige aprovação para encerrar)</option>
        </select>
      </div>
      <label className="role-permission" style={{ paddingTop: 2 }}>
        <input
          type="checkbox"
          checked={f.critico}
          onChange={(event) => setF((previous) => ({ ...previous, critico: event.target.checked }))}
        />
        <span>
          <strong>Protocolo crítico</strong>
          <span className="form-hint" style={{ display: "block", marginTop: 2 }}>
            Exige aprovação humana antes de ser concluído ou cancelado.
          </span>
        </span>
      </label>
    </Modal>
  );
}
