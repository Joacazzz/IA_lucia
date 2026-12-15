import { useState } from "react";
import { api } from "../../services/api";
import Modal from "../ui/Modal";
import { useToast } from "../ui/Toasts";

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

export default function HolidaysSection({ feriados, loading, canUpdate, onAdded, onRemoved }) {
  const toast = useToast();
  const [holidayModal, setHolidayModal] = useState(false);
  const [holidayForm, setHolidayForm] = useState(EMPTY_HOLIDAY);
  const [saving, setSaving] = useState(false);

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
      onAdded(created);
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
      onRemoved(item.id);
      toast(`Feriado "${item.nome}" removido.`);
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
        {loading ? (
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
    </>
  );
}
