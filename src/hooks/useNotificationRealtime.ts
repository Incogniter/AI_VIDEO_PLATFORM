import { useEffect } from "react";
import { useQueryClient } from "@tanstack/react-query";

import { supabase } from "../auth/supabase";
import { watchKeys } from "./useWatch";

const WS_URL = import.meta.env.VITE_REALTIME_WS_URL?.trim();

const MAX_RECONNECT_DELAY = 30_000;
const INITIAL_RECONNECT_DELAY = 1_000;

export function useNotificationRealtime(userId: string | undefined) {
  const queryClient = useQueryClient();

  useEffect(() => {
    if (!userId || !WS_URL || !supabase) return;

    let disposed = false;
    let connecting = false;

    let socket: WebSocket | null = null;
    let reconnectTimer: number | null = null;

    let reconnectAttempts = 0;

    const refreshNotifications = () => {
      if (disposed) return;

      void queryClient.invalidateQueries({
        queryKey: watchKeys.notifications,
      });
    };

    function scheduleReconnect() {
      if (disposed || reconnectTimer !== null) return;

      const exponentialDelay = Math.min(
        INITIAL_RECONNECT_DELAY * 2 ** reconnectAttempts,
        MAX_RECONNECT_DELAY,
      );

      // Add jitter to avoid synchronized reconnect attempts.
      const delay = Math.round(exponentialDelay * (0.8 + Math.random() * 0.4));

      reconnectAttempts += 1;

      reconnectTimer = window.setTimeout(() => {
        reconnectTimer = null;
        void connect();
      }, delay);
    }

    async function connect() {
      if (
        disposed ||
        connecting ||
        socket?.readyState === WebSocket.OPEN ||
        socket?.readyState === WebSocket.CONNECTING
      ) {
        return;
      }

      connecting = true;

      try {
        const {
          data: { session },
          error,
        } = await supabase!.auth.getSession();

        if (disposed) return;

        if (error || !session?.access_token) {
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

            // Recover events missed while disconnected.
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
        console.error("[Notifications] WebSocket connection failed:", error);

        scheduleReconnect();
      } finally {
        connecting = false;
      }
    }

    function handleBrowserRecovery() {
      if (document.visibilityState === "hidden") return;

      // This is event-driven recovery, not polling.
      refreshNotifications();

      if (!socket || socket.readyState === WebSocket.CLOSED) {
        void connect();
      }
    }

    const pingInterval = window.setInterval(() => {
      if (socket?.readyState === WebSocket.OPEN) {
        socket.send(JSON.stringify({ type: "ping" }));
      }
    }, 25_000);

    window.addEventListener("online", handleBrowserRecovery);
    window.addEventListener("focus", handleBrowserRecovery);
    document.addEventListener("visibilitychange", handleBrowserRecovery);

    void connect();

    return () => {
      disposed = true;

      window.clearInterval(pingInterval);

      window.removeEventListener("online", handleBrowserRecovery);
      window.removeEventListener("focus", handleBrowserRecovery);

      document.removeEventListener("visibilitychange", handleBrowserRecovery);

      if (reconnectTimer !== null) {
        window.clearTimeout(reconnectTimer);
      }

      socket?.close();
      socket = null;
    };
  }, [userId, queryClient]);
}
