import { useEffect, useRef } from "react";
import { useQueryClient } from "@tanstack/react-query";

import { supabase } from "../auth/supabase";
import { watchKeys } from "./useWatch";

type RealtimeEvent = {
  type: string;
  event_id?: string;
  aggregate_type?: string;
  aggregate_id?: string;
  actor_id?: string | null;
  payload?: Record<string, unknown>;
  created_at?: string;
};

type Props = {
  videoId: string;
  creatorId?: string | null;
  enabled?: boolean;
};

const WS_URL = import.meta.env.VITE_REALTIME_WS_URL?.trim();

const MAX_RECONNECT_DELAY = 30_000;

export function useWatchRealtime({
  videoId,
  creatorId,
  enabled = true,
}: Props) {
  const queryClient = useQueryClient();

  const socketRef = useRef<WebSocket | null>(null);
  const reconnectTimerRef = useRef<number | null>(null);
  const reconnectAttemptsRef = useRef(0);
  const mountedRef = useRef(false);

  useEffect(() => {
    if (!enabled || !videoId || !WS_URL || !supabase) {
      return;
    }

    mountedRef.current = true;

    let intentionalClose = false;

    function invalidate(key: readonly unknown[]) {
      void queryClient.invalidateQueries({ queryKey: key });
    }

    function handleEvent(event: RealtimeEvent) {
      const payload = event.payload ?? {};

      switch (event.type) {
        case "video.reaction.changed": {
          const eventVideoId = String(
            payload.video_id ?? event.aggregate_id ?? "",
          );

          if (eventVideoId) {
            invalidate(watchKeys.reactions(eventVideoId));
          }

          break;
        }

        case "creator.subscription.changed": {
          const eventCreatorId = String(
            payload.creator_id ?? event.aggregate_id ?? "",
          );

          if (eventCreatorId) {
            invalidate(watchKeys.subscription(eventCreatorId));
          }

          break;
        }

        case "comment.created":
        case "comment.deleted": {
          const eventVideoId = String(
            payload.video_id ?? event.aggregate_id ?? "",
          );

          if (eventVideoId) {
            invalidate(watchKeys.comments(eventVideoId));
          }

          const commentId = payload.comment_id;

          if (typeof commentId === "string") {
            invalidate(watchKeys.replies(commentId));
          }

          break;
        }

        case "comment.reaction.changed": {
          const commentId = payload.comment_id;

          if (typeof commentId === "string") {
            invalidate(watchKeys.commentReactions(commentId));
          }

          break;
        }

        case "notification.created":
        case "notification.read": {
          invalidate(watchKeys.notifications);
          break;
        }

        default:
          break;
      }
    }

    async function connect() {
      if (!mountedRef.current || intentionalClose) return;

      try {
        const {
          data: { session },
          error,
        } = await supabase!.auth.getSession();

        if (error || !session?.access_token) {
          scheduleReconnect();
          return;
        }

        if (!mountedRef.current || intentionalClose) return;

        const socket = new WebSocket(WS_URL!);
        socketRef.current = socket;

        socket.onopen = () => {
          if (!mountedRef.current) {
            socket.close();
            return;
          }

          // The first message authenticates the connection.
          socket.send(
            JSON.stringify({
              type: "auth",
              access_token: session.access_token,
            }),
          );
        };

        socket.onmessage = (message) => {
          let event: RealtimeEvent & {
            type: string;
          };

          try {
            event = JSON.parse(message.data);
          } catch {
            return;
          }

          if (event.type === "authenticated") {
            reconnectAttemptsRef.current = 0;

            socket.send(
              JSON.stringify({
                type: "subscribe",
                resource_type: "video",
                resource_id: videoId,
              }),
            );

            if (creatorId) {
              socket.send(
                JSON.stringify({
                  type: "subscribe",
                  resource_type: "creator",
                  resource_id: creatorId,
                }),
              );
            }

            // Refresh data after connecting or reconnecting.
            invalidate(watchKeys.reactions(videoId));
            invalidate(watchKeys.comments(videoId));

            if (creatorId) {
              invalidate(watchKeys.subscription(creatorId));
            }

            invalidate(watchKeys.notifications);

            return;
          }

          if (event.type === "pong") {
            return;
          }

          if (event.type === "error") {
            console.error("Realtime connection error:", event);
            return;
          }

          handleEvent(event);
        };

        socket.onerror = () => {
          socket.close();
        };

        socket.onclose = () => {
          if (socketRef.current === socket) {
            socketRef.current = null;
          }

          if (mountedRef.current && !intentionalClose) {
            scheduleReconnect();
          }
        };
      } catch (error) {
        console.error("Could not establish realtime connection:", error);
        scheduleReconnect();
      }
    }

    function scheduleReconnect() {
      if (!mountedRef.current || intentionalClose) return;

      if (reconnectTimerRef.current !== null) {
        window.clearTimeout(reconnectTimerRef.current);
      }

      const delay = Math.min(
        1_000 * 2 ** reconnectAttemptsRef.current,
        MAX_RECONNECT_DELAY,
      );

      reconnectAttemptsRef.current += 1;

      reconnectTimerRef.current = window.setTimeout(() => {
        reconnectTimerRef.current = null;
        void connect();
      }, delay);
    }

    const pingInterval = window.setInterval(() => {
      const socket = socketRef.current;

      if (socket?.readyState === WebSocket.OPEN) {
        socket.send(JSON.stringify({ type: "ping" }));
      }
    }, 25_000);

    void connect();

    return () => {
      mountedRef.current = false;
      intentionalClose = true;

      window.clearInterval(pingInterval);

      if (reconnectTimerRef.current !== null) {
        window.clearTimeout(reconnectTimerRef.current);
        reconnectTimerRef.current = null;
      }

      const socket = socketRef.current;
      socketRef.current = null;

      if (socket) {
        socket.close();
      }
    };
  }, [videoId, creatorId, enabled, queryClient]);
}
