import { useEffect, useRef } from "react";
import { api, WS_URL } from "../api";

/** WebSocket autenticado, com reconexão exponencial e ping para manter a conexão viva. */
export function useRealtime(token, onMessage, onStatus) {
  const handler = useRef(onMessage);
  const status = useRef(onStatus);
  handler.current = onMessage;
  status.current = onStatus;

  useEffect(() => {
    if (!token) return;
    let ws, retry = 0, timer, ping, closed = false;

    const scheduleReconnect = () => {
      if (!closed) timer = setTimeout(connect, Math.min(30000, 1000 * 2 ** retry++));
    };

    const connect = async () => {
      try {
        const { ticket } = await api.post("/auth/ws-ticket", {});
        if (closed) return;
        ws = new WebSocket(`${WS_URL}?ticket=${encodeURIComponent(ticket)}`);
      } catch {
        status.current?.(false);
        scheduleReconnect();
        return;
      }

      ws.onopen = () => {
        retry = 0;
        status.current?.(true);
        ping = setInterval(() => ws.readyState === 1 && ws.send("ping"), 25000);
      };
      ws.onmessage = (e) => {
        try { handler.current(JSON.parse(e.data)); } catch { /* ignora lixo */ }
      };
      ws.onclose = (event) => {
        clearInterval(ping);
        if (closed) return;
        status.current?.(false);
        if (event.code === 4401) {
          api.get("/auth/me")
            .then(() => scheduleReconnect())
            .catch((error) => {
              if (!closed && error.status !== 401) scheduleReconnect();
            });
          return;
        }
        scheduleReconnect();
      };
    };

    connect();
    return () => {
      closed = true;
      clearTimeout(timer);
      clearInterval(ping);
      ws?.close();
    };
  }, [token]);
}
