import { useState } from "react";
import { api } from "../../services/api";
import { useToast } from "../ui/Toasts";
import { fmtDate } from "../../utils/format";

const RATING_LABELS = {
  1: "Muito insatisfeito",
  2: "Insatisfeito",
  3: "Neutro",
  4: "Satisfeito",
  5: "Muito satisfeito",
};

export default function ProtocolCsatBox({ proto, currentUserId, onRated }) {
  const toast = useToast();
  const [nota, setNota] = useState(0);
  const [comentario, setComentario] = useState("");
  const [saving, setSaving] = useState(false);

  if (proto.status !== "Resolvido") return null;

  const isCreator = proto.criado_por_user_id != null && proto.criado_por_user_id === currentUserId;

  if (proto.csat_nota != null) {
    return (
      <div className="workflow-box" style={{ marginTop: 12 }}>
        <div className="workflow-box-title">
          <span>Avaliação do atendimento (CSAT)</span>
          <span className={`badge ${proto.csat_nota >= 4 ? "b-grn" : proto.csat_nota === 3 ? "b-amb" : "b-red"}`}>
            <span className="bd" />
            ★ {proto.csat_nota} / 5
          </span>
        </div>
        <div style={{ display: "flex", alignItems: "center", gap: 6, flexWrap: "wrap", fontSize: 13 }}>
          <span aria-label={`${proto.csat_nota} de 5 estrelas`} style={{ color: "var(--amb)", letterSpacing: 2 }}>
            {"★".repeat(proto.csat_nota)}{"☆".repeat(5 - proto.csat_nota)}
          </span>
          <span className="card-sub">
            {RATING_LABELS[proto.csat_nota] || ""}
            {proto.csat_avaliado_em ? ` · ${fmtDate(proto.csat_avaliado_em)}` : ""}
          </span>
        </div>
        {proto.csat_comentario && (
          <div className="dv" style={{ marginTop: 6, whiteSpace: "pre-wrap" }}>
            “{proto.csat_comentario}”
          </div>
        )}
      </div>
    );
  }

  if (!isCreator) return null;

  async function enviarAvaliacao(event) {
    event.preventDefault();
    if (!nota) {
      toast("Selecione uma nota de 1 a 5 estrelas.", "error");
      return;
    }
    setSaving(true);
    try {
      const updated = await api.post(`/protocolos/${encodeURIComponent(proto.numero)}/avaliacao`, {
        nota,
        comentario: comentario.trim() || null,
      });
      toast("Obrigado! Sua avaliação foi registrada.");
      onRated(updated);
    } catch (error) {
      toast(error.message, "error");
    } finally {
      setSaving(false);
    }
  }

  return (
    <form className="workflow-box" style={{ marginTop: 12 }} onSubmit={enviarAvaliacao}>
      <div className="workflow-box-title">
        <span>Como foi o atendimento deste protocolo?</span>
        {nota > 0 && <span className="card-sub">{RATING_LABELS[nota]}</span>}
      </div>
      <div style={{ display: "flex", gap: 6, flexWrap: "wrap" }} role="radiogroup" aria-label="Nota de satisfação">
        {[1, 2, 3, 4, 5].map((star) => (
          <button
            key={star}
            type="button"
            role="radio"
            aria-checked={nota === star}
            className={`btn btn-sm ${nota >= star ? "btn-primary" : "btn-ghost"}`}
            disabled={saving}
            onClick={() => setNota(star)}
            title={RATING_LABELS[star]}
          >
            ★ {star}
          </button>
        ))}
      </div>
      <textarea
        className="ft"
        style={{ minHeight: 62 }}
        maxLength={1000}
        placeholder="Deixe um comentário opcional sobre o atendimento…"
        value={comentario}
        onChange={(e) => setComentario(e.target.value)}
        disabled={saving}
      />
      <div style={{ display: "flex", justifyContent: "flex-end" }}>
        <button className="btn btn-primary btn-sm" type="submit" disabled={saving || !nota}>
          {saving ? "Enviando…" : "Enviar avaliação"}
        </button>
      </div>
    </form>
  );
}
