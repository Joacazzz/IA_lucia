import { useCallback, useEffect, useState } from "react";
import { api } from "../../services/api";
import Modal from "../ui/Modal";
import { useToast } from "../ui/Toasts";

const EMPTY_TEMPLATE = {
  departamento_chave: "",
  nome: "",
  descricao: "",
  prioridade: "normal",
  sla_horas: "",
  campos: [
    { key: "detalhe_principal", label: "Detalhe principal", type: "text", required: true, placeholder: "", optionsText: "" },
  ],
};

const PRIORITY_BADGE = {
  baixa: { cls: "b-gray", label: "Baixa" },
  normal: { cls: "b-acc", label: "Normal" },
  alta: { cls: "b-amb", label: "Alta" },
  critica: { cls: "b-red", label: "Crítica" },
};

function slugFieldKey(label, idx) {
  const base = String(label || "")
    .normalize("NFD")
    .replace(/[\u0300-\u036f]/g, "")
    .toLowerCase()
    .replace(/[^a-z0-9]+/g, "_")
    .replace(/^_+|_+$/g, "");
  if (base && /^[a-z]/.test(base)) return base.slice(0, 48);
  return `campo_${idx + 1}`;
}

export default function TemplatesSection({ deptos, canUpdate }) {
  const toast = useToast();
  const [modelos, setModelos] = useState([]);
  const [loadingModelos, setLoadingModelos] = useState(true);
  const [templateModal, setTemplateModal] = useState(false);
  const [templateForm, setTemplateForm] = useState(EMPTY_TEMPLATE);
  const [saving, setSaving] = useState(false);

  const loadModelos = useCallback(() => {
    setLoadingModelos(true);
    api.get(`/protocolos/modelos${canUpdate ? "?incluir_inativos=true" : ""}`)
      .then(setModelos)
      .catch((error) => toast(error.message, "error"))
      .finally(() => setLoadingModelos(false));
  }, [canUpdate, toast]);

  useEffect(() => {
    loadModelos();
  }, [loadModelos]);

  async function criarModelo(event) {
    event.preventDefault();
    if (!templateForm.departamento_chave || !templateForm.nome.trim()) {
      toast("Selecione o setor e informe o nome do modelo.", "error");
      return;
    }
    const campos = templateForm.campos
      .filter((c) => c.label.trim())
      .map((c, idx) => ({
        key: slugFieldKey(c.key || c.label, idx),
        label: c.label.trim(),
        type: c.type || "text",
        required: Boolean(c.required),
        placeholder: (c.placeholder || "").trim() || null,
        options: c.type === "select"
          ? String(c.optionsText || "").split(",").map((s) => s.trim()).filter(Boolean)
          : [],
      }));
    setSaving(true);
    try {
      const created = await api.post("/protocolos/modelos", {
        departamento_chave: templateForm.departamento_chave,
        nome: templateForm.nome.trim(),
        descricao: templateForm.descricao.trim() || null,
        prioridade: templateForm.prioridade,
        sla_horas: templateForm.sla_horas === "" ? null : Number(templateForm.sla_horas),
        campos,
      });
      setModelos((cur) => [...cur, created]);
      setTemplateModal(false);
      setTemplateForm(EMPTY_TEMPLATE);
      toast(`Modelo "${created.nome}" criado.`);
    } catch (error) {
      toast(error.message, "error");
    } finally {
      setSaving(false);
    }
  }

  async function alternarModeloAtivo(item) {
    setSaving(true);
    try {
      const updated = await api.patch(`/protocolos/modelos/${item.id}`, { ativo: !item.ativo });
      setModelos((cur) => cur.map((m) => (m.id === updated.id ? updated : m)));
      toast(updated.ativo ? "Modelo ativado." : "Modelo desativado.");
    } catch (error) {
      toast(error.message, "error");
    } finally {
      setSaving(false);
    }
  }

  async function removerModelo(item) {
    setSaving(true);
    try {
      await api.del(`/protocolos/modelos/${item.id}`);
      setModelos((cur) => cur.filter((m) => m.id !== item.id));
      toast(`Modelo "${item.nome}" removido.`);
    } catch (error) {
      toast(error.message, "error");
    } finally {
      setSaving(false);
    }
  }

  return (
    <>
      <section className="card">
        <div className="card-hd">
          <div>
            <div className="card-title">Modelos de Protocolo por Setor</div>
            <div className="card-sub">
              Formulários prontos para pedidos repetidos (TI, Compras, Obras e outros) com campos próprios, prioridade e SLA útil já definidos.
            </div>
          </div>
          {canUpdate && (
            <button
              type="button"
              className="btn btn-primary btn-sm"
              onClick={() => { setTemplateForm({ ...EMPTY_TEMPLATE, departamento_chave: deptos[0]?.chave || "" }); setTemplateModal(true); }}
            >
              + Novo modelo
            </button>
          )}
        </div>
        {loadingModelos ? (
          <div className="loading-line">Carregando modelos…</div>
        ) : modelos.length === 0 ? (
          <div className="empty" style={{ padding: 24 }}>
            <div className="empty-text">Nenhum modelo de protocolo cadastrado ainda.</div>
          </div>
        ) : (
          <table>
            <thead>
              <tr>
                <th style={{ width: 170 }}>Setor</th>
                <th>Modelo / Campos</th>
                <th style={{ width: 120 }}>Prioridade</th>
                <th style={{ width: 120 }}>SLA útil</th>
                {canUpdate && <th style={{ width: 185 }}></th>}
              </tr>
            </thead>
            <tbody>
              {modelos.map((m) => {
                const depto = deptos.find((d) => d.chave === m.departamento_chave);
                const prio = PRIORITY_BADGE[m.prioridade] || PRIORITY_BADGE.normal;
                return (
                  <tr key={m.id} style={{ opacity: m.ativo ? 1 : 0.6 }}>
                    <td>
                      <span className="depto-tag">
                        {depto ? `${depto.icone || ""} ${depto.nome}` : m.departamento_chave}
                      </span>
                    </td>
                    <td>
                      <div className="cell-primary">
                        <strong>{m.nome}</strong>
                        {!m.ativo && <span className="trigger-pill">Inativo</span>}
                      </div>
                      {m.descricao && <div className="cell-sub">{m.descricao}</div>}
                      <div className="cell-sub">
                        {(m.campos || []).length} campo(s): {(m.campos || []).map((c) => c.label).join(", ") || "—"}
                      </div>
                    </td>
                    <td>
                      <span className={`badge ${prio.cls}`}><span className="bd" />{prio.label}</span>
                    </td>
                    <td>{m.sla_horas ? `${m.sla_horas} h úteis` : "Padrão do setor"}</td>
                    {canUpdate && (
                      <td>
                        <div className="row-actions">
                          <button
                            type="button"
                            className="btn btn-ghost btn-sm"
                            disabled={saving}
                            onClick={() => alternarModeloAtivo(m)}
                          >
                            {m.ativo ? "Desativar" : "Ativar"}
                          </button>
                          <button
                            type="button"
                            className="btn btn-danger btn-sm"
                            disabled={saving}
                            onClick={() => removerModelo(m)}
                          >
                            Remover
                          </button>
                        </div>
                      </td>
                    )}
                  </tr>
                );
              })}
            </tbody>
          </table>
        )}
      </section>

      {templateModal && (
        <Modal
          title="Novo modelo de protocolo por setor"
          wide
          onClose={() => setTemplateModal(false)}
          footer={<>
            <button className="btn btn-ghost btn-sm" onClick={() => setTemplateModal(false)} disabled={saving}>
              Cancelar
            </button>
            <button className="btn btn-primary btn-sm" type="submit" form="create-template-form" disabled={saving}>
              {saving ? "Criando…" : "Criar modelo"}
            </button>
          </>}
        >
          <form id="create-template-form" className="role-form" style={{ padding: 0 }} onSubmit={criarModelo}>
            <div className="g2">
              <div className="fg">
                <label className="fl" htmlFor="tpl-sector">Setor de destino *</label>
                <select
                  id="tpl-sector"
                  className="fs"
                  required
                  value={templateForm.departamento_chave}
                  onChange={(e) => setTemplateForm((c) => ({ ...c, departamento_chave: e.target.value }))}
                >
                  <option value="">Selecione…</option>
                  {deptos.map((d) => (
                    <option key={d.chave} value={d.chave}>{d.icone} {d.nome}</option>
                  ))}
                </select>
              </div>
              <div className="fg">
                <label className="fl" htmlFor="tpl-name">Nome do modelo *</label>
                <input
                  id="tpl-name"
                  className="fi"
                  required
                  minLength={2}
                  maxLength={160}
                  placeholder="ex.: Solicitação de Equipamento"
                  value={templateForm.nome}
                  onChange={(e) => setTemplateForm((c) => ({ ...c, nome: e.target.value }))}
                />
              </div>
            </div>
            <div className="g2">
              <div className="fg">
                <label className="fl" htmlFor="tpl-priority">Prioridade padrão</label>
                <select
                  id="tpl-priority"
                  className="fs"
                  value={templateForm.prioridade}
                  onChange={(e) => setTemplateForm((c) => ({ ...c, prioridade: e.target.value }))}
                >
                  <option value="baixa">Baixa</option>
                  <option value="normal">Normal</option>
                  <option value="alta">Alta</option>
                  <option value="critica">Crítica</option>
                </select>
              </div>
              <div className="fg">
                <label className="fl" htmlFor="tpl-sla">SLA próprio (horas úteis)</label>
                <input
                  id="tpl-sla"
                  className="fi"
                  type="number"
                  min="1"
                  max="8760"
                  placeholder="Vazio usa o SLA do setor"
                  value={templateForm.sla_horas}
                  onChange={(e) => setTemplateForm((c) => ({ ...c, sla_horas: e.target.value }))}
                />
              </div>
            </div>
            <div className="fg">
              <label className="fl" htmlFor="tpl-desc">Descrição orientativa</label>
              <input
                id="tpl-desc"
                className="fi"
                maxLength={600}
                placeholder="Orientação breve exibida para quem abre o protocolo"
                value={templateForm.descricao}
                onChange={(e) => setTemplateForm((c) => ({ ...c, descricao: e.target.value }))}
              />
            </div>

            <div className="fg">
              <div style={{ display: "flex", alignItems: "center", justifyContent: "space-between", marginBottom: 8 }}>
                <label className="fl" style={{ margin: 0 }}>Campos do formulário</label>
                <button
                  type="button"
                  className="btn btn-ghost btn-sm"
                  onClick={() => setTemplateForm((c) => ({
                    ...c,
                    campos: [...c.campos, { key: "", label: "", type: "text", required: false, placeholder: "", optionsText: "" }],
                  }))}
                >
                  + Adicionar campo
                </button>
              </div>
              <div style={{ display: "grid", gap: 8 }}>
                {templateForm.campos.map((campo, idx) => (
                  <div key={idx} className="card" style={{ padding: 10, background: "var(--bg3)" }}>
                    <div className="g2">
                      <input
                        className="fi"
                        placeholder="Rótulo do campo (ex.: Patrimônio)"
                        value={campo.label}
                        onChange={(e) => setTemplateForm((c) => ({
                          ...c,
                          campos: c.campos.map((it, i) => (i === idx ? { ...it, label: e.target.value } : it)),
                        }))}
                      />
                      <select
                        className="fs"
                        value={campo.type}
                        onChange={(e) => setTemplateForm((c) => ({
                          ...c,
                          campos: c.campos.map((it, i) => (i === idx ? { ...it, type: e.target.value } : it)),
                        }))}
                      >
                        <option value="text">Texto curto</option>
                        <option value="textarea">Texto longo</option>
                        <option value="select">Lista de opções</option>
                        <option value="number">Número</option>
                        <option value="date">Data</option>
                      </select>
                    </div>
                    {campo.type === "select" && (
                      <input
                        className="fi"
                        style={{ marginTop: 6 }}
                        placeholder="Opções separadas por vírgula (ex.: Baixo, Médio, Alto)"
                        value={campo.optionsText || ""}
                        onChange={(e) => setTemplateForm((c) => ({
                          ...c,
                          campos: c.campos.map((it, i) => (i === idx ? { ...it, optionsText: e.target.value } : it)),
                        }))}
                      />
                    )}
                    <div style={{ display: "flex", alignItems: "center", justifyContent: "space-between", marginTop: 6 }}>
                      <label style={{ display: "inline-flex", alignItems: "center", gap: 6, fontSize: 12 }}>
                        <input
                          type="checkbox"
                          checked={campo.required}
                          onChange={(e) => setTemplateForm((c) => ({
                            ...c,
                            campos: c.campos.map((it, i) => (i === idx ? { ...it, required: e.target.checked } : it)),
                          }))}
                        />
                        Obrigatório
                      </label>
                      {templateForm.campos.length > 1 && (
                        <button
                          type="button"
                          className="btn btn-danger btn-sm"
                          onClick={() => setTemplateForm((c) => ({
                            ...c,
                            campos: c.campos.filter((_, i) => i !== idx),
                          }))}
                        >
                          Remover
                        </button>
                      )}
                    </div>
                  </div>
                ))}
              </div>
            </div>
          </form>
        </Modal>
      )}
    </>
  );
}
