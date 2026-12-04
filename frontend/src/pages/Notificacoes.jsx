export default function Notificacoes({ notifs, clear, onOpenProtocol }) {
  return (
    <div className="card">
      <div className="card-hd">
        <div><div className="card-title">Notificações em tempo real</div><div className="card-sub">{notifs.length} evento(s)</div></div>
        {notifs.length > 0 && <button className="btn btn-ghost btn-sm" onClick={clear}>Limpar</button>}
      </div>
      {notifs.length === 0 ? (
        <div className="empty"><div className="empty-icon">🔔</div>
          <div className="empty-text">Sem notificações ainda. Crie ou atualize um protocolo para ver as notificações em tempo real.</div></div>
      ) : (
        notifs.map((n) => (
          <button type="button" className="notif-item notif-link" key={n.id}
                  onClick={n.protocolo ? () => onOpenProtocol(n.protocolo) : undefined}
                  disabled={!n.protocolo}
                  aria-label={n.protocolo ? `Abrir protocolo ${n.protocolo}: ${n.mensagem}` : undefined}>
            <div className={`notif-icon ${n.tipo === "novo_protocolo" ? "ni-new" : "ni-update"}`}>
              {n.tipo === "novo_protocolo" ? "📋" : "🔄"}
            </div>
            <div>
              <div className="notif-msg">{n.mensagem}</div>
              <div className="notif-time">{n.timestamp ? new Date(n.timestamp).toLocaleTimeString("pt-BR") : "agora"}</div>
            </div>
          </button>
        ))
      )}
    </div>
  );
}
