import { useMemo, useState } from "react";
import { api } from "../../services/api";
import Modal from "../ui/Modal";
import { useToast } from "../ui/Toasts";
import { UserAvatar } from "../ui/Badges";
import { ONLINE_BADGE } from "./constants";

export default function GroupSettingsModal({
  conversation,
  contacts,
  currentUserId,
  isAdmin,
  onClose,
  onUpdated,
  onLeftGroup,
}) {
  const toast = useToast();
  const [name, setName] = useState(conversation.name || conversation.display_name || "");
  const [addFilter, setAddFilter] = useState("");
  const [selectedToAdd, setSelectedToAdd] = useState([]);
  const [saving, setSaving] = useState(false);

  const canManageMembers = isAdmin || conversation.created_by_user_id === currentUserId;
  const memberIds = useMemo(
    () => new Set((conversation.participants || []).map((p) => p.id)),
    [conversation.participants],
  );
  const availableContacts = useMemo(() => (
    contacts.filter((c) => {
      if (memberIds.has(c.id)) return false;
      if (!addFilter.trim()) return true;
      const q = addFilter.toLocaleLowerCase();
      return (
        c.name.toLocaleLowerCase().includes(q)
        || (c.sector || "").toLocaleLowerCase().includes(q)
      );
    })
  ), [contacts, memberIds, addFilter]);

  async function salvarNome(event) {
    event.preventDefault();
    const trimmed = name.trim();
    if (trimmed.length < 2) {
      toast("O nome do grupo deve ter ao menos 2 caracteres.", "error");
      return;
    }
    setSaving(true);
    try {
      const updated = await api.patch(`/chat/groups/${conversation.id}`, { name: trimmed });
      toast(`Grupo renomeado para "${updated.display_name}".`);
      onUpdated(updated);
    } catch (error) {
      toast(error.message, "error");
    } finally {
      setSaving(false);
    }
  }

  async function adicionarMembros() {
    if (selectedToAdd.length === 0) return;
    setSaving(true);
    try {
      const updated = await api.post(`/chat/groups/${conversation.id}/members`, {
        participant_ids: selectedToAdd,
      });
      setSelectedToAdd([]);
      toast("Participante(s) adicionado(s) ao grupo.");
      onUpdated(updated);
    } catch (error) {
      toast(error.message, "error");
    } finally {
      setSaving(false);
    }
  }

  async function removerMembro(member) {
    setSaving(true);
    try {
      await api.del(`/chat/groups/${conversation.id}/members/${member.id}`);
      toast(`${member.name} removido do grupo.`);
      onUpdated({
        ...conversation,
        participants: conversation.participants.filter((p) => p.id !== member.id),
      });
    } catch (error) {
      toast(error.message, "error");
    } finally {
      setSaving(false);
    }
  }

  async function sairDoGrupo() {
    setSaving(true);
    try {
      await api.post(`/chat/groups/${conversation.id}/leave`, {});
      toast(`Você saiu do grupo "${conversation.display_name}".`);
      onLeftGroup(conversation.id);
    } catch (error) {
      toast(error.message, "error");
    } finally {
      setSaving(false);
    }
  }

  const toggleAdd = (id) => setSelectedToAdd((cur) => (
    cur.includes(id) ? cur.filter((x) => x !== id) : [...cur, id]
  ));

  return (
    <Modal
      title={`Configurações do grupo · ${conversation.display_name}`}
      wide
      onClose={onClose}
      footer={<>
        <button
          type="button"
          className="btn btn-danger btn-sm"
          style={{ marginRight: "auto" }}
          disabled={saving}
          onClick={sairDoGrupo}
        >
          Sair do grupo
        </button>
        <button type="button" className="btn btn-primary btn-sm" onClick={onClose} disabled={saving}>
          Fechar
        </button>
      </>}
    >
      <form onSubmit={salvarNome} style={{ display: "flex", gap: 8, alignItems: "flex-end", marginBottom: 16 }}>
        <div className="fg" style={{ flex: 1, marginBottom: 0 }}>
          <label className="fl" htmlFor="edit-group-name">Nome do grupo</label>
          <input
            id="edit-group-name"
            className="fi"
            minLength={2}
            maxLength={120}
            required
            value={name}
            onChange={(e) => setName(e.target.value)}
            disabled={saving}
          />
        </div>
        <button
          type="submit"
          className="btn btn-primary btn-sm"
          disabled={saving || name.trim().length < 2 || name.trim() === (conversation.name || "")}
        >
          Renomear
        </button>
      </form>

      <div className="fg">
        <label className="fl">Participantes ({conversation.participants.length})</label>
        <div className="role-permissions" style={{ maxHeight: 190, margin: 0 }}>
          {conversation.participants.map((member) => {
            const badge = ONLINE_BADGE[member.online_status] || ONLINE_BADGE.OFFLINE;
            const isCreator = member.id === conversation.created_by_user_id;
            const isMe = member.id === currentUserId;
            return (
              <div
                key={member.id}
                className="role-permission"
                style={{ justifyContent: "space-between", alignItems: "center" }}
              >
                <div style={{ display: "flex", alignItems: "center", gap: 8, minWidth: 0 }}>
                  <UserAvatar
                    user={{
                      nome: member.name,
                      foto_perfil: member.foto_perfil,
                      status_presenca: member.is_online ? member.status_presenca : "ausente",
                    }}
                    size={28}
                    showStatus
                  />
                  <div>
                    <div style={{ display: "flex", alignItems: "center", gap: 6, flexWrap: "wrap" }}>
                      <strong>{member.name}{isMe ? " (você)" : ""}</strong>
                      {isCreator && <span className="trigger-pill">Criador</span>}
                      <span className={`badge ${badge.cls}`} style={{ fontSize: 9.5, padding: "1px 6px" }}>
                        <span className="bd" />
                        {badge.label}
                      </span>
                    </div>
                    <span className="card-sub">{member.sector || member.role_nome}</span>
                  </div>
                </div>
                {canManageMembers && !isMe && (
                  <button
                    type="button"
                    className="btn btn-ghost btn-sm"
                    disabled={saving}
                    onClick={() => removerMembro(member)}
                  >
                    Remover
                  </button>
                )}
              </div>
            );
          })}
        </div>
      </div>

      <div className="fg" style={{ marginBottom: 0 }}>
        <label className="fl" htmlFor="add-member-search">
          Adicionar participantes ({selectedToAdd.length} selecionado(s))
        </label>
        <div style={{ display: "flex", gap: 8, marginBottom: 8 }}>
          <input
            id="add-member-search"
            className="fi"
            type="search"
            placeholder="Filtrar colegas disponíveis…"
            value={addFilter}
            onChange={(e) => setAddFilter(e.target.value)}
          />
          <button
            type="button"
            className="btn btn-primary btn-sm"
            disabled={saving || selectedToAdd.length === 0}
            onClick={adicionarMembros}
          >
            + Adicionar
          </button>
        </div>
        {availableContacts.length === 0 ? (
          <div className="card-sub">Todos os contatos disponíveis já fazem parte deste grupo.</div>
        ) : (
          <div className="role-permissions" style={{ maxHeight: 170, margin: 0 }}>
            {availableContacts.map((c) => (
              <label className="role-permission" key={c.id}>
                <input
                  type="checkbox"
                  checked={selectedToAdd.includes(c.id)}
                  onChange={() => toggleAdd(c.id)}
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
        )}
      </div>
    </Modal>
  );
}
