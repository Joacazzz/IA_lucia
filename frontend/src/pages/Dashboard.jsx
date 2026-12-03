import { useEffect, useMemo, useState } from "react";
import { api } from "../api";
import ChartWidget from "../components/ChartWidget";
import { StatusBadge, STATUSES, deptoLabel, fmtDate } from "../utils";

const COLORS = ["#bd8741", "#8374ad", "#568a70", "#bd6c68"];
const GRID = "rgba(45,76,63,0.09)";
const TICK = "#75877f";

const DOUGHNUT_OPTS = {
  responsive: true, maintainAspectRatio: false, cutout: "68%",
  plugins: { legend: { position: "bottom", labels: { color: TICK, padding: 14, font: { size: 12 } } } },
};
const BAR_OPTS = {
  indexAxis: "y", responsive: true, maintainAspectRatio: false,
  plugins: { legend: { display: false } },
  scales: {
    x: { grid: { color: GRID }, ticks: { color: TICK, stepSize: 1 } },
    y: { grid: { display: false }, ticks: { color: TICK, font: { size: 11 } } },
  },
};
const LINE_OPTS = {
  responsive: true, maintainAspectRatio: false,
  plugins: { legend: { display: false } },
  scales: {
    x: { grid: { color: GRID }, ticks: { color: TICK } },
    y: { grid: { color: GRID }, ticks: { color: TICK, stepSize: 1 }, min: 0 },
  },
};

const ddmm = (iso) => `${iso.slice(8, 10)}/${iso.slice(5, 7)}`;

export default function Dashboard({ deptos, deptosByKey, refreshKey }) {
  const [resumo, setResumo] = useState(null);
  const [erro, setErro] = useState("");

  useEffect(() => {
    const ctrl = new AbortController();
    api.get("/dashboard/resumo", { signal: ctrl.signal })
      .then((r) => { setResumo(r); setErro(""); })
      .catch((e) => e.name !== "AbortError" && setErro(e.message));
    return () => ctrl.abort();
  }, [refreshKey]);

  const doughnut = useMemo(() => resumo && ({
    labels: STATUSES,
    datasets: [{ data: STATUSES.map((s) => resumo.por_status[s] || 0), backgroundColor: COLORS, borderWidth: 0, hoverOffset: 6 }],
  }), [resumo]);

  const bar = useMemo(() => {
    if (!resumo) return null;
    const rows = deptos
      .map((d) => ({ nome: d.nome.split(" ")[0], n: resumo.por_departamento[d.chave] || 0 }))
      .filter((r) => r.n > 0);
    return {
      labels: rows.map((r) => r.nome),
      datasets: [{ data: rows.map((r) => r.n), backgroundColor: "rgba(91,142,240,0.7)", borderRadius: 4, maxBarThickness: 20 }],
    };
  }, [resumo, deptos]);

  const line = useMemo(() => resumo && ({
    labels: resumo.ultimos_7_dias.map((d) => ddmm(d.data)),
    datasets: [{
      data: resumo.ultimos_7_dias.map((d) => d.total),
      borderColor: "#5b8ef0", backgroundColor: "rgba(91,142,240,0.07)", fill: true, tension: 0.4,
      pointBackgroundColor: "#5b8ef0", pointRadius: 4, pointHoverRadius: 6, borderWidth: 2,
    }],
  }), [resumo]);

  if (erro) return <div className="login-err">{erro}</div>;
  if (!resumo) return <div className="loading-line">Carregando…</div>;

  const cnt = (s) => resumo.por_status[s] || 0;
  const cards = [
    { label: "Total", val: resumo.total, color: "var(--acc)", sub: "todos os departamentos" },
    { label: "Abertos", val: cnt("Aberto"), color: "var(--amb)", sub: "aguardando ação do setor de destino" },
    { label: "Em andamento", val: cnt("Em andamento"), color: "var(--pur)", sub: "sendo processados" },
    { label: "Resolvidos", val: cnt("Resolvido"), color: "var(--grn)", sub: "concluídos" },
    { label: "SLA atrasados", val: resumo.atrasados, color: "var(--red)", sub: "protocolos ativos fora do prazo" },
    {
      label: "Tempo médio de resolução",
      val: resumo.tempo_medio_resolucao_horas == null
        ? "—"
        : `${resumo.tempo_medio_resolucao_horas.toLocaleString("pt-BR")} h`,
      color: "var(--acc)",
      sub: "protocolos resolvidos",
    },
  ];

  return (
    <>
      <div className="dashboard-intro">
        <h2>Panorama das solicitações entre setores</h2>
        <p>Acompanhe as solicitações e veja o que precisa de atenção hoje.</p>
      </div>
      <div className="stats-grid">
        {cards.map((s) => (
          <div className="stat-card" key={s.label}>
            <div className="stat-acc" style={{ background: s.color }} />
            <div className="stat-lbl">{s.label}</div>
            <div className="stat-val" style={{ color: s.color }}>{s.val}</div>
            <div className="stat-sub">{s.sub}</div>
          </div>
        ))}
      </div>

      <div className="charts-grid">
        <div className="card">
          <div className="card-hd"><div className="card-title">Distribuição por status</div></div>
          <div className="chart-wrap"><ChartWidget type="doughnut" data={doughnut} options={DOUGHNUT_OPTS} height={220} /></div>
        </div>
        <div className="card">
          <div className="card-hd"><div className="card-title">Protocolos por departamento</div></div>
          <div className="chart-wrap"><ChartWidget type="bar" data={bar} options={BAR_OPTS} height={220} /></div>
        </div>
      </div>

      <div style={{ marginBottom: 14 }}>
        <div className="card">
          <div className="card-hd"><div className="card-title">Tendência — últimos 7 dias</div></div>
          <div className="chart-wrap"><ChartWidget type="line" data={line} options={LINE_OPTS} height={160} /></div>
        </div>
      </div>

      <div className="card" style={{ marginBottom: 14 }}>
        <div className="card-hd"><div className="card-title">SLA por departamento</div></div>
        <table>
          <thead><tr><th>Departamento</th><th>Atrasados</th><th>Tempo médio de resolução</th></tr></thead>
          <tbody>
            {deptos.map((depto) => (
              <tr key={depto.chave}>
                <td>{depto.nome}</td>
                <td style={{ color: resumo.atrasados_por_departamento[depto.chave] ? "var(--red)" : "var(--t2)" }}>
                  {resumo.atrasados_por_departamento[depto.chave] || 0}
                </td>
                <td>
                  {resumo.tempo_medio_por_departamento_horas[depto.chave] == null
                    ? "—"
                    : `${resumo.tempo_medio_por_departamento_horas[depto.chave].toLocaleString("pt-BR")} h`}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>

      <div className="card">
        <div className="card-hd"><div className="card-title">Atividade recente</div></div>
        {resumo.recentes.length === 0 ? (
          <div className="empty"><div className="empty-text">Sem protocolos</div></div>
        ) : (
          <table>
            <thead><tr><th>Número</th><th>Aberto por</th><th>Origem → destino</th><th>Status</th><th>Data</th></tr></thead>
            <tbody>
              {resumo.recentes.map((p) => (
                <tr key={p.numero}>
                  <td><span className="mono">{p.numero}</span></td>
                  <td style={{ color: "var(--t)" }}>{p.criado_por_nome || "—"}</td>
                  <td><span className="depto-tag">{deptoLabel(deptosByKey, p.departamento_origem_chave)} → {deptoLabel(deptosByKey, p.departamento_chave)}</span></td>
                  <td><StatusBadge status={p.status} /></td>
                  <td>{fmtDate(p.criado_em)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </div>
    </>
  );
}
