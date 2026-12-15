import { useEffect, useRef, useState } from "react";
import { api } from "../../services/api";
import Modal from "../ui/Modal";
import { useToast } from "../ui/Toasts";
import { readFileAsDataUrl } from "../../utils/files";
import { formatBytes } from "../../utils/format";
import {
  ALLOWED_COMMENT_MIME,
  MAX_COMMENT_FILES,
  MAX_COMMENT_FILE_BYTES,
  priorityBadgeClass,
} from "./constants";

export default function NewProtocolModal({ deptos, user, isAdmin, onClose, onCreated }) {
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
  const [pendingFiles, setPendingFiles] = useState([]);
  const [saving, setSaving] = useState(false);
  const [err, setErr] = useState("");
  const fileInputRef = useRef(null);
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

  async function anexarArquivos(fileList) {
    const incoming = Array.from(fileList || []);
    if (!incoming.length) return;
    if (pendingFiles.length + incoming.length > MAX_COMMENT_FILES) {
      toast(`Máximo de ${MAX_COMMENT_FILES} arquivos por protocolo.`, "error");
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
        anexos: pendingFiles.map((file) => ({
          nome_arquivo: file.nome_arquivo,
          content_type: file.content_type,
          conteudo_base64: file.conteudo_base64,
        })),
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
        <button className="btn btn-primary btn-sm" onClick={salvar} disabled={saving}>
          {saving ? "Criando…" : "Criar protocolo"}
        </button>
      </>}
    >
      {err && <div className="login-err" style={{ marginBottom: 14 }}>{err}</div>}
      {isAdmin ? (
        <div className="fg">
          <label className="fl">Departamento de origem *</label>
          <select
            className="fs"
            value={f.departamento_origem_chave}
            onChange={(event) => {
              const departamento_origem_chave = event.target.value;
              setF((previous) => ({
                ...previous,
                departamento_origem_chave,
                departamento_chave: previous.departamento_chave === departamento_origem_chave ? "" : previous.departamento_chave,
                departamento_proximo_chave: previous.departamento_proximo_chave === departamento_origem_chave
                  ? ""
                  : previous.departamento_proximo_chave,
              }));
            }}
          >
            <option value="">Selecione…</option>
            {deptos.map((d) => <option key={d.chave} value={d.chave}>{d.icone} {d.nome}</option>)}
          </select>
        </div>
      ) : (
        <div className="fg">
          <label className="fl">Departamento de origem</label>
          <div className="fi" aria-readonly="true">
            {deptos.find((d) => d.chave === f.departamento_origem_chave)?.nome || "Não informado"}
          </div>
        </div>
      )}

      <div className="fg">
        <label className="fl">Departamento de destino *</label>
        <select
          className="fs"
          value={f.departamento_chave}
          onChange={(event) => {
            const departamento_chave = event.target.value;
            setF((previous) => ({
              ...previous,
              departamento_chave,
              departamento_proximo_chave: previous.departamento_proximo_chave === departamento_chave
                ? ""
                : previous.departamento_proximo_chave,
            }));
          }}
        >
          <option value="">Selecione…</option>
          {deptos
            .filter((d) => d.chave !== f.departamento_origem_chave)
            .map((d) => <option key={d.chave} value={d.chave}>{d.icone} {d.nome}</option>)}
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
              <span className={`badge ${priorityBadgeClass(activeModelo.prioridade)}`}>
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

      <div className="fg">
        <label className="fl">Próximo setor (opcional)</label>
        <select className="fs" value={f.departamento_proximo_chave} onChange={set("departamento_proximo_chave")}>
          <option value="">Sem segunda etapa</option>
          {deptos
            .filter((d) => d.chave !== f.departamento_origem_chave && d.chave !== f.departamento_chave)
            .map((d) => <option key={d.chave} value={d.chave}>{d.icone} {d.nome}</option>)}
        </select>
      </div>

      <div className="fg">
        <label className="fl">{activeModelo ? "Observações adicionais (opcional)" : "Descrição *"}</label>
        <textarea
          className="ft"
          placeholder={activeModelo ? "Complemente se necessário (os campos do modelo já serão incluídos)…" : "Descreva detalhadamente… (você também pode colar imagens com Ctrl+V)"}
          value={f.descricao}
          onChange={set("descricao")}
          onPaste={handlePasteFiles}
        />
      </div>

      <div className="fg">
        <label className="fl">Anexos iniciais (opcional)</label>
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
        <div className="comment-actions-row" style={{ marginTop: 4 }}>
          <button
            type="button"
            className="btn btn-ghost btn-sm"
            disabled={saving || pendingFiles.length >= MAX_COMMENT_FILES}
            onClick={() => fileInputRef.current?.click()}
          >
            📎 Anexar PDF / imagem
          </button>
          <span className="card-sub">
            Até {MAX_COMMENT_FILES} arquivos (máx. 5 MB cada)
          </span>
        </div>
        {pendingFiles.length > 0 && (
          <div className="attachment-queue" style={{ marginTop: 8 }}>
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
                  onClick={() => setPendingFiles((cur) => cur.filter((item) => item.id !== file.id))}
                >
                  ×
                </button>
              </div>
            ))}
          </div>
        )}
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
