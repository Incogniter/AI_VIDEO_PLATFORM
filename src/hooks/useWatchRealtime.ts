import { useEffect } from "react";
import { useQueryClient } from "@tanstack/react-query";

import { supabase } from "../auth/supabase";
import { watchKeys } from "./useWatch";

type RealtimePayload = {
  video_id?: string;
  creator_id?: string;
  comment_id?: string;
  parent_id?: string | null;
  actor_id?: string | null;
  reaction?: string | null;
  action?: string;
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
    // VIDEO REACTION
    // =====================================================

    const handleVideoReaction = (payload: RealtimePayload) => {
      if (payload.video_id && payload.video_id !== videoId) {
        return;
      }

      invalidate(watchKeys.reactions(videoId));
    };

    // =====================================================
    // COMMENT CREATED
    // =====================================================

    const handleCommentCreated = (payload: RealtimePayload) => {
      if (payload.video_id && payload.video_id !== videoId) {
        return;
      }

      // Refresh top-level comments.
      invalidate(watchKeys.comments(videoId));

      // If this is a reply, refresh its parent's replies.
      if (typeof payload.parent_id === "string") {
        invalidate(watchKeys.replies(payload.parent_id));
      }
    };

    // =====================================================
    // COMMENT DELETED
    // =====================================================

    const handleCommentDeleted = (payload: RealtimePayload) => {
      if (payload.video_id && payload.video_id !== videoId) {
        return;
      }

      invalidate(watchKeys.comments(videoId));

      // If the deleted comment was a reply, refresh its parent.
      if (typeof payload.parent_id === "string") {
        invalidate(watchKeys.replies(payload.parent_id));
      }
    };

    // =====================================================
    // COMMENT REACTION
    // =====================================================

    const handleCommentReaction = (payload: RealtimePayload) => {
      if (typeof payload.comment_id !== "string") {
        return;
      }

      invalidate(watchKeys.commentReactions(payload.comment_id));
    };

    // =====================================================
    // CREATOR SUBSCRIPTION
    // =====================================================

    const handleCreatorSubscription = (payload: RealtimePayload) => {
      if (creatorId && payload.creator_id && payload.creator_id !== creatorId) {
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
    // CHANNEL SUBSCRIPTIONS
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

        // Watch realtime requires authentication.
        if (error || !session?.access_token) {
          console.info(
            "[Watch Realtime] Authentication required. Skipping subscription.",
            error,
          );
          return;
        }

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

              if (status === "SUBSCRIBED" && creatorId) {
                invalidate(watchKeys.subscription(creatorId));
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
