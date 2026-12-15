import { PresenceBadge, UserAvatar } from "../ui/Badges";
import { formatCpf, formatPhone } from "../../utils/format";

const ROLE_BADGE_CLASS = {
  master: "b-pur",
  admin: "b-acc",
  operator: "b-grn",
  atendente: "b-grn",
  user: "b-gray",
};

export default function UsersTable({
  usuarios,
  deptos,
  currentUserId,
  canUpdate,
  saving,
  canTouchAccount,
  onStartApproving,
  onReject,
  onStartEditing,
  onResetPassword,
  onToggleActive,
}) {
  if (usuarios.length === 0) {
    return (
      <div className="empty">
        <div className="empty-icon">👥</div>
        <div className="empty-text">Nenhum usuário corresponde aos filtros selecionados.</div>
      </div>
    );
  }

  return (
    <table>
      <thead>
        <tr>
          <th>Usuário</th>
          <th>Role</th>
          <th>Setor</th>
          <th>Presença / Conta</th>
          <th style={{ width: 220 }}></th>
        </tr>
      </thead>
      <tbody>
        {usuarios.map((account) => {
          const contactParts = [
            account.telefone ? formatPhone(account.telefone) : null,
            account.cpf ? `CPF ${formatCpf(account.cpf)}` : null,
          ].filter(Boolean);
          const deptoObj = account.departamento_chave
            ? deptos.find((d) => d.chave === account.departamento_chave)
            : null;
          const setorNome = account.departamento_nome || deptoObj?.nome || account.departamento_chave;
          const setorIcone = account.departamento_icone || deptoObj?.icone || "";
          const touchable = canTouchAccount(account);

          return (
            <tr key={account.id} style={{ opacity: account.ativo ? 1 : 0.65 }}>
              <td>
                <div className="user-table-cell">
                  <UserAvatar user={account} size={36} showStatus />
                  <div style={{ minWidth: 0 }}>
                    <div className="cell-primary">
                      <strong style={{ color: "var(--t)" }}>{account.nome}</strong>
                      {account.id === currentUserId && <span className="trigger-pill">Você</span>}
                    </div>
                    <div className="cell-sub">{account.email}</div>
                    {contactParts.length > 0 && (
                      <div className="cell-sub">{contactParts.join(" · ")}</div>
                    )}
                  </div>
                </div>
              </td>
              <td>
                <span className={`badge ${ROLE_BADGE_CLASS[account.papel] || "b-gray"}`}>
                  <span className="bd" />
                  {account.papel_nome || account.papel}
                </span>
              </td>
              <td>
                {setorNome ? (
                  <span className="depto-tag">
                    {setorIcone ? `${setorIcone} ` : ""}{setorNome}
                  </span>
                ) : (
                  <span className="cell-sub">Sem setor</span>
                )}
              </td>
              <td>
                <div style={{ display: "flex", flexDirection: "column", gap: 4, alignItems: "flex-start" }}>
                  {account.pendente_aprovacao ? (
                    <span className="badge b-amb">
                      <span className="bd" />
                      Pendente de aprovação
                    </span>
                  ) : (
                    <>
                      <PresenceBadge status={account.status_presenca} />
                      <span
                        className="cell-sub"
                        style={{ color: account.ativo ? "var(--grn)" : "var(--red)", marginTop: 0 }}
                      >
                        {account.ativo ? "Conta ativa" : "Conta inativa"}
                      </span>
                    </>
                  )}
                </div>
              </td>
              <td>
                {canUpdate && touchable ? (
                  <div className="row-actions">
                    {account.pendente_aprovacao ? (
                      <>
                        <button
                          type="button"
                          className="btn btn-primary btn-sm"
                          onClick={() => onStartApproving(account)}
                          disabled={saving}
                        >
                          Aprovar
                        </button>
                        <button
                          type="button"
                          className="btn btn-danger btn-sm"
                          onClick={() => onReject(account)}
                          disabled={saving}
                        >
                          Rejeitar
                        </button>
                      </>
                    ) : (
                      <>
                        <button
                          type="button"
                          className="btn btn-ghost btn-sm"
                          onClick={() => onStartEditing(account)}
                        >
                          Editar
                        </button>
                        <button
                          type="button"
                          className="btn btn-ghost btn-sm"
                          onClick={() => onResetPassword(account)}
                        >
                          Senha
                        </button>
                        {account.id !== currentUserId && (
                          <button
                            type="button"
                            className={account.ativo ? "btn btn-danger btn-sm" : "btn btn-ghost btn-sm"}
                            onClick={() => onToggleActive(account)}
                            disabled={saving}
                          >
                            {account.ativo ? "Desativar" : "Reativar"}
                          </button>
                        )}
                      </>
                    )}
                  </div>
                ) : canUpdate ? (
                  <div className="row-actions">
                    <span className="trigger-pill" title="Gerenciamento exclusivo de MASTER">
                      Protegido (MASTER)
                    </span>
                  </div>
                ) : null}
              </td>
            </tr>
          );
        })}
      </tbody>
    </table>
  );
}
