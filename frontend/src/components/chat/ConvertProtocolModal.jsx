import { useState } from "react";
import { api } from "../../services/api";
import Modal from "../ui/Modal";
import { useToast } from "../ui/Toasts";

export default function ConvertProtocolModal({ initial, deptos, isAdmin, onClose, onConverted }) {
  const toast = useToast();
  const [f, setF] = useState(initial);
  const [saving, setSaving] = useState(false);

  async function submit(e) {
    e.preventDefault();
    if ((isAdmin && !f.departamento_origem_chave) || !f.departamento_chave || !f.descricao.trim()) {
      toast("Selecione os setores e preencha a descrição.", "error");
      return;
    }
    setSaving(true);
    try {
      const payload = {
        message_ids: f.messageIds,
        departamento_chave: f.departamento_chave,
        departamento_proximo_chave: f.departamento_proximo_chave || null,
        descricao: f.descricao.trim(),
        critico: f.critico,
      };
      if (isAdmin) payload.departamento_origem_chave = f.departamento_origem_chave;
      const protocol = await api.post(
        `/chat/conversations/${f.conversationId}/convert-protocol`,
        payload,
      );
      onConverted(protocol);
    } catch (error) {
      toast(error.message, "error");
    } finally {
      setSaving(false);
    }
  }

  return (
    <Modal
      title="Converter conversa em Protocolo"
      wide
      onClose={onClose}
      footer={<>
        <button className="btn btn-ghost btn-sm" onClick={onClose} disabled={saving}>Cancelar</button>
        <button className="btn btn-primary btn-sm" type="submit" form="convert-chat-form" disabled={saving}>
          {saving ? "Abrindo protocolo…" : "Abrir protocolo"}
        </button>
      </>}
    >
      <form id="convert-chat-form" onSubmit={submit}>
        <div className="g2">
          {isAdmin ? (
            <div className="fg">
              <label className="fl">Setor de origem *</label>
              <select
                className="fs"
                required
                value={f.departamento_origem_chave}
                onChange={(e) => setF((cur) => ({ ...cur, departamento_origem_chave: e.target.value }))}
              >
                <option value="">Selecione…</option>
                {deptos.map((d) => <option key={d.chave} value={d.chave}>{d.icone} {d.nome}</option>)}
              </select>
            </div>
          ) : (
            <div className="fg">
              <label className="fl">Setor de origem</label>
              <div className="fi" aria-readonly="true">
                {deptos.find((d) => d.chave === f.departamento_origem_chave)?.nome || "Seu setor"}
              </div>
            </div>
          )}

          <div className="fg">
            <label className="fl">Setor de destino *</label>
            <select
              className="fs"
              required
              value={f.departamento_chave}
              onChange={(e) => setF((cur) => ({ ...cur, departamento_chave: e.target.value }))}
            >
              <option value="">Selecione…</option>
              {deptos
                .filter((d) => d.chave !== f.departamento_origem_chave)
                .map((d) => <option key={d.chave} value={d.chave}>{d.icone} {d.nome}</option>)}
            </select>
          </div>
        </div>

        <div className="fg">
          <label className="fl">Próximo setor (opcional)</label>
          <select
            className="fs"
            value={f.departamento_proximo_chave}
            onChange={(e) => setF((cur) => ({ ...cur, departamento_proximo_chave: e.target.value }))}
          >
            <option value="">Sem segunda etapa</option>
            {deptos
              .filter((d) => d.chave !== f.departamento_origem_chave && d.chave !== f.departamento_chave)
              .map((d) => <option key={d.chave} value={d.chave}>{d.icone} {d.nome}</option>)}
          </select>
        </div>

        <div className="fg">
          <label className="fl">Descrição (contexto extraído da conversa) *</label>
          <textarea
            className="ft"
            style={{ minHeight: 140 }}
            required
            value={f.descricao}
            onChange={(e) => setF((cur) => ({ ...cur, descricao: e.target.value }))}
          />
        </div>

        <label className="role-permission" style={{ paddingTop: 2 }}>
          <input
            type="checkbox"
            checked={f.critico}
            onChange={(e) => setF((cur) => ({ ...cur, critico: e.target.checked }))}
          />
          <span>Protocolo crítico (exige aprovação humana para encerrar)</span>
        </label>
      </form>
    </Modal>
  );
}
