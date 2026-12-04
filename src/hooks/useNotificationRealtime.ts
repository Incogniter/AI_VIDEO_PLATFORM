import { useEffect } from "react";
import { useQueryClient } from "@tanstack/react-query";

import { supabase } from "../auth/supabase";
import { watchKeys } from "./useWatch";
import { chatKeys } from "./useChat";
import { markConversationRead } from "../api/chat";

const WS_URL = import.meta.env.VITE_REALTIME_WS_URL?.trim();

const MAX_RECONNECT_DELAY = 30_000;
const INITIAL_RECONNECT_DELAY = 1_000;

type RealtimeEvent = {
  type?: string;
  payload?: {
    recipient_id?: string;
    conversation_id?: string;
    message_id?: string;
    sender_id?: string;
    sender_display_name?: string;
    sender_avatar_url?: string | null;
    content?: string;
    reader_id?: string;
  };
};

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

    const refreshChat = () => {
      if (disposed) return;

      void queryClient.invalidateQueries({
        queryKey: chatKeys.all,
      });
    };

    function getActiveConversationId() {
      if (window.location.pathname !== "/inbox") {
        return null;
      }

      return new URLSearchParams(window.location.search).get("conversation");
    }

    function showChatToast(payload: NonNullable<RealtimeEvent["payload"]>) {
      window.dispatchEvent(
        new CustomEvent("synapse:chat-toast", {
          detail: {
            conversationId: payload.conversation_id,
            senderId: payload.sender_id,
            senderName: payload.sender_display_name || "New message",
            senderAvatar: payload.sender_avatar_url || null,
            content: payload.content || "Sent you a message.",
          },
        }),
      );
    }

    async function handleChatMessage(
      payload: NonNullable<RealtimeEvent["payload"]>,
    ) {
      refreshChat();

      if (!payload.conversation_id) return;

      const activeConversationId = getActiveConversationId();

      if (activeConversationId === payload.conversation_id) {
        try {
          await markConversationRead(payload.conversation_id);
          refreshChat();
        } catch (error) {
          console.error(
            "[Chat] Could not mark active conversation as read:",
            error,
          );
        }

        return;
      }

      showChatToast(payload);
    }

    function handleChatRead(payload: NonNullable<RealtimeEvent["payload"]>) {
      if (!payload.conversation_id) return;

      // The message history API calculates is_read from last_read_at.
      // Refetch the affected conversation's messages and conversation list.
      void queryClient.invalidateQueries({
        queryKey: chatKeys.messages(payload.conversation_id),
      });

      refreshChat();
    }

    function scheduleReconnect() {
      if (disposed || reconnectTimer !== null) return;

      const exponentialDelay = Math.min(
        INITIAL_RECONNECT_DELAY * 2 ** reconnectAttempts,
        MAX_RECONNECT_DELAY,
      );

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
          let event: RealtimeEvent;

          try {
            event = JSON.parse(message.data);
          } catch {
            return;
          }

          if (event.type === "connection.ready") {
            reconnectAttempts = 0;

            refreshNotifications();
            refreshChat();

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

            return;
          }
          if (event.type?.startsWith("chat.")) {
            return;
          }
          if (event.type === "chat.message.created") {
            const payload = event.payload;

            if (payload?.recipient_id && payload.recipient_id !== userId) {
              return;
            }

            if (payload) {
              void handleChatMessage(payload);
            }

            return;
          }

          if (event.type === "chat.message.read") {
            if (event.payload) {
              handleChatRead(event.payload);
            }
          }
        };;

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
        console.error("[Realtime] WebSocket connection failed:", error);

        scheduleReconnect();
      } finally {
        connecting = false;
      }
    }

    function handleBrowserRecovery() {
      if (document.visibilityState === "hidden") return;

      refreshNotifications();
      refreshChat();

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
