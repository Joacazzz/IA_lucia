import { useEffect, useRef, useState } from "react";
import { api } from "../../services/api";
import { useToast } from "../ui/Toasts";
import { TRIGGER_LABELS } from "../../utils/constants";
import { readFileAsDataUrl } from "../../utils/files";
import { fmtDate, formatBytes } from "../../utils/format";
import {
  ALLOWED_COMMENT_MIME,
  EVENT_LABELS,
  HISTORY_PAGE_SIZE,
  MAX_COMMENT_FILES,
  MAX_COMMENT_FILE_BYTES,
} from "./constants";

export default function ProtocolHistorySection({
  protocolNumero,
  canComment,
  saving,
  setSaving,
  historyKey,
  onHistoryChanged,
  loadingAttachmentId,
  onOpenAttachment,
}) {
  const toast = useToast();
  const [mentionUsers, setMentionUsers] = useState([]);
  const [selectedMentions, setSelectedMentions] = useState([]);
  const [mentionQuery, setMentionQuery] = useState(null);
  const [historico, setHistorico] = useState([]);
  const [historyPage, setHistoryPage] = useState(0);
  const [historyHasMore, setHistoryHasMore] = useState(false);
  const [historyLoading, setHistoryLoading] = useState(true);
  const [historyError, setHistoryError] = useState("");
  const [comentario, setComentario] = useState("");
  const [pendingFiles, setPendingFiles] = useState([]);
  const commentRef = useRef(null);
  const fileInputRef = useRef(null);

  useEffect(() => {
    setHistoryPage(0);
  }, [protocolNumero, historyKey]);

  useEffect(() => {
    const controller = new AbortController();
    const params = new URLSearchParams({
      limit: String(HISTORY_PAGE_SIZE + 1),
      offset: String(historyPage * HISTORY_PAGE_SIZE),
    });
    setHistoryLoading(true);
    setHistoryError("");
    api.get(
      `/protocolos/${encodeURIComponent(protocolNumero)}/historico?${params}`,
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
  }, [protocolNumero, historyKey, historyPage, toast]);

  useEffect(() => {
    if (!canComment) return;
    api.get(`/protocolos/${protocolNumero}/mencionaveis`)
      .then(setMentionUsers)
      .catch((e) => toast(e.message, "error"));
  }, [canComment, protocolNumero, toast]);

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

  async function adicionarComentario() {
    if (!comentario.trim() && pendingFiles.length === 0) return;
    setSaving(true);
    try {
      const mencoesUserIds = selectedMentions
        .filter((mentioned) => comentario.toLocaleLowerCase().includes(
          `@${mentioned.nome}`.toLocaleLowerCase(),
        ))
        .map((mentioned) => mentioned.id);
      await api.post(`/protocolos/${protocolNumero}/comentarios`, {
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
      onHistoryChanged();
      toast(pendingFiles.length ? "Comentário e anexo(s) adicionados" : "Comentário interno adicionado");
    } catch (e) {
      toast(e.message, "error");
    } finally {
      setSaving(false);
    }
  }

  const mentionSuggestions = mentionQuery === null
    ? []
    : mentionUsers
      .filter((user) => (
        user.nome.toLocaleLowerCase().includes(mentionQuery)
        || user.email.toLocaleLowerCase().includes(mentionQuery)
      ))
      .slice(0, 6);

  return (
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
                <strong>{EVENT_LABELS[item.event] || item.event}</strong>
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
                            onClick={() => onOpenAttachment(anexo, false)}
                          >
                            {busy ? "…" : "Visualizar"}
                          </button>
                          <button
                            type="button"
                            className="btn btn-ghost btn-sm"
                            disabled={busy}
                            onClick={() => onOpenAttachment(anexo, true)}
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
  );
}
