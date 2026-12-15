import { useEffect, useState } from "react";
import { api } from "../../services/api";
import AttachmentPreviewModal from "../ui/AttachmentPreviewModal";
import { useToast } from "../ui/Toasts";
import { StatusBadge, WorkflowStateBadge } from "../ui/Badges";
import { deptoLabel, fmtDate } from "../../utils/format";
import ProtocolCsatBox from "./ProtocolCsatBox";
import ProtocolHistorySection from "./ProtocolHistorySection";
import ProtocolWorkflowPanel from "./ProtocolWorkflowPanel";
import { formatPausedDuration, isProtocolClosed, priorityBadgeClass } from "./constants";

export default function ProtocolDetail({
  proto,
  deptosByKey,
  currentUserId,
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
  const [descricao, setDescricao] = useState(proto.descricao || "");
  const [responsavelId, setResponsavelId] = useState(String(proto.responsavel_user_id ?? ""));
  const [responsaveis, setResponsaveis] = useState([]);
  const [historyKey, setHistoryKey] = useState(0);
  const [saving, setSaving] = useState(false);
  const [confirmarCancelamento, setConfirmarCancelamento] = useState(false);
  const [ultimoSnapshot, setUltimoSnapshot] = useState(null);
  const [previewAttachment, setPreviewAttachment] = useState(null);
  const [loadingAttachmentId, setLoadingAttachmentId] = useState(null);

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

  async function transicionarWorkflow(paraEstado, motivo) {
    setSaving(true);
    try {
      const result = await api.post(`/protocolos/${proto.numero}/transicoes`, {
        para_estado: paraEstado,
        motivo,
        trigger_type: "user",
      });
      setHistoryKey((key) => key + 1);
      if (result.executado === false && result.aprovacao_pendente) {
        toast(result.mensagem || "Solicitação enviada para aprovação humana.", "info");
      } else {
        toast(result.mensagem || `Estado alterado para ${paraEstado}`);
      }
      onSaved(result.protocolo);
      return true;
    } catch (e) {
      toast(e.message, "error");
      return false;
    } finally {
      setSaving(false);
    }
  }

  async function executarIntencao(intencao, mensagem) {
    if (!intencao && !mensagem) {
      toast("Selecione uma intenção ou informe um texto para classificação.", "error");
      return false;
    }
    setSaving(true);
    try {
      const result = await api.post(`/protocolos/${proto.numero}/intencao`, {
        intencao,
        mensagem,
        trigger_type: "ia",
        motivo: mensagem,
      });
      setHistoryKey((key) => key + 1);
      toast(
        result.mensagem || `Intenção ${result.intencao_detectada} processada.`,
        result.executado ? "success" : "info",
      );
      onSaved(result.protocolo);
      return true;
    } catch (e) {
      toast(e.message, "error");
      return false;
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

  const currentWorkflowState = proto.workflow_state || "ABERTO";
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
                <span className={`badge ${priorityBadgeClass(proto.prioridade)}`}>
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
                    proto.sla_paused_at ? (
                      <>
                        <span className="trigger-pill">SLA pausado</span>{" "}
                        <span className="cell-sub">desde {fmtDate(proto.sla_paused_at)}</span>
                      </>
                    ) : new Date(proto.sla_due_at) < new Date()
                      ? <span className="sla-late">{proto.escalonado_em ? "Escalonado" : "Atrasado"} ({fmtDate(proto.sla_due_at)})</span>
                      : fmtDate(proto.sla_due_at)
                  )
                ) : "Não configurado"}
                {proto.sla_paused_seconds > 0 && (
                  <span className="cell-sub" style={{ display: "block" }}>
                    Tempo útil pausado: {formatPausedDuration(proto.sla_paused_seconds)}
                  </span>
                )}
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

          <ProtocolWorkflowPanel
            proto={proto}
            deptosByKey={deptosByKey}
            canUpdate={canUpdate}
            canReadMemory={canReadMemory}
            canWriteMemory={canWriteMemory}
            saving={saving}
            archiving={archiving}
            ultimoSnapshot={ultimoSnapshot}
            onTransition={transicionarWorkflow}
            onExecuteIntent={executarIntencao}
            onGenerateSnapshot={gerarSnapshotProtocolo}
            onRequestCancel={() => setConfirmarCancelamento(true)}
            onToggleArchive={onToggleArchive}
          />

          <ProtocolCsatBox
            proto={proto}
            currentUserId={currentUserId}
            onRated={(updated) => {
              setHistoryKey((key) => key + 1);
              onSaved(updated);
            }}
          />
        </section>

        <ProtocolHistorySection
          protocolNumero={proto.numero}
          canComment={canComment}
          saving={saving}
          setSaving={setSaving}
          historyKey={historyKey}
          onHistoryChanged={() => setHistoryKey((key) => key + 1)}
          loadingAttachmentId={loadingAttachmentId}
          onOpenAttachment={abrirAnexo}
        />
      </div>

      <AttachmentPreviewModal
        attachment={previewAttachment}
        onClose={fecharPreview}
        onDownload={(anexo) => abrirAnexo(anexo, true)}
      />
    </div>
  );
}
