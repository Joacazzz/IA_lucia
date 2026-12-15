import { useCallback, useEffect, useState } from "react";
import { api } from "../services/api";
import { useToast } from "../components/ui/Toasts";
import DepartamentoCard from "../components/departamentos/DepartamentoCard";
import { CreateDepartmentModal, EditDepartmentModal } from "../components/departamentos/DepartmentFormModal";
import HolidaysSection from "../components/departamentos/HolidaysSection";
import TemplatesSection from "../components/departamentos/TemplatesSection";

export default function Departamentos({ deptos, canUpdate, isMaster, onUpdated }) {
  const toast = useToast();
  const [showInactive, setShowInactive] = useState(false);
  const [allDeptos, setAllDeptos] = useState(null);
  const [creating, setCreating] = useState(false);
  const [editing, setEditing] = useState(null);
  const [feriados, setFeriados] = useState([]);
  const [loadingFeriados, setLoadingFeriados] = useState(true);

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

  function refreshDepartments() {
    onUpdated();
    loadAllForMaster();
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
                onClick={() => setCreating(true)}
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
            onEdit={() => setEditing(depto)}
            onUpdated={refreshDepartments}
          />
        ))}
      </div>

      <HolidaysSection
        feriados={feriados}
        loading={loadingFeriados}
        canUpdate={canUpdate}
        onAdded={(created) => setFeriados((cur) => [...cur, created])}
        onRemoved={(id) => setFeriados((cur) => cur.filter((f) => f.id !== id))}
      />

      <TemplatesSection deptos={deptos} canUpdate={canUpdate} />

      {creating && (
        <CreateDepartmentModal
          onClose={() => setCreating(false)}
          onCreated={refreshDepartments}
        />
      )}

      {editing && (
        <EditDepartmentModal
          editing={editing}
          onClose={() => setEditing(null)}
          onUpdated={refreshDepartments}
        />
      )}
    </div>
  );
}
