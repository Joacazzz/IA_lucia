import { useEffect, useMemo, useState } from "react";
import { api } from "../services/api";
import ChartWidget from "../components/ui/ChartWidget";
import { StatusBadge } from "../components/ui/Badges";
import { STATUSES } from "../utils/constants";
import { deptoLabel, fmtDate } from "../utils/format";

// Paleta viva e orgânica para status e departamentos
const STATUS_COLORS = [
  "#f59e0b", // Aberto (âmbar solar)
  "#8b5cf6", // Em andamento (violeta vibrante)
  "#10b981", // Resolvido (esmeralda vivo)
  "#f43f5e", // Cancelado (coral intenso)
];

const DEPT_PALETTE = [
  "#14b8a6", // turquesa
  "#3b82f6", // azul vivo
  "#8b5cf6", // violeta
  "#ec4899", // magenta
  "#f59e0b", // âmbar
  "#10b981", // esmeralda
  "#06b6d4", // ciano
  "#f97316", // laranja
  "#6366f1", // índigo
];

const ddmm = (iso) => `${iso.slice(8, 10)}/${iso.slice(5, 7)}`;

function chartOptions(theme) {
  const isDark = theme === "dark";
  const tick = isDark ? "#b8c4d6" : "#566d66";
  const grid = isDark ? "rgba(148,163,184,0.14)" : "rgba(20,184,166,0.10)";
  const tooltipBg = isDark ? "rgba(15,23,42,0.94)" : "rgba(19,42,38,0.92)";
  const tooltip = {
    backgroundColor: tooltipBg,
    titleColor: "#f8fafc",
    bodyColor: "#e2e8f0",
    padding: 11,
    cornerRadius: 12,
    displayColors: true,
    boxPadding: 5,
  };

  return {
    doughnut: {
      responsive: true,
      maintainAspectRatio: false,
      cutout: "72%",
      plugins: {
        tooltip,
        legend: {
          position: "bottom",
          labels: {
            color: tick,
            padding: 16,
            usePointStyle: true,
            pointStyle: "circle",
            font: { size: 12, weight: 500 },
          },
        },
      },
    },
    bar: {
      indexAxis: "y",
      responsive: true,
      maintainAspectRatio: false,
      plugins: { legend: { display: false }, tooltip },
      scales: {
        x: {
          border: { display: false },
          grid: { color: grid },
          ticks: { color: tick, stepSize: 1 },
        },
        y: {
          border: { display: false },
          grid: { display: false },
          ticks: { color: tick, font: { size: 12, weight: 500 } },
        },
      },
    },
    line: {
      responsive: true,
      maintainAspectRatio: false,
      plugins: { legend: { display: false }, tooltip },
      scales: {
        x: {
          border: { display: false },
          grid: { display: false },
          ticks: { color: tick, font: { size: 11.5 } },
        },
        y: {
          border: { display: false },
          grid: { color: grid },
          ticks: { color: tick, stepSize: 1 },
          min: 0,
        },
      },
    },
  };
}

export default function Dashboard({ deptos, deptosByKey, refreshKey, theme }) {
  const [resumo, setResumo] = useState(null);
  const [erro, setErro] = useState("");
  const options = useMemo(() => chartOptions(theme), [theme]);

  useEffect(() => {
    const ctrl = new AbortController();
    api.get("/dashboard/resumo", { signal: ctrl.signal })
      .then((r) => { setResumo(r); setErro(""); })
      .catch((e) => e.name !== "AbortError" && setErro(e.message));
    return () => ctrl.abort();
  }, [refreshKey]);

  const doughnut = useMemo(() => resumo && ({
    labels: STATUSES,
    datasets: [{
      data: STATUSES.map((s) => resumo.por_status[s] || 0),
      backgroundColor: STATUS_COLORS,
      hoverBackgroundColor: STATUS_COLORS,
      borderWidth: 0,
      borderRadius: 9,
      spacing: 4,
      hoverOffset: 8,
    }],
  }), [resumo]);

  const bar = useMemo(() => {
    if (!resumo) return null;
    const rows = deptos
      .map((d, idx) => ({
        nome: `${d.icone ? `${d.icone} ` : ""}${d.nome.split(" ")[0]}`,
        n: resumo.por_departamento[d.chave] || 0,
        color: DEPT_PALETTE[idx % DEPT_PALETTE.length],
      }))
      .filter((r) => r.n > 0)
      .sort((a, b) => b.n - a.n);
    return {
      labels: rows.map((r) => r.nome),
      datasets: [{
        data: rows.map((r) => r.n),
        backgroundColor: rows.map((r) => r.color),
        borderRadius: 10,
        borderSkipped: false,
        maxBarThickness: 22,
      }],
    };
  }, [resumo, deptos]);

  const line = useMemo(() => resumo && ({
    labels: resumo.ultimos_7_dias.map((d) => ddmm(d.data)),
    datasets: [{
      label: "Protocolos",
      data: resumo.ultimos_7_dias.map((d) => d.total),
      borderColor: theme === "dark" ? "#2dd4bf" : "#0d9488",
      backgroundColor: (ctx) => {
        const { chart } = ctx;
        const { ctx: c, chartArea } = chart;
        if (!chartArea) return "rgba(20,184,166,0.18)";
        const grad = c.createLinearGradient(0, chartArea.top, 0, chartArea.bottom);
        grad.addColorStop(0, theme === "dark" ? "rgba(45,212,191,0.34)" : "rgba(16,185,129,0.28)");
        grad.addColorStop(1, "rgba(16,185,129,0.01)");
        return grad;
      },
      fill: true,
      tension: 0.45,
      pointBackgroundColor: theme === "dark" ? "#2dd4bf" : "#0d9488",
      pointBorderColor: theme === "dark" ? "#121720" : "#ffffff",
      pointBorderWidth: 2.5,
      pointRadius: 5,
      pointHoverRadius: 7,
      borderWidth: 3,
    }],
  }), [resumo, theme]);

  if (erro) return <div className="login-err">{erro}</div>;
  if (!resumo) return <div className="loading-line">Carregando…</div>;

  const cnt = (s) => resumo.por_status[s] || 0;
  const resolvidos = cnt("Resolvido");
  const ativos = cnt("Aberto") + cnt("Em andamento");
  const taxaResolucao = resumo.total > 0 ? Math.round((resolvidos / resumo.total) * 100) : 0;
  const maxDeptoTotal = Math.max(
    1,
    ...deptos.map((d) => resumo.por_departamento[d.chave] || 0),
  );

  const cards = [
    {
      label: "Total",
      val: resumo.total,
      icon: "✦",
      tone: "teal",
      sub: "todos os setores",
    },
    {
      label: "Abertos",
      val: cnt("Aberto"),
      icon: "☀",
      tone: "amber",
      sub: "aguardando ação",
    },
    {
      label: "Em andamento",
      val: cnt("Em andamento"),
      icon: "⚡",
      tone: "violet",
      sub: "em execução agora",
    },
    {
      label: "Resolvidos",
      val: resolvidos,
      icon: "✓",
      tone: "emerald",
      sub: `${taxaResolucao}% de resolução`,
    },
    {
      label: "SLA atrasados",
      val: resumo.atrasados,
      icon: "!",
      tone: "coral",
      sub: resumo.atrasados > 0 ? "precisam de prioridade" : "tudo dentro do prazo",
    },
    {
      label: "Tempo médio",
      val: resumo.tempo_medio_resolucao_horas == null
        ? "—"
        : `${resumo.tempo_medio_resolucao_horas.toLocaleString("pt-BR")} h`,
      icon: "◷",
      tone: "sky",
      sub: "para resolução",
    },
    {
      label: "Satisfação (CSAT)",
      val: resumo.csat_media == null
        ? "—"
        : `★ ${resumo.csat_media.toLocaleString("pt-BR", { minimumFractionDigits: 1, maximumFractionDigits: 2 })}`,
      icon: "★",
      tone: "emerald",
      sub: resumo.csat_total_avaliacoes > 0
        ? `${resumo.csat_taxa_satisfacao}% satisfeitos · ${resumo.csat_total_avaliacoes} aval.`
        : "sem avaliações ainda",
    },
  ];

  return (
    <div className="dash-organic">
      <section className="dash-hero">
        <div className="dash-hero-copy">
          <span className="dash-hero-eyebrow">Pulso operacional em tempo real</span>
          <h2>Panorama vivo das solicitações entre setores</h2>
          <p>Acompanhe o fluxo diário, o ritmo de entregas e os pontos que pedem atenção hoje.</p>
        </div>
        <div className="dash-hero-pills">
          <div className="dash-hero-pill">
            <span className="dash-hero-pill-val">{taxaResolucao}%</span>
            <span className="dash-hero-pill-lbl">Taxa de resolução</span>
          </div>
          <div className="dash-hero-pill">
            <span className="dash-hero-pill-val">{ativos}</span>
            <span className="dash-hero-pill-lbl">Em aberto / fluxo</span>
          </div>
        </div>
      </section>

      <div className="dash-kpi-grid">
        {cards.map((s) => (
          <div className={`dash-kpi dash-kpi-${s.tone}`} key={s.label}>
            <div className="dash-kpi-head">
              <span className="dash-kpi-lbl">{s.label}</span>
              <span className="dash-kpi-icon" aria-hidden="true">{s.icon}</span>
            </div>
            <div className="dash-kpi-val">{s.val}</div>
            <div className="dash-kpi-sub">{s.sub}</div>
          </div>
        ))}
      </div>

      <div className="charts-grid">
        <div className="card dash-card">
          <div className="card-hd">
            <div>
              <div className="card-title">Distribuição por status</div>
              <div className="card-sub">Proporção atual do ciclo de protocolos</div>
            </div>
          </div>
          <div className="chart-wrap dash-doughnut-wrap">
            <ChartWidget type="doughnut" data={doughnut} options={options.doughnut} height={235} />
            <div className="dash-doughnut-center" aria-hidden="true">
              <strong>{resumo.total}</strong>
              <span>protocolos</span>
            </div>
          </div>
        </div>

        <div className="card dash-card">
          <div className="card-hd">
            <div>
              <div className="card-title">Volume por departamento</div>
              <div className="card-sub">Setores com maior demanda registrada</div>
            </div>
          </div>
          <div className="chart-wrap">
            {bar?.labels?.length ? (
              <ChartWidget type="bar" data={bar} options={options.bar} height={235} />
            ) : (
              <div className="empty"><div className="empty-text">Sem volume por departamento ainda.</div></div>
            )}
          </div>
        </div>
      </div>

      <div className="card dash-card">
        <div className="card-hd">
          <div>
            <div className="card-title">Ritmo dos últimos 7 dias</div>
            <div className="card-sub">Curva de abertura de novas solicitações</div>
          </div>
        </div>
        <div className="chart-wrap">
          <ChartWidget type="line" data={line} options={options.line} height={185} />
        </div>
      </div>

      <div className="card dash-card">
        <div className="card-hd">
          <div>
            <div className="card-title">Saúde de SLA por departamento</div>
            <div className="card-sub">Volume, atrasos ativos e tempo médio de resolução</div>
          </div>
        </div>
        <div className="sla-health-grid">
          {deptos.map((depto, idx) => {
            const totalDepto = resumo.por_departamento[depto.chave] || 0;
            const atrasadosDepto = resumo.atrasados_por_departamento[depto.chave] || 0;
            const mediaHoras = resumo.tempo_medio_por_departamento_horas[depto.chave];
            const pct = Math.round((totalDepto / maxDeptoTotal) * 100);
            const accent = DEPT_PALETTE[idx % DEPT_PALETTE.length];
            return (
              <div className="sla-health-card" key={depto.chave}>
                <div className="sla-health-head">
                  <span className="sla-health-name">
                    <span aria-hidden="true">{depto.icone || "🏢"}</span> {depto.nome}
                  </span>
                  {atrasadosDepto > 0 ? (
                    <span className="badge b-red"><span className="bd" />{atrasadosDepto} atrasado(s)</span>
                  ) : (
                    <span className="badge b-grn"><span className="bd" />No prazo</span>
                  )}
                </div>
                <div className="sla-health-bar-track">
                  <div
                    className="sla-health-bar-fill"
                    style={{ width: `${Math.max(totalDepto > 0 ? 10 : 0, pct)}%`, background: accent }}
                  />
                </div>
                <div className="sla-health-foot">
                  <span><strong>{totalDepto}</strong> protocolo(s)</span>
                  <span>
                    Média:{" "}
                    <strong>
                      {mediaHoras == null ? "—" : `${mediaHoras.toLocaleString("pt-BR")} h`}
                    </strong>
                    {resumo.csat_por_departamento?.[depto.chave] != null && (
                      <>
                        {" · "}
                        <strong title="Média CSAT do setor">
                          ★ {resumo.csat_por_departamento[depto.chave].toLocaleString("pt-BR", { minimumFractionDigits: 1, maximumFractionDigits: 2 })}
                        </strong>
                      </>
                    )}
                  </span>
                </div>
              </div>
            );
          })}
        </div>
      </div>

      <div className="card dash-card">
        <div className="card-hd">
          <div>
            <div className="card-title">Atividade recente</div>
            <div className="card-sub">Últimas solicitações abertas na plataforma</div>
          </div>
        </div>
        {resumo.recentes.length === 0 ? (
          <div className="empty"><div className="empty-text">Sem protocolos recentes</div></div>
        ) : (
          <table>
            <thead><tr><th>Número</th><th>Aberto por</th><th>Origem → destino</th><th>Status</th><th>Data</th></tr></thead>
            <tbody>
              {resumo.recentes.map((p) => (
                <tr key={p.numero}>
                  <td><span className="mono">{p.numero}</span></td>
                  <td style={{ color: "var(--t)", fontWeight: 500 }}>{p.criado_por_nome || "—"}</td>
                  <td><span className="depto-tag">{deptoLabel(deptosByKey, p.departamento_origem_chave)} → {deptoLabel(deptosByKey, p.departamento_chave)}</span></td>
                  <td><StatusBadge status={p.status} /></td>
                  <td>{fmtDate(p.criado_em)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </div>
    </div>
  );
}
