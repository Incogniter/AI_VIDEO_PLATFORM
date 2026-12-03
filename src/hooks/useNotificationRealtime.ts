import { useEffect } from "react";
import { useQueryClient } from "@tanstack/react-query";

import { supabase } from "../auth/supabase";
import { watchKeys } from "./useWatch";

const WS_URL = import.meta.env.VITE_REALTIME_WS_URL?.trim();
const MAX_RECONNECT_DELAY = 30_000;

export function useNotificationRealtime(userId: string | undefined) {
  const queryClient = useQueryClient();

  useEffect(() => {
    if (!userId || !WS_URL || !supabase) return;

    let disposed = false;
    let socket: WebSocket | null = null;
    let reconnectTimer: number | null = null;
    let reconnectAttempts = 0;

    const refreshNotifications = () => {
      void queryClient.invalidateQueries({
        queryKey: watchKeys.notifications,
      });
    };

    async function connect() {
      if (disposed) return;

      try {
        const {
          data: { session },
          error,
        } = await supabase!.auth.getSession();

        if (error || !session?.access_token || disposed) {
          scheduleReconnect();
          return;
        }

        const currentSocket = new WebSocket(WS_URL!);
        socket = currentSocket;

        currentSocket.onopen = () => {
          currentSocket.send(
            JSON.stringify({
              type: "auth",
              access_token: session.access_token,
            }),
          );
        };

        currentSocket.onmessage = (message) => {
          let event: {
            type?: string;
            payload?: {
              recipient_id?: string;
            };
          };

          try {
            event = JSON.parse(message.data);
          } catch {
            return;
          }

          if (event.type === "connection.ready") {
            reconnectAttempts = 0;
            refreshNotifications();
            return;
          }

          if (
            event.type === "notification.created" ||
            event.type === "notification.read"
          ) {
            const recipientId = event.payload?.recipient_id;

            if (!recipientId || recipientId === userId) {
              refreshNotifications();
            }
          }

          if (event.type === "pong" || event.type === "error") {
            return;
          }
        };

        currentSocket.onerror = () => {
          currentSocket.close();
        };

        currentSocket.onclose = () => {
          if (socket === currentSocket) {
            socket = null;
          }

          scheduleReconnect();
        };
      } catch (error) {
        console.error("Notification WebSocket connection failed:", error);
        scheduleReconnect();
      }
    }

    function scheduleReconnect() {
      if (disposed || reconnectTimer !== null) return;

      const delay = Math.min(
        1000 * 2 ** reconnectAttempts,
        MAX_RECONNECT_DELAY,
      );

      reconnectAttempts += 1;

      reconnectTimer = window.setTimeout(() => {
        reconnectTimer = null;
        void connect();
      }, delay);
    }

    const pingInterval = window.setInterval(() => {
      if (socket?.readyState === WebSocket.OPEN) {
        socket.send(JSON.stringify({ type: "ping" }));
      }
    }, 25_000);

    void connect();

    return () => {
      disposed = true;

      window.clearInterval(pingInterval);

      if (reconnectTimer !== null) {
        window.clearTimeout(reconnectTimer);
      }

      socket?.close();
      socket = null;
    };
  }, [userId, queryClient]);
}
