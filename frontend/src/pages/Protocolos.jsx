import { useCallback, useEffect, useRef, useState } from "react";
import { api } from "../api";
import Modal from "../components/Modal";
import { useToast } from "../components/Toasts";
import {
  StatusBadge,
  STATUSES,
  TRIGGER_LABELS,
  WORKFLOW_STATES,
  WORKFLOW_TRANSITIONS,
  WorkflowStateBadge,
  deptoLabel,
  fmtDate,
  useDebounced,
} from "../utils";

const PAGE_SIZE = 25;
const HISTORY_PAGE_SIZE = 20;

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
  const [fStatus, setFStatus] = useState("");
  const [fWorkflowState, setFWorkflowState] = useState("");
  const [fAtrasados, setFAtrasados] = useState(false);
  const [ordenacao, setOrdenacao] = useState("atualizacao");
  const [meus, setMeus] = useState(false);
  const [busca, setBusca] = useState("");
  const q = useDebounced(busca.trim(), 350);
  const [page, setPage] = useState(0);
  const [data, setData] = useState({ items: [], total: 0 });
  const [loading, setLoading] = useState(true);
  const [exporting, setExporting] = useState(false);
  const [protocolTabs, setProtocolTabs] = useState([]);
  const [activeProtocolNumber, setActiveProtocolNumber] = useState(null);
  const [novo, setNovo] = useState(false);
  const canCreate = permissions.includes("protocolos.create");
  const canUpdate = permissions.includes("protocolos.update");
  const isAdmin = user?.papel === "admin";

  const openProtocolTab = useCallback((protocol) => {
    setProtocolTabs((tabs) => (
      tabs.some((tab) => tab.numero === protocol.numero)
        ? tabs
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
  useEffect(() => { setPage(0); }, [fDepto, fStatus, fWorkflowState, fAtrasados, ordenacao, q, meus]);

  useEffect(() => {
    const ctrl = new AbortController();
    const params = new URLSearchParams({ limit: PAGE_SIZE, offset: page * PAGE_SIZE });
    if (fDepto) params.set("departamento", fDepto);
    if (fStatus) params.set("status", fStatus);
    if (fWorkflowState) params.set("workflow_state", fWorkflowState);
    if (fAtrasados) params.set("atrasados", "true");
    params.set("ordenar", ordenacao);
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
  }, [fDepto, fStatus, fWorkflowState, fAtrasados, ordenacao, meus, q, page, refreshKey, toast]);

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

  const pages = Math.max(1, Math.ceil(data.total / PAGE_SIZE));

  async function exportarCsv() {
    setExporting(true);
    try {
      const params = new URLSearchParams({ limit: "200", offset: "0" });
      if (fDepto) params.set("departamento", fDepto);
      if (fStatus) params.set("status", fStatus);
      if (fAtrasados) params.set("atrasados", "true");
      params.set("ordenar", ordenacao);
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
        ["Status", (item) => item.status],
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
      link.download = `protocolos-filtrados-${new Date().toISOString().slice(0, 10)}.csv`;
      link.click();
      window.setTimeout(() => URL.revokeObjectURL(url), 1000);
      toast(`${rows.length} protocolo(s) exportado(s).`);
    } catch (error) {
      toast(error.message, "error");
    } finally {
      setExporting(false);
    }
  }

  return (
    <>
      <div className="protocol-tab-strip" role="tablist" aria-label="Abas de protocolos">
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
          Protocolos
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
              <span className="mono">{protocol.numero}</span>
            </button>
            <button
              className="protocol-tab-close"
              type="button"
              aria-label={`Fechar aba do protocolo ${protocol.numero}`}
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
            <div className="card-title">{meus ? "Meus protocolos" : "Protocolos"}</div>
            <div className="card-sub">{data.total} registro(s)</div>
          </div>
          <div className="filters">
            <button className="btn btn-ghost btn-sm" onClick={exportarCsv} disabled={exporting || loading || data.total === 0}>
              {exporting ? "Exportando..." : "Exportar CSV"}
            </button>
            <button className={`btn btn-sm ${meus ? "btn-primary" : "btn-ghost"}`} onClick={() => setMeus((value) => !value)}>
              {meus ? "Ver todos" : "Meus protocolos"}
            </button>
            <input className="input" placeholder="Buscar descrição ou nº…" value={busca} onChange={(e) => setBusca(e.target.value)} />
            <select className="select" value={fDepto} onChange={(e) => setFDepto(e.target.value)}>
              <option value="">Todos os deptos</option>
              {deptos.map((d) => <option key={d.chave} value={d.chave}>{d.nome}</option>)}
            </select>
            <select className="select" value={fStatus} onChange={(e) => setFStatus(e.target.value)}>
              <option value="">Todos os status</option>
              {STATUSES.map((s) => <option key={s}>{s}</option>)}
            </select>
            <select className="select" aria-label="Filtrar por estado do workflow" value={fWorkflowState}
                    onChange={(e) => setFWorkflowState(e.target.value)}>
              <option value="">Todos os estados</option>
              {WORKFLOW_STATES.map((state) => <option key={state} value={state}>{state}</option>)}
            </select>
            <button className={`btn btn-sm ${fAtrasados ? "btn-primary" : "btn-ghost"}`}
                    aria-pressed={fAtrasados} onClick={() => setFAtrasados((value) => !value)}>
              {fAtrasados ? "Só atrasados" : "Filtrar atrasados"}
            </button>
            <select className="select" aria-label="Ordenar protocolos" value={ordenacao}
                    onChange={(event) => setOrdenacao(event.target.value)}>
              <option value="atualizacao">Atualizados recentemente</option>
              <option value="sla">SLA mais próximo</option>
            </select>
            {canCreate && <button className="btn btn-primary btn-sm" onClick={() => setNovo(true)}>+ Novo</button>}
          </div>
        </div>

        {loading && data.items.length === 0 ? (
          <div className="loading-line">Carregando…</div>
        ) : data.items.length === 0 ? (
          <div className="empty"><div className="empty-icon">📋</div><div className="empty-text">Nenhum protocolo encontrado</div></div>
        ) : (
          <table style={{ opacity: loading ? 0.6 : 1 }}>
            <thead><tr><th>Número</th><th>Aberto por</th><th>Origem → destino</th><th>Responsável</th><th>Estado</th><th>SLA</th><th>Atualizado</th><th>Data</th><th></th></tr></thead>
            <tbody>
              {data.items.map((p) => (
                <tr key={p.numero}>
                  <td>
                    <span className="mono">{p.numero}</span>
                    {p.critico && <span className="critical-tag" style={{ marginLeft: 6 }}>Crítico</span>}
                  </td>
                  <td style={{ color: "var(--t)" }}>{p.criado_por_nome || "—"}</td>
                  <td><span className="depto-tag">{deptoLabel(deptosByKey, p.departamento_origem_chave)} → {deptoLabel(deptosByKey, p.departamento_chave)}</span></td>
                  <td>{p.responsavel_nome || "—"}</td>
                  <td>
                    <WorkflowStateBadge state={p.workflow_state} />
                  </td>
                  <td>{p.sla_due_at ? (
                    ["Resolvido", "Cancelado"].includes(p.status) ? "Encerrado" : (
                      new Date(p.sla_due_at) < new Date()
                        ? <span className="sla-late">{p.escalonado_em ? "Escalonado" : "Atrasado"}</span>
                        : fmtDate(p.sla_due_at)
                    )
                  ) : (p.escalonado_em ? <span className="sla-late">Escalonado</span> : "—")}</td>
                  <td>{fmtDate(p.atualizado_em)}</td>
                  <td>{fmtDate(p.criado_em)}</td>
                  <td><button className="btn btn-ghost btn-sm" onClick={() => openProtocolTab(p)}>Abrir</button></td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
        {data.total > PAGE_SIZE && (
          <div className="pager">
            <span>Página {page + 1} de {pages}</span>
            <div className="pager-btns">
              <button className="btn btn-ghost btn-sm" disabled={page === 0} onClick={() => setPage((p) => p - 1)}>← Anterior</button>
              <button className="btn btn-ghost btn-sm" disabled={page + 1 >= pages} onClick={() => setPage((p) => p + 1)}>Próxima →</button>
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
            canComment={canUpdate}
            canReadMemory={permissions.includes("memoria.read")}
            canWriteMemory={permissions.includes("memoria.write")}
            onClose={() => closeProtocolTab(protocol.numero)}
            onSaved={updateProtocolTab}
          />
        </div>
      ))}
      {novo && canCreate && (
        <ModalNovo deptos={deptos} user={user} isAdmin={isAdmin} onClose={() => setNovo(false)}
                   onCreated={() => { setNovo(false); onChanged(); }} />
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
}) {
  const toast = useToast();
  const [status, setStatus] = useState(proto.status);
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
  const [confirmarCancelamento, setConfirmarCancelamento] = useState(null);
  const [motivoWorkflow, setMotivoWorkflow] = useState("");
  const [intencaoSelecionada, setIntencaoSelecionada] = useState("");
  const [mensagemIntencao, setMensagemIntencao] = useState("");
  const [ultimoSnapshot, setUltimoSnapshot] = useState(null);
  const commentRef = useRef(null);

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

  useEffect(() => {
    setStatus(proto.status);
    setDescricao(proto.descricao || "");
    setResponsavelId(String(proto.responsavel_user_id ?? ""));
  }, [proto.status, proto.descricao, proto.responsavel_user_id, proto.workflow_state]);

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

  async function adicionarComentario() {
    if (!comentario.trim()) return;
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
      });
      setComentario("");
      setSelectedMentions([]);
      setHistoryPage(0);
      setHistoryKey((key) => key + 1);
      toast("Comentário interno adicionado");
    } catch (e) {
      toast(e.message, "error");
    } finally {
      setSaving(false);
    }
  }

  async function salvar() {
    const body = {};
    if (status !== proto.status) body.status = status;
    if (descricao !== proto.descricao) body.descricao = descricao;
    if (responsavelId !== String(proto.responsavel_user_id ?? "")) {
      body.responsavel_user_id = responsavelId ? Number(responsavelId) : null;
    }
    if (body.descricao !== undefined && !descricao.trim()) {
      toast("A descrição do protocolo não pode ficar vazia.", "error");
      return;
    }
    if (!Object.keys(body).length) return;
    if (body.status === "Cancelado") {
      setConfirmarCancelamento(body);
      return;
    }
    await persistirAlteracoes(body);
  }

  async function persistirAlteracoes(body) {
    setConfirmarCancelamento(false);
    setSaving(true);
    try {
      const updatedProtocol = await api.patch(`/protocolos/${proto.numero}`, body);
      if (updatedProtocol && updatedProtocol.executado === false && updatedProtocol.aprovacao_pendente) {
        toast(updatedProtocol.mensagem || "Enviado para aprovação humana.", "info");
        setHistoryKey((key) => key + 1);
        onSaved(updatedProtocol.protocolo || proto);
      } else {
        toast("Protocolo atualizado");
        setHistoryKey((key) => key + 1);
        onSaved(updatedProtocol);
      }
      setSaving(false);
    } catch (e) {
      toast(e.message, "error");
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

  const row = (k, v) => <div className="detail-row"><span className="dk">{k}</span><span className="dv">{v}</span></div>;
  const eventLabels = {
    created: "Protocolo criado",
    status_changed: "Status alterado",
    workflow_transition: "Transição da máquina de estados",
    description_updated: "Descrição atualizada",
    assigned: "Responsável atribuído",
    unassigned: "Responsável removido",
    department_handoff: "Encaminhado para o próximo setor",
    comment: "Comentário interno",
    approval_requested: "Aprovação humana solicitada",
    approval_approved: "Aprovação humana concedida",
    approval_rejected: "Aprovação humana rejeitada",
    external_notification_sent: "Notificação externa disparada",
    sla_warning: "Alerta preventivo de SLA",
    sla_escalated: "Escalonamento por estouro de SLA",
    protocol_stalled: "Alerta de protocolo parado",
    criticality_changed: "Criticidade alterada",
  };
  const currentWorkflowState = proto.workflow_state || "ABERTO";
  const nextStates = WORKFLOW_TRANSITIONS[currentWorkflowState] || [];

  return (
    <div className="card protocol-detail-page">
      <div className="protocol-detail-header">
        <div className="card-title">Protocolo <span className="mono">{proto.numero}</span></div>
        <div className="protocol-detail-actions">
          <button className="btn btn-ghost btn-sm" onClick={confirmarCancelamento ? () => setConfirmarCancelamento(false) : onClose} disabled={saving}>
            {confirmarCancelamento ? "Voltar" : "Fechar aba"}
          </button>
        {canUpdate && confirmarCancelamento ? (
          <button className="btn btn-danger btn-sm" onClick={() => persistirAlteracoes(confirmarCancelamento)} disabled={saving}>
            {saving ? "Cancelando..." : "Confirmar cancelamento"}
          </button>
        ) : canUpdate && <button className="btn btn-primary btn-sm" onClick={salvar} disabled={saving}>
          {saving
            ? "Salvando…"
            : status === "Resolvido" && proto.departamento_proximo_chave
              ? "Resolver etapa e encaminhar"
              : "Salvar alterações"}
        </button>}
        </div>
      </div>
      <div className="protocol-detail-content">
      {confirmarCancelamento && <div className="api-banner" role="alert">
        Confirma o cancelamento deste protocolo? O histórico será mantido.
      </div>}
      <section className="protocol-detail-fields">
      {row("Aberto por", proto.criado_por_nome || "—")}
      {row("Origem", deptoLabel(deptosByKey, proto.departamento_origem_chave))}
      {row("Setor atual", deptoLabel(deptosByKey, proto.departamento_chave))}
      {proto.departamento_anterior_chave
        && row("Etapa anterior", deptoLabel(deptosByKey, proto.departamento_anterior_chave))}
      {proto.departamento_proximo_chave
        && row("Próximo setor", deptoLabel(deptosByKey, proto.departamento_proximo_chave))}
      {row("Abertura", fmtDate(proto.criado_em))}
      {row("Atualização", fmtDate(proto.atualizado_em))}
      {row("Descri\u00e7\u00e3o", canUpdate ? (<textarea aria-label="Descri\u00e7\u00e3o do protocolo" className="ft" maxLength={10000} value={descricao} onChange={(event) => setDescricao(event.target.value)} />) : (<span style={{ whiteSpace: "pre-wrap" }}>{proto.descricao}</span>))}
      {row("Responsável", canUpdate ? (
        <select className="fs" value={responsavelId} onChange={(e) => setResponsavelId(e.target.value)} style={{ width: "auto" }}>
          <option value="">Sem atribuição</option>
          {proto.responsavel_user_id && !responsaveis.some((a) => a.id === proto.responsavel_user_id) && (
            <option value={proto.responsavel_user_id}>{proto.responsavel_nome || "Usuário atual (inativo)"}</option>
          )}
          {responsaveis.map((responsavel) => <option key={responsavel.id} value={responsavel.id}>{responsavel.nome}</option>)}
        </select>
      ) : proto.responsavel_nome || "—")}
      {row("Status", canUpdate && !["Resolvido", "Cancelado"].includes(proto.status) ? (
        <select className="fs" value={status} onChange={(e) => setStatus(e.target.value)} style={{ width: "auto" }}>
          {STATUSES.map((s) => <option key={s}>{s}</option>)}
        </select>
      ) : proto.status)}
      {row("Estado", (
        <span style={{ display: "inline-flex", alignItems: "center", gap: 8, flexWrap: "wrap" }}>
          <WorkflowStateBadge state={currentWorkflowState} />
          {proto.critico && <span className="critical-tag">Crítico · exige aprovação p/ encerrar</span>}
          {proto.escalonado_em && <span className="sla-late">Escalonado em {fmtDate(proto.escalonado_em)}</span>}
        </span>
      ))}
      {proto.bloqueio_motivo && row("Motivo atual", proto.bloqueio_motivo)}
      {proto.departamento_proximo_chave && canUpdate && (
        <div className="queue-handoff-hint">
          Ao resolver esta etapa, o protocolo será encaminhado automaticamente para{" "}
          <strong>{deptoLabel(deptosByKey, proto.departamento_proximo_chave)}</strong>.
        </div>
      )}
      {canUpdate && (
        <div className="workflow-box">
          <div className="workflow-box-title">
            <span>Máquina de estados (transições auditáveis)</span>
            <WorkflowStateBadge state={currentWorkflowState} />
          </div>
          {nextStates.length === 0 ? (
            <div className="card-sub">Estado terminal alcançado (CONCLUIDO). Nenhuma transição adicional permitida.</div>
          ) : (
            <>
              <input
                className="fi"
                type="text"
                maxLength={500}
                placeholder="Motivo da transição (opcional — recomendado para BLOQUEADO / AGUARDANDO_DADO)…"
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
              </div>
            </>
          )}

          <form onSubmit={executarIntencao} style={{ borderTop: "1px solid var(--b)", paddingTop: 10, display: "grid", gap: 8 }}>
            <div className="workflow-box-title">
              <span>Executar por intenção (IA → motor determinístico)</span>
            </div>
            <div style={{ display: "flex", gap: 8, flexWrap: "wrap" }}>
              <select
                className="select"
                aria-label="Intenção classificada"
                value={intencaoSelecionada}
                onChange={(event) => setIntencaoSelecionada(event.target.value)}
              >
                <option value="">Classificar pelo texto</option>
                <option value="iniciar_atendimento">iniciar_atendimento → EM_EXECUCAO</option>
                <option value="solicitar_dados">solicitar_dados → AGUARDANDO_DADO</option>
                <option value="fornecer_dados">fornecer_dados → EM_EXECUCAO</option>
                <option value="bloquear">bloquear → BLOQUEADO</option>
                <option value="desbloquear">desbloquear → EM_EXECUCAO</option>
                <option value="reabrir">reabrir → ABERTO</option>
                <option value="concluir">concluir → CONCLUIDO</option>
                <option value="notificar_externo">notificar_externo → Aprovação humana</option>
              </select>
              <input
                className="fi"
                style={{ flex: 1, minWidth: 160 }}
                type="text"
                placeholder="Mensagem ou contexto da ação…"
                value={mensagemIntencao}
                onChange={(event) => setMensagemIntencao(event.target.value)}
              />
              <button className="btn btn-primary btn-sm" type="submit" disabled={saving}>
                Executar regra
              </button>
            </div>
          </form>
        </div>
      )}
      {canReadMemory && (
        <div className="workflow-box">
          <div className="workflow-box-title">
            <span>Snapshot de contexto (retomada rápida)</span>
            {canWriteMemory && (
              <button
                type="button"
                className="btn btn-ghost btn-sm"
                disabled={saving}
                onClick={gerarSnapshotProtocolo}
              >
                Gerar snapshot agora
              </button>
            )}
          </div>
          {!ultimoSnapshot ? (
            <div className="card-sub">
              Nenhum snapshot ainda. Ao pausar (AGUARDANDO_DADO / BLOQUEADO) ou encerrar (CONCLUIDO), um resumo estruturado é gerado automaticamente.
            </div>
          ) : (
            <div style={{ display: "grid", gap: 8, fontSize: 12.5 }}>
              <div style={{ color: "var(--t)" }}>{ultimoSnapshot.resumo}</div>
              {ultimoSnapshot.decisoes.length > 0 && (
                <div>
                  <strong>Decisões:</strong>{" "}
                  <span>{ultimoSnapshot.decisoes.slice(0, 3).join(" · ")}</span>
                </div>
              )}
              {ultimoSnapshot.pendencias.length > 0 && (
                <div>
                  <strong>Pendências:</strong>{" "}
                  <span>{ultimoSnapshot.pendencias.join(" · ")}</span>
                </div>
              )}
              {ultimoSnapshot.proximos_passos.length > 0 && (
                <div>
                  <strong>Próximos passos:</strong>{" "}
                  <span>{ultimoSnapshot.proximos_passos.slice(0, 2).join(" · ")}</span>
                </div>
              )}
            </div>
          )}
        </div>
      )}
      </section>
      <section className="protocol-history" aria-busy={historyLoading}>
        <div className="card-title">Histórico e comentários internos</div>
        {canComment && (
          <div className="protocol-comment-form">
            <div className="mention-input-wrap">
              <textarea
                ref={commentRef}
                className="ft"
                maxLength={5000}
                placeholder="Escreva um comentário interno… Digite @ para mencionar alguém."
                value={comentario}
                onChange={atualizarComentario}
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
            <button className="btn btn-primary btn-sm" onClick={adicionarComentario} disabled={saving || !comentario.trim()}>
              Adicionar comentário
            </button>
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
                  <span>{item.actor_nome} · {item.actor_role}</span>
                  {item.trigger_type && (
                    <span className="trigger-pill">
                      {TRIGGER_LABELS[item.trigger_type] || item.trigger_type}
                      {item.trigger_source ? ` · ${item.trigger_source}` : ""}
                    </span>
                  )}
                  {(item.from_state || item.to_state) && (
                    <span className="trigger-pill">
                      {item.from_state || "—"} → {item.to_state || "—"}
                    </span>
                  )}
                </div>
                {item.comentario && <p className="protocol-comment">{item.comentario}</p>}
                {Object.keys(item.details || {}).length > 0 && (
                  <div className="protocol-history-meta">
                    {Object.entries(item.details).map(([key, value]) => `${key}: ${value ?? "—"}`).join(" · ")}
                  </div>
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
                ← Mais recentes
              </button>
              <button
                className="btn btn-ghost btn-sm"
                disabled={!historyHasMore || historyLoading}
                onClick={() => setHistoryPage((page) => page + 1)}
              >
                Mais antigos →
              </button>
            </div>
          </div>
        )}
      </section>
      </div>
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
    critico: false,
  });
  const [saving, setSaving] = useState(false);
  const [err, setErr] = useState("");
  const set = (k) => (e) => setF((p) => ({ ...p, [k]: e.target.value }));

  async function salvar() {
    if (!f.departamento_origem_chave || !f.departamento_chave || !f.descricao.trim()) {
      return setErr("Selecione os departamentos de origem e destino e informe a descrição.");
    }
    if (
      f.departamento_origem_chave === f.departamento_chave
      || f.departamento_proximo_chave === f.departamento_origem_chave
      || f.departamento_proximo_chave === f.departamento_chave
    ) {
      return setErr("Origem, destino e próximo setor devem ser diferentes.");
    }
    setSaving(true);
    setErr("");
    try {
      const payload = { ...f };
      if (!isAdmin) delete payload.departamento_origem_chave;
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
      <div className="fg"><label className="fl">Próximo setor (opcional)</label>
        <select className="fs" value={f.departamento_proximo_chave} onChange={set("departamento_proximo_chave")}>
          <option value="">Sem segunda etapa</option>
          {deptos.filter((d) => (
            d.chave !== f.departamento_origem_chave
            && d.chave !== f.departamento_chave
          )).map((d) => <option key={d.chave} value={d.chave}>{d.icone} {d.nome}</option>)}
        </select>
        <div className="form-hint">
          Se informado, este setor receberá o protocolo quando o destino concluir sua etapa.
        </div>
      </div>
      <div className="fg"><label className="fl">Descrição *</label>
        <textarea className="ft" placeholder="Descreva detalhadamente…" value={f.descricao} onChange={set("descricao")} /></div>
      <label className="role-permission" style={{ paddingTop: 2 }}>
        <input
          type="checkbox"
          checked={f.critico}
          onChange={(event) => setF((previous) => ({ ...previous, critico: event.target.checked }))}
        />
        <span>
          <strong>Protocolo crítico</strong>
          <span className="form-hint" style={{ display: "block", marginTop: 2 }}>
            Exige aprovação humana (Human-in-the-Loop) antes de ser concluído ou cancelado.
          </span>
        </span>
      </label>
    </Modal>
  );
}
