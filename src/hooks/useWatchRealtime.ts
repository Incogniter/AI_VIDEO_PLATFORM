import { useEffect } from "react";
import { useQueryClient } from "@tanstack/react-query";

import { supabase } from "../auth/supabase";
import { watchKeys } from "./useWatch";

type RealtimePayload = {
  video_id?: string;
  creator_id?: string;
  comment_id?: string;
  actor_id?: string | null;
  reaction?: string | null;
  [key: string]: unknown;
};

type Props = {
  videoId: string;
  creatorId?: string | null;
  enabled?: boolean;
};

export function useWatchRealtime({
  videoId,
  creatorId,
  enabled = true,
}: Props) {
  const queryClient = useQueryClient();

  useEffect(() => {
    if (!enabled || !videoId || !supabase) {
      return;
    }

    const client = supabase;

    let disposed = false;

    const videoTopic = `watch:video:${videoId}`;

    const creatorTopic = creatorId ? `watch:creator:${creatorId}` : null;

    // =====================================================
    // QUERY INVALIDATION
    // =====================================================

    const invalidate = (queryKey: readonly unknown[]) => {
      if (disposed) return;

      void queryClient.invalidateQueries({
        queryKey,
      });
    };

    // =====================================================
    // VIDEO EVENTS
    // =====================================================

    const handleVideoReaction = (payload: RealtimePayload) => {
      const eventVideoId = payload.video_id;

      if (eventVideoId && eventVideoId !== videoId) {
        return;
      }

      invalidate(watchKeys.reactions(videoId));
    };

    const handleCommentCreated = (payload: RealtimePayload) => {
      const eventVideoId = payload.video_id;

      if (eventVideoId && eventVideoId !== videoId) {
        return;
      }

      invalidate(watchKeys.comments(videoId));

      if (typeof payload.comment_id === "string") {
        invalidate(watchKeys.replies(payload.comment_id));
      }
    };

    const handleCommentDeleted = (payload: RealtimePayload) => {
      const eventVideoId = payload.video_id;

      if (eventVideoId && eventVideoId !== videoId) {
        return;
      }

      invalidate(watchKeys.comments(videoId));

      if (typeof payload.comment_id === "string") {
        invalidate(watchKeys.replies(payload.comment_id));
      }
    };

    const handleCommentReaction = (payload: RealtimePayload) => {
      if (typeof payload.comment_id !== "string") {
        return;
      }

      invalidate(watchKeys.commentReactions(payload.comment_id));
    };

    // =====================================================
    // CREATOR EVENTS
    // =====================================================

    const handleCreatorSubscription = (payload: RealtimePayload) => {
      const eventCreatorId = payload.creator_id;

      if (creatorId && eventCreatorId && eventCreatorId !== creatorId) {
        return;
      }

      if (creatorId) {
        invalidate(watchKeys.subscription(creatorId));
      }
    };

    // =====================================================
    // RECOVERY
    // =====================================================

    const refreshWatchData = () => {
      if (disposed || document.visibilityState === "hidden") {
        return;
      }

      invalidate(watchKeys.reactions(videoId));
      invalidate(watchKeys.comments(videoId));

      if (creatorId) {
        invalidate(watchKeys.subscription(creatorId));
      }
    };

    // =====================================================
    // SUBSCRIBE
    // =====================================================

    let videoChannel: ReturnType<typeof client.channel> | null = null;

    let creatorChannel: ReturnType<typeof client.channel> | null = null;

    async function subscribe() {
      try {
        const {
          data: { session },
          error,
        } = await client.auth.getSession();

        if (disposed) return;

        if (error || !session?.access_token) {
          console.warn("[Watch Realtime] No authenticated session.", error);
          return;
        }

        // Authenticate Supabase Realtime with the current JWT.
        await client.realtime.setAuth(session.access_token);

        if (disposed) return;

        // -------------------------------------------------
        // VIDEO CHANNEL
        // -------------------------------------------------

        videoChannel = client
          .channel(videoTopic, {
            config: {
              private: true,
            },
          })
          .on(
            "broadcast",
            { event: "video.reaction.changed" },
            ({ payload }) => {
              handleVideoReaction(payload as RealtimePayload);
            },
          )
          .on("broadcast", { event: "comment.created" }, ({ payload }) => {
            handleCommentCreated(payload as RealtimePayload);
          })
          .on("broadcast", { event: "comment.deleted" }, ({ payload }) => {
            handleCommentDeleted(payload as RealtimePayload);
          })
          .on(
            "broadcast",
            { event: "comment.reaction.changed" },
            ({ payload }) => {
              handleCommentReaction(payload as RealtimePayload);
            },
          )
          .subscribe((status, error) => {
            console.info("[Watch Video Realtime]", {
              topic: videoTopic,
              status,
              error: error?.message,
            });

            if (status === "SUBSCRIBED") {
              refreshWatchData();
            }
          });

        // -------------------------------------------------
        // CREATOR CHANNEL
        // -------------------------------------------------

        if (creatorTopic) {
          creatorChannel = client
            .channel(creatorTopic, {
              config: {
                private: true,
              },
            })
            .on(
              "broadcast",
              { event: "creator.subscription.changed" },
              ({ payload }) => {
                handleCreatorSubscription(payload as RealtimePayload);
              },
            )
            .subscribe((status, error) => {
              console.info("[Watch Creator Realtime]", {
                topic: creatorTopic,
                status,
                error: error?.message,
              });

              if (status === "SUBSCRIBED") {
                if (creatorId) {
                  invalidate(watchKeys.subscription(creatorId));
                }
              }
            });
        }
      } catch (error) {
        console.error("[Watch Realtime] Subscription failed:", error);
      }
    }

    // =====================================================
    // BROWSER RECOVERY EVENTS
    // =====================================================

    window.addEventListener("online", refreshWatchData);
    window.addEventListener("focus", refreshWatchData);

    document.addEventListener("visibilitychange", refreshWatchData);

    void subscribe();

    // =====================================================
    // CLEANUP
    // =====================================================

    return () => {
      disposed = true;

      window.removeEventListener("online", refreshWatchData);
      window.removeEventListener("focus", refreshWatchData);

      document.removeEventListener("visibilitychange", refreshWatchData);

      if (videoChannel) {
        void client.removeChannel(videoChannel);
      }

      if (creatorChannel) {
        void client.removeChannel(creatorChannel);
      }
    };
  }, [videoId, creatorId, enabled, queryClient]);
}
