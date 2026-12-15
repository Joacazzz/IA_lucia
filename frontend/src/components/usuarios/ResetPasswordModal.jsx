import { useState } from "react";
import { api } from "../../services/api";
import Modal from "../ui/Modal";
import { useToast } from "../ui/Toasts";

export default function ResetPasswordModal({ resetting, currentUserId, onClose, onLogout }) {
  const toast = useToast();
  const [newPassword, setNewPassword] = useState("");
  const [saving, setSaving] = useState(false);

  async function resetPassword(event) {
    event.preventDefault();
    setSaving(true);
    try {
      await api.post(`/usuarios/${resetting.id}/reset-senha`, { senha_nova: newPassword });
      toast("Senha redefinida. O usuário precisará entrar novamente.");
      const resetOwnAccount = resetting.id === currentUserId;
      onClose();
      if (resetOwnAccount) onLogout();
    } catch (e) {
      toast(e.message, "error");
    } finally {
      setSaving(false);
    }
  }

  return (
    <Modal
      title={`Redefinir senha: ${resetting.nome}`}
      onClose={onClose}
      footer={<>
        <button className="btn btn-ghost btn-sm" onClick={onClose}>Cancelar</button>
        <button className="btn btn-primary btn-sm" type="submit" form="reset-user-form" disabled={saving || newPassword.length < 8}>
          {saving ? "Salvando…" : "Redefinir senha"}
        </button>
      </>}
    >
      <form id="reset-user-form" className="role-form" style={{ padding: 0 }} onSubmit={resetPassword}>
        <div className="fg">
          <label className="fl" htmlFor="reset-user-password">Nova senha *</label>
          <input
            id="reset-user-password"
            className="fi"
            type="password"
            autoComplete="new-password"
            minLength={8}
            maxLength={72}
            required
            value={newPassword}
            onChange={(event) => setNewPassword(event.target.value)}
          />
        </div>
        <div className="card-sub">As sessões existentes serão encerradas.</div>
      </form>
    </Modal>
  );
}
