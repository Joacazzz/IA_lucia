import { useCallback, useEffect, useRef } from "react";
import { api, WS_URL } from "../services/api";

/** WebSocket autenticado, com reconexão exponencial, ping e envio JSON. */
export function useRealtime(token, onMessage, onStatus) {
  const handler = useRef(onMessage);
  const status = useRef(onStatus);
  const socketRef = useRef(null);
  handler.current = onMessage;
  status.current = onStatus;

  const sendJson = useCallback((payload) => {
    const ws = socketRef.current;
    if (!ws || ws.readyState !== 1) return false;
    try {
      ws.send(JSON.stringify(payload));
      return true;
    } catch {
      return false;
    }
  }, []);

  useEffect(() => {
    if (!token) {
      socketRef.current = null;
      return;
    }
    let ws, retry = 0, timer, ping, closed = false;

    const scheduleReconnect = () => {
      if (!closed) timer = setTimeout(connect, Math.min(30000, 1000 * 2 ** retry++));
    };

    const connect = async () => {
      try {
        const { ticket } = await api.post("/auth/ws-ticket", {});
        if (closed) return;
        ws = new WebSocket(`${WS_URL}?ticket=${encodeURIComponent(ticket)}`);
        socketRef.current = ws;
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
        if (socketRef.current === ws) socketRef.current = null;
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
      if (socketRef.current === ws) socketRef.current = null;
      ws?.close();
    };
  }, [token]);

  return sendJson;
}
