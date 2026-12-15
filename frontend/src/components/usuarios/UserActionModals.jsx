import { useEffect, useState } from "react";
import { api } from "../../services/api";
import { formatCpf } from "../../utils/format";
import Modal from "../ui/Modal";
import { useToast } from "../ui/Toasts";

function toApproveForm(account, assignableRoles) {
  const defaultRole = assignableRoles.some((r) => r.chave === account.papel)
    ? account.papel
    : (assignableRoles[0]?.chave || "user");
  return {
    departamento_chave: account.departamento_chave || "",
    papel: defaultRole,
  };
}

export function ApproveUserModal({ approving, assignableRoles, deptos, onClose, onApproved }) {
  const toast = useToast();
  const [approveForm, setApproveForm] = useState(() => toApproveForm(approving, assignableRoles));
  const [saving, setSaving] = useState(false);

  useEffect(() => {
    setApproveForm(toApproveForm(approving, assignableRoles));
  }, [approving, assignableRoles]);

  async function confirmApprove(event) {
    event.preventDefault();
    if (!approveForm.departamento_chave) {
      toast("Selecione um setor para aprovar o cadastro.", "error");
      return;
    }
    setSaving(true);
    try {
      const updated = await api.post(`/usuarios/${approving.id}/aprovar`, {
        departamento_chave: approveForm.departamento_chave,
        papel: approveForm.papel || undefined,
      });
      onApproved(updated);
      onClose();
      toast(`Cadastro de ${updated.nome} aprovado.`);
    } catch (e) {
      toast(e.message, "error");
    } finally {
      setSaving(false);
    }
  }

  return (
    <Modal
      title={`Aprovar cadastro: ${approving.nome}`}
      onClose={onClose}
      footer={<>
        <button className="btn btn-ghost btn-sm" onClick={onClose} disabled={saving}>
          Cancelar
        </button>
        <button
          className="btn btn-primary btn-sm"
          type="submit"
          form="approve-user-form"
          disabled={saving || !approveForm.departamento_chave}
        >
          {saving ? "Aprovando…" : "Aprovar e liberar acesso"}
        </button>
      </>}
    >
      <form id="approve-user-form" className="role-form" style={{ padding: 0 }} onSubmit={confirmApprove}>
        <div className="card-sub" style={{ marginBottom: 12 }}>
          <strong>{approving.nome}</strong> ({approving.email})
          {approving.cpf ? ` · CPF ${formatCpf(approving.cpf)}` : ""}
        </div>
        <div className="g2">
          <div className="fg">
            <label className="fl" htmlFor="approve-user-sector">Setor *</label>
            <select
              id="approve-user-sector"
              className="fs"
              required
              value={approveForm.departamento_chave}
              onChange={(event) => setApproveForm((cur) => ({ ...cur, departamento_chave: event.target.value }))}
              autoFocus
            >
              <option value="">Selecione o setor…</option>
              {deptos.map((department) => (
                <option key={department.chave} value={department.chave}>
                  {department.icone ? `${department.icone} ` : ""}{department.nome}
                </option>
              ))}
            </select>
          </div>
          <div className="fg">
            <label className="fl" htmlFor="approve-user-role">Role *</label>
            <select
              id="approve-user-role"
              className="fs"
              required
              value={approveForm.papel}
              onChange={(event) => setApproveForm((cur) => ({ ...cur, papel: event.target.value }))}
            >
              {assignableRoles.map((role) => (
                <option key={role.chave} value={role.chave}>{role.nome}</option>
              ))}
            </select>
          </div>
        </div>
        <div className="form-hint">
          Ao aprovar, a conta será ativada imediatamente e o usuário poderá entrar com a senha cadastrada.
        </div>
      </form>
    </Modal>
  );
}

export function RejectUserModal({ rejecting, onClose, onRejected }) {
  const toast = useToast();
  const [saving, setSaving] = useState(false);

  async function confirmReject() {
    setSaving(true);
    try {
      await api.del(`/usuarios/${rejecting.id}`);
      onRejected(rejecting.id);
      onClose();
      toast(`Solicitação de ${rejecting.nome} rejeitada e removida.`);
    } catch (e) {
      toast(e.message, "error");
    } finally {
      setSaving(false);
    }
  }

  return (
    <Modal
      title="Rejeitar solicitação de cadastro"
      onClose={onClose}
      footer={<>
        <button className="btn btn-ghost btn-sm" onClick={onClose} disabled={saving}>
          Cancelar
        </button>
        <button
          className="btn btn-danger btn-sm"
          onClick={confirmReject}
          disabled={saving}
        >
          {saving ? "Removendo…" : "Rejeitar e excluir"}
        </button>
      </>}
    >
      <p>
        Deseja rejeitar e remover a solicitação de cadastro de <strong>{rejecting.nome}</strong> ({rejecting.email})?
      </p>
    </Modal>
  );
}

export function DeactivateUserModal({ account, onClose, onDeactivated }) {
  const toast = useToast();
  const [saving, setSaving] = useState(false);

  async function confirmDeactivate() {
    setSaving(true);
    try {
      const updated = await api.patch(`/usuarios/${account.id}`, { ativo: false });
      onDeactivated(updated);
      onClose();
      toast("Usuário desativado.");
    } catch (e) {
      toast(e.message, "error");
    } finally {
      setSaving(false);
    }
  }

  return (
    <Modal
      title="Desativar usuário"
      onClose={onClose}
      footer={<>
        <button className="btn btn-ghost btn-sm" onClick={onClose} disabled={saving}>Cancelar</button>
        <button className="btn btn-danger btn-sm" onClick={confirmDeactivate} disabled={saving}>
          {saving ? "Desativando…" : "Desativar usuário"}
        </button>
      </>}
    >
      <p>Tem certeza de que deseja desativar a conta de <strong>{account.nome}</strong>?</p>
    </Modal>
  );
}
