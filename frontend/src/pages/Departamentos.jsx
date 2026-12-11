import { useCallback, useEffect, useState } from "react";
import { api } from "../api";
import Modal from "../components/Modal";
import { useToast } from "../components/Toasts";

const EMPTY_CREATE = {
  chave: "",
  nome: "",
  icone: "🏢",
  ramal: "",
  email: "",
  horario: "",
  descricao: "",
  sla_horas: "",
  auto_atribuicao: false,
};

const EMPTY_HOLIDAY = {
  data: "",
  nome: "",
  tipo: "municipal",
  recorrente: false,
};

const HOLIDAY_TYPE_BADGE = {
  nacional: { cls: "b-acc", label: "Nacional" },
  estadual: { cls: "b-pur", label: "Estadual" },
  municipal: { cls: "b-grn", label: "Municipal" },
  ponto_facultativo: { cls: "b-amb", label: "Ponto facultativo" },
};

function fmtHolidayDate(isoDate, recorrente) {
  if (!isoDate) return "";
  const [y, m, d] = String(isoDate).split("-");
  if (!m || !d) return isoDate;
  return recorrente ? `${d}/${m} (todo ano)` : `${d}/${m}/${y}`;
}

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

export default function Departamentos({ deptos, canUpdate, isMaster, onUpdated }) {
  const toast = useToast();
  const [showInactive, setShowInactive] = useState(false);
  const [allDeptos, setAllDeptos] = useState(null);
  const [creating, setCreating] = useState(false);
  const [createForm, setCreateForm] = useState(EMPTY_CREATE);
  const [editing, setEditing] = useState(null);
  const [editForm, setEditForm] = useState(null);
  const [saving, setSaving] = useState(false);
  const [feriados, setFeriados] = useState([]);
  const [loadingFeriados, setLoadingFeriados] = useState(true);
  const [holidayModal, setHolidayModal] = useState(false);
  const [holidayForm, setHolidayForm] = useState(EMPTY_HOLIDAY);
  const [modelos, setModelos] = useState([]);
  const [loadingModelos, setLoadingModelos] = useState(true);
  const [templateModal, setTemplateModal] = useState(false);
  const [templateForm, setTemplateForm] = useState(EMPTY_TEMPLATE);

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

  const loadFeriados = useCallback(() => {
    setLoadingFeriados(true);
    api.get("/departamentos/feriados")
      .then(setFeriados)
      .catch((error) => toast(error.message, "error"))
      .finally(() => setLoadingFeriados(false));
  }, [toast]);

  useEffect(() => {
    loadFeriados();
  }, [loadFeriados]);

  const loadAllForMaster = useCallback(() => {
    if (!isMaster || !showInactive) {
      setAllDeptos(null);
      return;
    }
    api.get("/departamentos?incluir_inativos=true")
      .then(setAllDeptos)
      .catch((error) => toast(error.message, "error"));
  }, [isMaster, showInactive, toast]);

  useEffect(() => {
    loadAllForMaster();
  }, [loadAllForMaster, deptos]);

  const lista = showInactive && allDeptos ? allDeptos : deptos;
  const comSla = lista.filter((d) => d.ativo && d.sla_horas != null).length;

  function abrirEdicaoMaster(depto) {
    setEditing(depto);
    setEditForm({
      nome: depto.nome || "",
      icone: depto.icone || "🏢",
      ramal: depto.ramal || "",
      email: depto.email || "",
      horario: depto.horario || "",
      descricao: depto.descricao || "",
      sla_horas: depto.sla_horas ?? "",
      auto_atribuicao: Boolean(depto.auto_atribuicao),
      ativo: depto.ativo !== false,
    });
  }

  async function criarDepartamento(event) {
    event.preventDefault();
    setSaving(true);
    try {
      await api.post("/departamentos", {
        chave: createForm.chave.trim().toLowerCase(),
        nome: createForm.nome.trim(),
        icone: createForm.icone.trim() || "🏢",
        ramal: createForm.ramal.trim() || null,
        email: createForm.email.trim() || null,
        horario: createForm.horario.trim() || null,
        descricao: createForm.descricao.trim() || null,
        sla_horas: createForm.sla_horas === "" ? null : Number(createForm.sla_horas),
        auto_atribuicao: Boolean(createForm.auto_atribuicao),
      });
      toast("Departamento criado com sucesso.");
      setCreating(false);
      setCreateForm(EMPTY_CREATE);
      onUpdated();
      loadAllForMaster();
    } catch (error) {
      toast(error.message, "error");
    } finally {
      setSaving(false);
    }
  }

  async function salvarEdicaoMaster(event) {
    event.preventDefault();
    if (!editing || !editForm) return;
    setSaving(true);
    try {
      await api.patch(`/departamentos/${editing.chave}`, {
        nome: editForm.nome.trim(),
        icone: editForm.icone.trim() || "🏢",
        ramal: editForm.ramal.trim() || null,
        email: editForm.email.trim() || null,
        horario: editForm.horario.trim() || null,
        descricao: editForm.descricao.trim() || null,
        sla_horas: editForm.sla_horas === "" ? null : Number(editForm.sla_horas),
        auto_atribuicao: Boolean(editForm.auto_atribuicao),
        ativo: editForm.ativo,
      });
      toast(`Departamento ${editForm.nome.trim()} atualizado.`);
      setEditing(null);
      setEditForm(null);
      onUpdated();
      loadAllForMaster();
    } catch (error) {
      toast(error.message, "error");
    } finally {
      setSaving(false);
    }
  }

  async function adicionarFeriado(event) {
    event.preventDefault();
    if (!holidayForm.data || !holidayForm.nome.trim()) {
      toast("Informe a data e o nome do feriado.", "error");
      return;
    }
    setSaving(true);
    try {
      const created = await api.post("/departamentos/feriados", {
        data: holidayForm.data,
        nome: holidayForm.nome.trim(),
        tipo: holidayForm.tipo,
        recorrente: holidayForm.recorrente,
      });
      setFeriados((cur) => [...cur, created]);
      setHolidayModal(false);
      setHolidayForm(EMPTY_HOLIDAY);
      toast(`Feriado "${created.nome}" adicionado ao calendário de SLA.`);
    } catch (error) {
      toast(error.message, "error");
    } finally {
      setSaving(false);
    }
  }

  async function removerFeriado(item) {
    setSaving(true);
    try {
      await api.del(`/departamentos/feriados/${item.id}`);
      setFeriados((cur) => cur.filter((f) => f.id !== item.id));
      toast(`Feriado "${item.nome}" removido.`);
    } catch (error) {
      toast(error.message, "error");
    } finally {
      setSaving(false);
    }
  }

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
    <div style={{ display: "grid", gap: 16 }}>
      <section className="card section-head-card">
        <div>
          <div className="section-head-title">Departamentos</div>
          <div className="card-sub">
            {lista.filter((d) => d.ativo).length} ativo(s) · {comSla} com SLA em horas úteis · {feriados.length} feriado(s) no calendário
          </div>
        </div>
        <div className="filters">
          {isMaster && (
            <>
              <button
                type="button"
                className={`btn btn-sm ${showInactive ? "btn-primary" : "btn-ghost"}`}
                onClick={() => setShowInactive((v) => !v)}
              >
                {showInactive ? "Ocultar inativos" : "Mostrar inativos"}
              </button>
              <button
                type="button"
                className="btn btn-primary btn-sm"
                onClick={() => { setCreateForm(EMPTY_CREATE); setCreating(true); }}
              >
                + Novo departamento
              </button>
            </>
          )}
        </div>
      </section>

      <div className="deptos-organic-grid">
        {lista.map((depto) => (
          <DepartamentoCard
            key={depto.chave}
            depto={depto}
            canUpdate={canUpdate}
            isMaster={isMaster}
            onEdit={() => abrirEdicaoMaster(depto)}
            onUpdated={() => { onUpdated(); loadAllForMaster(); }}
          />
        ))}
      </div>

      <section className="card">
        <div className="card-hd">
          <div>
            <div className="card-title">Calendário de Feriados (SLA em horário útil)</div>
            <div className="card-sub">
              O prazo dos novos protocolos conta apenas o expediente de cada setor, pulando fins de semana e feriados abaixo.
            </div>
          </div>
          {canUpdate && (
            <button
              type="button"
              className="btn btn-primary btn-sm"
              onClick={() => { setHolidayForm(EMPTY_HOLIDAY); setHolidayModal(true); }}
            >
              + Adicionar feriado
            </button>
          )}
        </div>
        {loadingFeriados ? (
          <div className="loading-line">Carregando feriados…</div>
        ) : feriados.length === 0 ? (
          <div className="empty" style={{ padding: 24 }}>
            <div className="empty-text">Nenhum feriado cadastrado. Cadastre feriados municipais ou pontos facultativos acima.</div>
          </div>
        ) : (
          <table>
            <thead>
              <tr>
                <th style={{ width: 170 }}>Data</th>
                <th>Descrição</th>
                <th style={{ width: 170 }}>Tipo</th>
                {canUpdate && <th style={{ width: 110 }}></th>}
              </tr>
            </thead>
            <tbody>
              {feriados.map((item) => {
                const badge = HOLIDAY_TYPE_BADGE[item.tipo] || HOLIDAY_TYPE_BADGE.municipal;
                return (
                  <tr key={item.id}>
                    <td><strong>{fmtHolidayDate(item.data, item.recorrente)}</strong></td>
                    <td>{item.nome}</td>
                    <td>
                      <span className={`badge ${badge.cls}`}>
                        <span className="bd" />
                        {badge.label}
                      </span>
                    </td>
                    {canUpdate && (
                      <td>
                        <div className="row-actions">
                          <button
                            type="button"
                            className="btn btn-danger btn-sm"
                            disabled={saving}
                            onClick={() => removerFeriado(item)}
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

      {holidayModal && (
        <Modal
          title="Adicionar feriado ao calendário de SLA"
          onClose={() => setHolidayModal(false)}
          footer={<>
            <button className="btn btn-ghost btn-sm" onClick={() => setHolidayModal(false)} disabled={saving}>
              Cancelar
            </button>
            <button className="btn btn-primary btn-sm" type="submit" form="create-holiday-form" disabled={saving}>
              {saving ? "Salvando…" : "Adicionar feriado"}
            </button>
          </>}
        >
          <form id="create-holiday-form" className="role-form" style={{ padding: 0 }} onSubmit={adicionarFeriado}>
            <div className="g2">
              <div className="fg">
                <label className="fl" htmlFor="holiday-date">Data *</label>
                <input
                  id="holiday-date"
                  className="fi"
                  type="date"
                  required
                  value={holidayForm.data}
                  onChange={(e) => setHolidayForm((c) => ({ ...c, data: e.target.value }))}
                  autoFocus
                />
              </div>
              <div className="fg">
                <label className="fl" htmlFor="holiday-type">Tipo *</label>
                <select
                  id="holiday-type"
                  className="fs"
                  value={holidayForm.tipo}
                  onChange={(e) => setHolidayForm((c) => ({ ...c, tipo: e.target.value }))}
                >
                  <option value="municipal">Municipal</option>
                  <option value="ponto_facultativo">Ponto facultativo</option>
                  <option value="estadual">Estadual</option>
                  <option value="nacional">Nacional</option>
                </select>
              </div>
            </div>
            <div className="fg">
              <label className="fl" htmlFor="holiday-name">Nome do feriado *</label>
              <input
                id="holiday-name"
                className="fi"
                required
                minLength={2}
                maxLength={160}
                placeholder="ex.: Aniversário do Município"
                value={holidayForm.nome}
                onChange={(e) => setHolidayForm((c) => ({ ...c, nome: e.target.value }))}
              />
            </div>
            <label className="role-permission" style={{ paddingTop: 2 }}>
              <input
                type="checkbox"
                checked={holidayForm.recorrente}
                onChange={(e) => setHolidayForm((c) => ({ ...c, recorrente: e.target.checked }))}
              />
              <span>Feriado fixo anual (repete todo ano no mesmo dia e mês)</span>
            </label>
          </form>
        </Modal>
      )}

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

      {creating && (
        <Modal
          title="Novo departamento"
          onClose={() => setCreating(false)}
          footer={<>
            <button className="btn btn-ghost btn-sm" onClick={() => setCreating(false)} disabled={saving}>
              Cancelar
            </button>
            <button className="btn btn-primary btn-sm" type="submit" form="create-dept-form" disabled={saving}>
              {saving ? "Criando…" : "Criar departamento"}
            </button>
          </>}
        >
          <form id="create-dept-form" className="role-form" style={{ padding: 0 }} onSubmit={criarDepartamento}>
            <div className="g2">
              <div className="fg">
                <label className="fl" htmlFor="new-dept-key">Chave *</label>
                <input
                  id="new-dept-key"
                  className="fi"
                  required
                  pattern="[a-z][a-z0-9_-]{1,39}"
                  placeholder="ex.: logistica"
                  value={createForm.chave}
                  onChange={(e) => setCreateForm((c) => ({ ...c, chave: e.target.value }))}
                />
              </div>
              <div className="fg">
                <label className="fl" htmlFor="new-dept-icon">Ícone</label>
                <input
                  id="new-dept-icon"
                  className="fi"
                  maxLength={10}
                  value={createForm.icone}
                  onChange={(e) => setCreateForm((c) => ({ ...c, icone: e.target.value }))}
                />
              </div>
            </div>
            <div className="fg">
              <label className="fl" htmlFor="new-dept-name">Nome do setor *</label>
              <input
                id="new-dept-name"
                className="fi"
                required
                minLength={2}
                maxLength={200}
                placeholder="ex.: Logística e Frota"
                value={createForm.nome}
                onChange={(e) => setCreateForm((c) => ({ ...c, nome: e.target.value }))}
              />
            </div>
            <div className="g2">
              <div className="fg">
                <label className="fl" htmlFor="new-dept-ramal">Ramal</label>
                <input
                  id="new-dept-ramal"
                  className="fi"
                  maxLength={40}
                  placeholder="ex.: 1010"
                  value={createForm.ramal}
                  onChange={(e) => setCreateForm((c) => ({ ...c, ramal: e.target.value }))}
                />
              </div>
              <div className="fg">
                <label className="fl" htmlFor="new-dept-sla">SLA (horas úteis)</label>
                <input
                  id="new-dept-sla"
                  className="fi"
                  type="number"
                  min="1"
                  max="8760"
                  placeholder="Sem SLA"
                  value={createForm.sla_horas}
                  onChange={(e) => setCreateForm((c) => ({ ...c, sla_horas: e.target.value }))}
                />
              </div>
            </div>
            <div className="fg">
              <label className="fl" htmlFor="new-dept-email">E-mail</label>
              <input
                id="new-dept-email"
                className="fi"
                type="email"
                placeholder="setor@empresa.com.br"
                value={createForm.email}
                onChange={(e) => setCreateForm((c) => ({ ...c, email: e.target.value }))}
              />
            </div>
            <div className="fg">
              <label className="fl" htmlFor="new-dept-horario">Horário de funcionamento</label>
              <input
                id="new-dept-horario"
                className="fi"
                maxLength={200}
                placeholder="ex.: Seg-Sex 08h-18h"
                value={createForm.horario}
                onChange={(e) => setCreateForm((c) => ({ ...c, horario: e.target.value }))}
              />
            </div>
            <div className="fg">
              <label className="fl" htmlFor="new-dept-desc">Descrição</label>
              <textarea
                id="new-dept-desc"
                className="ft"
                style={{ minHeight: 68 }}
                maxLength={1000}
                value={createForm.descricao}
                onChange={(e) => setCreateForm((c) => ({ ...c, descricao: e.target.value }))}
              />
            </div>
            <label className="role-permission" style={{ paddingTop: 2 }}>
              <input
                type="checkbox"
                checked={createForm.auto_atribuicao}
                onChange={(e) => setCreateForm((c) => ({ ...c, auto_atribuicao: e.target.checked }))}
              />
              <span>Atribuição automática por menor carga (operadores disponíveis)</span>
            </label>
          </form>
        </Modal>
      )}

      {editing && editForm && (
        <Modal
          title={`Editar setor: ${editing.nome}`}
          onClose={() => setEditing(null)}
          footer={<>
            <button className="btn btn-ghost btn-sm" onClick={() => setEditing(null)} disabled={saving}>
              Cancelar
            </button>
            <button className="btn btn-primary btn-sm" type="submit" form="edit-dept-form" disabled={saving}>
              {saving ? "Salvando…" : "Salvar alterações"}
            </button>
          </>}
        >
          <form id="edit-dept-form" className="role-form" style={{ padding: 0 }} onSubmit={salvarEdicaoMaster}>
            <div className="g2">
              <div className="fg">
                <label className="fl" htmlFor="edit-dept-name">Nome *</label>
                <input
                  id="edit-dept-name"
                  className="fi"
                  required
                  minLength={2}
                  maxLength={200}
                  value={editForm.nome}
                  onChange={(e) => setEditForm((cur) => ({ ...cur, nome: e.target.value }))}
                />
              </div>
              <div className="fg">
                <label className="fl" htmlFor="edit-dept-icon">Ícone</label>
                <input
                  id="edit-dept-icon"
                  className="fi"
                  maxLength={10}
                  value={editForm.icone}
                  onChange={(e) => setEditForm((cur) => ({ ...cur, icone: e.target.value }))}
                />
              </div>
            </div>
            <div className="g2">
              <div className="fg">
                <label className="fl" htmlFor="edit-dept-ramal">Ramal</label>
                <input
                  id="edit-dept-ramal"
                  className="fi"
                  maxLength={40}
                  placeholder="ex.: 1001"
                  value={editForm.ramal}
                  onChange={(e) => setEditForm((cur) => ({ ...cur, ramal: e.target.value }))}
                />
              </div>
              <div className="fg">
                <label className="fl" htmlFor="edit-dept-sla">SLA (horas úteis)</label>
                <input
                  id="edit-dept-sla"
                  className="fi"
                  type="number"
                  min="1"
                  max="8760"
                  step="1"
                  placeholder="Sem SLA"
                  value={editForm.sla_horas}
                  onChange={(e) => setEditForm((cur) => ({ ...cur, sla_horas: e.target.value }))}
                />
              </div>
            </div>

            <div className="fg">
              <label className="fl" htmlFor="edit-dept-email">E-mail do setor</label>
              <input
                id="edit-dept-email"
                className="fi"
                type="email"
                placeholder="setor@empresa.com.br"
                value={editForm.email}
                onChange={(e) => setEditForm((cur) => ({ ...cur, email: e.target.value }))}
              />
            </div>

            <div className="fg">
              <label className="fl" htmlFor="edit-dept-horario">Horário de funcionamento (usado no SLA)</label>
              <input
                id="edit-dept-horario"
                className="fi"
                maxLength={200}
                placeholder="ex.: Seg-Sex 08h-18h ou Seg-Sex 08h-12h / 13h-17h"
                value={editForm.horario}
                onChange={(e) => setEditForm((cur) => ({ ...cur, horario: e.target.value }))}
              />
            </div>

            <div className="fg">
              <label className="fl" htmlFor="edit-dept-desc">Descrição</label>
              <textarea
                id="edit-dept-desc"
                className="ft"
                style={{ minHeight: 68 }}
                maxLength={1000}
                value={editForm.descricao}
                onChange={(e) => setEditForm((cur) => ({ ...cur, descricao: e.target.value }))}
              />
            </div>

            <label className="role-permission" style={{ paddingTop: 2 }}>
              <input
                type="checkbox"
                checked={editForm.auto_atribuicao}
                onChange={(e) => setEditForm((cur) => ({ ...cur, auto_atribuicao: e.target.checked }))}
              />
              <span>Atribuição automática por menor carga (operadores disponíveis)</span>
            </label>

            <label className="role-permission" style={{ paddingTop: 2 }}>
              <input
                type="checkbox"
                checked={editForm.ativo}
                onChange={(e) => setEditForm((cur) => ({ ...cur, ativo: e.target.checked }))}
              />
              <span>Setor ativo (visível para novos protocolos)</span>
            </label>
          </form>
        </Modal>
      )}
    </div>
  );
}

function DepartamentoCard({ depto, canUpdate, isMaster, onEdit, onUpdated }) {
  const toast = useToast();
  const [slaHoras, setSlaHoras] = useState(depto.sla_horas ?? "");
  const [saving, setSaving] = useState(false);

  useEffect(() => {
    setSlaHoras(depto.sla_horas ?? "");
  }, [depto.sla_horas]);

  async function salvarSla(solicitarAprovacao = false) {
    const body = {
      sla_horas: slaHoras === "" ? null : Number(slaHoras),
      solicitar_aprovacao: solicitarAprovacao,
    };
    setSaving(true);
    try {
      const result = await api.patch(`/departamentos/${depto.chave}`, body);
      if (result && result.executado === false && result.aprovacao_pendente) {
        toast(result.mensagem || "Alteração enviada para aprovação humana.", "info");
      } else {
        toast("SLA atualizado");
      }
      onUpdated();
    } catch (error) {
      toast(error.message, "error");
    } finally {
      setSaving(false);
    }
  }

  async function alternarAutoAtribuicao(nextValue) {
    setSaving(true);
    try {
      const result = await api.patch(`/departamentos/${depto.chave}`, {
        auto_atribuicao: nextValue,
      });
      if (result && result.executado === false && result.aprovacao_pendente) {
        toast(result.mensagem || "Alteração enviada para aprovação humana.", "info");
      } else {
        toast(
          nextValue
            ? `Atribuição automática ativada em ${depto.nome}.`
            : `Atribuição automática desativada em ${depto.nome}.`,
        );
      }
      onUpdated();
    } catch (error) {
      toast(error.message, "error");
    } finally {
      setSaving(false);
    }
  }

  return (
    <article className="entity-card" style={{ opacity: depto.ativo === false ? 0.65 : 1 }}>
      <div className="organic-card-top">
        <span className="entity-icon-pill" aria-hidden="true">{depto.icone || "🏢"}</span>
        <div style={{ flex: 1, minWidth: 0 }}>
          <div className="organic-card-title">{depto.nome}</div>
          <code className="organic-card-code">{depto.chave}</code>
        </div>
        {depto.ativo === false ? (
          <span className="badge b-red"><span className="bd" />Inativo</span>
        ) : depto.sla_horas ? (
          <span className="badge b-grn"><span className="bd" />{depto.sla_horas} h úteis</span>
        ) : (
          <span className="badge b-gray"><span className="bd" />Sem SLA</span>
        )}
      </div>

      {depto.descricao && <p className="organic-card-desc">{depto.descricao}</p>}

      <div className="organic-meta-list">
        <div className="organic-meta-row">
          <span aria-hidden="true">📞</span>
          <span>Ramal</span>
          <strong>{depto.ramal || "—"}</strong>
        </div>
        <div className="organic-meta-row">
          <span aria-hidden="true">📧</span>
          <span>E-mail</span>
          <strong className="organic-meta-ellipsis">{depto.email || "—"}</strong>
        </div>
        <div className="organic-meta-row">
          <span aria-hidden="true">🕐</span>
          <span>Horário</span>
          <strong>{depto.horario || "—"}</strong>
        </div>
        <div className="organic-meta-row">
          <span aria-hidden="true">⚖️</span>
          <span>Distribuição</span>
          <strong>{depto.auto_atribuicao ? "Automática (menor carga)" : "Manual"}</strong>
        </div>
      </div>

      {(isMaster || canUpdate) && (
        <div className="organic-card-footer">
          {isMaster && (
            <button
              type="button"
              className="btn btn-primary btn-sm"
              style={{ width: "100%", justifyContent: "center" }}
              onClick={onEdit}
            >
              Editar configurações do setor
            </button>
          )}
          {canUpdate && depto.ativo !== false && (
            <>
              <label className="role-permission" style={{ paddingTop: 2, fontSize: 12.5 }}>
                <input
                  type="checkbox"
                  checked={Boolean(depto.auto_atribuicao)}
                  disabled={saving}
                  onChange={(event) => alternarAutoAtribuicao(event.target.checked)}
                />
                <span>Atribuir automaticamente por menor carga</span>
              </label>
              <div className="depto-sla-inline">
                <label className="fl" htmlFor={`sla-${depto.chave}`} style={{ marginBottom: 4 }}>
                  SLA (horas úteis)
                </label>
                <div className="depto-sla-controls">
                  <input
                    id={`sla-${depto.chave}`}
                    className="input"
                    type="number"
                    min="1"
                    max="8760"
                    step="1"
                    placeholder="Sem SLA"
                    value={slaHoras}
                    onChange={(event) => setSlaHoras(event.target.value)}
                  />
                  <button className="btn btn-ghost btn-sm" onClick={() => salvarSla(false)} disabled={saving}>
                    {saving ? "…" : "Salvar"}
                  </button>
                  <button
                    type="button"
                    className="btn btn-ghost btn-sm"
                    title="Enviar alteração para aprovação humana"
                    onClick={() => salvarSla(true)}
                    disabled={saving}
                  >
                    Aprovar
                  </button>
                </div>
              </div>
            </>
          )}
        </div>
      )}
    </article>
  );
}
