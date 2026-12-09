import { useEffect } from "react";
import { useQueryClient } from "@tanstack/react-query";

import { supabase } from "../auth/supabase";
import { watchKeys } from "./useWatch";

type NotificationRealtimePayload = {
  notification_id?: string;
  recipient_id?: string;
  actor_id?: string | null;
  conversation_id?: string | null;
  notification_type?: string;
  is_read?: boolean;
};

export function useNotificationRealtime(userId: string | undefined) {
  const queryClient = useQueryClient();

  useEffect(() => {
    if (!userId || !supabase) return;

    let disposed = false;
    let channelRef: ReturnType<typeof supabase.channel> | null = null;
    let refreshTimer: number | undefined;
    let hasSubscribedOnce = false;

    const client = supabase;
    const topic = `notifications:user:${userId}`;

    const refreshNotifications = () => {
      if (disposed) return;

      window.clearTimeout(refreshTimer);

      refreshTimer = window.setTimeout(() => {
        if (disposed) return;

        void queryClient.invalidateQueries({
          queryKey: watchKeys.notifications,
        });
      }, 300);
    };

    async function subscribe() {
      try {
        const {
          data: { session },
          error,
        } = await client.auth.getSession();

        if (disposed) return;

        if (error || !session?.access_token) {
          console.warn(
            "[Notification Realtime] No authenticated Supabase session.",
            error,
          );
          return;
        }

        await client.realtime.setAuth(session.access_token);

        if (disposed) return;

        const channel = client
          .channel(topic, {
            config: {
              private: true,
            },
          })
          .on("broadcast", { event: "notification.created" }, ({ payload }) => {
            const notification = payload as NotificationRealtimePayload;

            if (
              notification.recipient_id &&
              notification.recipient_id !== userId
            ) {
              return;
            }

            refreshNotifications();
          })
          .on("broadcast", { event: "notification.read" }, ({ payload }) => {
            const notification = payload as NotificationRealtimePayload;

            if (
              notification.recipient_id &&
              notification.recipient_id !== userId
            ) {
              return;
            }

            refreshNotifications();
          })
          .subscribe((status, error) => {
            console.info("[Notification Realtime]", {
              topic,
              status,
              error: error?.message,
            });

            if (status === "SUBSCRIBED") {
              if (hasSubscribedOnce) {
                refreshNotifications();
              }

              hasSubscribedOnce = true;
            }
          });

        if (disposed) {
          void client.removeChannel(channel);
          return;
        }

        channelRef = channel;
      } catch (error) {
        console.error("[Notification Realtime] Subscription failed:", error);
      }
    }

    const handleVisibilityChange = () => {
      if (document.visibilityState === "visible") {
        refreshNotifications();
      }
    };

    const handleOnline = () => {
      refreshNotifications();
    };

    document.addEventListener("visibilitychange", handleVisibilityChange);

    window.addEventListener("online", handleOnline);

    void subscribe();

    return () => {
      disposed = true;

      window.clearTimeout(refreshTimer);

      document.removeEventListener("visibilitychange", handleVisibilityChange);

      window.removeEventListener("online", handleOnline);

      if (channelRef) {
        void client.removeChannel(channelRef);
      }
    };
  }, [userId, queryClient]);
}
