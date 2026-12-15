import { useState } from "react";
import { api } from "../../services/api";
import Modal from "../ui/Modal";
import { useToast } from "../ui/Toasts";

export default function NewGroupModal({ contacts, onClose, onCreated }) {
  const toast = useToast();
  const [name, setName] = useState("");
  const [filter, setFilter] = useState("");
  const [selectedIds, setSelectedIds] = useState([]);
  const [saving, setSaving] = useState(false);

  const visible = contacts.filter((c) => (
    !filter.trim()
    || c.name.toLocaleLowerCase().includes(filter.toLocaleLowerCase())
    || (c.sector || "").toLocaleLowerCase().includes(filter.toLocaleLowerCase())
  ));

  const toggle = (id) => setSelectedIds((cur) => (
    cur.includes(id) ? cur.filter((x) => x !== id) : [...cur, id]
  ));

  async function submit(e) {
    e.preventDefault();
    if (!name.trim() || selectedIds.length === 0) {
      toast("Informe o nome do grupo e escolha pelo menos 1 participante.", "error");
      return;
    }
    setSaving(true);
    try {
      const conv = await api.post("/chat/groups", {
        name: name.trim(),
        participant_ids: selectedIds,
      });
      toast(`Grupo "${conv.display_name}" criado.`);
      onCreated(conv);
    } catch (error) {
      toast(error.message, "error");
    } finally {
      setSaving(false);
    }
  }

  return (
    <Modal
      title="Criar grupo rápido entre setores"
      onClose={onClose}
      footer={<>
        <button className="btn btn-ghost btn-sm" onClick={onClose} disabled={saving}>Cancelar</button>
        <button
          className="btn btn-primary btn-sm"
          type="submit"
          form="new-group-form"
          disabled={saving || !name.trim() || selectedIds.length === 0}
        >
          {saving ? "Criando…" : `Criar grupo (${selectedIds.length + 1})`}
        </button>
      </>}
    >
      <form id="new-group-form" onSubmit={submit}>
        <div className="fg">
          <label className="fl" htmlFor="group-name">Nome do grupo *</label>
          <input
            id="group-name"
            className="fi"
            required
            minLength={2}
            maxLength={120}
            placeholder="ex.: Alinhamento Folha"
            value={name}
            onChange={(e) => setName(e.target.value)}
            autoFocus
          />
        </div>
        <div className="fg">
          <label className="fl" htmlFor="group-search">
            Selecionar participantes ({selectedIds.length} selecionado(s))
          </label>
          <input
            id="group-search"
            className="fi"
            type="search"
            placeholder="Filtrar por nome ou setor…"
            value={filter}
            onChange={(e) => setFilter(e.target.value)}
            style={{ marginBottom: 8 }}
          />
          <div className="role-permissions" style={{ maxHeight: 240, margin: 0 }}>
            {visible.map((c) => (
              <label className="role-permission" key={c.id}>
                <input
                  type="checkbox"
                  checked={selectedIds.includes(c.id)}
                  onChange={() => toggle(c.id)}
                />
                <span>
                  <strong>{c.name}</strong>
                  <span className="card-sub" style={{ display: "block" }}>
                    {c.sector ? `${c.sector_icone || ""} ${c.sector}` : c.role_nome} · {c.online_status}
                  </span>
                </span>
              </label>
            ))}
          </div>
        </div>
      </form>
    </Modal>
  );
}
