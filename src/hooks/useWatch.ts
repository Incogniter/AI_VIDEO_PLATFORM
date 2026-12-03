import {
  useMutation,
  useQuery,
  useQueryClient,
  type QueryKey,
} from "@tanstack/react-query";

import { ApiError } from "../api/client";

import {
  createComment,
  deleteComment,
  getComments,
  getCommentReactions,
  getNotifications,
  getReplies,
  getSubscription,
  getVideoProgress,
  getVideoReactions,
  markAllNotificationsRead,
  markNotificationRead,
  removeCommentReaction,
  removeVideoReaction,
  saveVideoProgress,
  setCommentReaction,
  setVideoReaction,
  subscribeToCreator,
  unsubscribeFromCreator,
  updateVideoMetadata,
  type CommentReactionSummary,
  type PaginatedComments,
  type SubscriptionSummary,
  type VideoProgress,
  type VideoReaction,
  type VideoReactionSummary,
  type WatchComment,
} from "../api/watch";

// ============================================================
// RETRY CONFIGURATION
// ============================================================

// Every mutation gets:
// - Initial request
// - One retry after a transient failure
// - Rollback only after both attempts fail
//
// Do not retry client-side errors such as 400, 401, 403, 404, 422.

function retryTransientRequest(failureCount: number, error: unknown): boolean {
  if (failureCount >= 1) return false;

  // Retry network errors and errors without an HTTP status.
  if (!(error instanceof ApiError)) return false;

  const status = error.status;

  return (
    status === undefined || status === 408 || status === 429 || status >= 500
  );
}

const transientRetryConfig = {
  retry: retryTransientRequest,
  retryDelay: 1000,
} as const;

// ============================================================
// QUERY KEYS
// ============================================================

export const watchKeys = {
  all: ["watch"] as const,

  video: (id: string) => ["video", id] as const,

  progress: (id: string) => ["watch", "progress", id] as const,

  reactions: (id: string) => ["watch", "reactions", id] as const,

  subscription: (id: string) => ["watch", "subscription", id] as const,

  comments: (id: string) => ["watch", "comments", id] as const,

  replies: (id: string) => ["watch", "replies", id] as const,

  commentReactions: (id: string) => ["watch", "comment-reactions", id] as const,

  notifications: ["watch", "notifications"] as const,
};

// ============================================================
// SHARED HELPERS
// ============================================================

type Snapshot = {
  key: QueryKey;
  data: unknown;
};

function snapshotQueries(
  queryClient: ReturnType<typeof useQueryClient>,
  queryKey: QueryKey,
): Snapshot[] {
  return queryClient.getQueriesData({ queryKey }).map(([key, data]) => ({
    key,
    data,
  }));
}

function restoreSnapshots(
  queryClient: ReturnType<typeof useQueryClient>,
  snapshots: Snapshot[],
) {
  snapshots.forEach(({ key, data }) => {
    queryClient.setQueryData(key, data);
  });
}

function updateReactionSummary(
  current: VideoReactionSummary | CommentReactionSummary | undefined,
  nextReaction: VideoReaction,
) {
  if (!current) return current;

  const previousReaction = current.my_reaction;

  if (previousReaction === nextReaction) return current;

  return {
    ...current,
    likes:
      current.likes +
      (nextReaction === "like" ? 1 : 0) -
      (previousReaction === "like" ? 1 : 0),
    dislikes:
      current.dislikes +
      (nextReaction === "dislike" ? 1 : 0) -
      (previousReaction === "dislike" ? 1 : 0),
    my_reaction: nextReaction,
  };
}

function updateCommentList(
  current: PaginatedComments | undefined,
  updater: (items: WatchComment[]) => WatchComment[],
): PaginatedComments | undefined {
  if (!current) return current;

  const items = updater(current.items);

  return {
    ...current,
    items,
    total: current.total + items.length - current.items.length,
  };
}

function createTemporaryId(): string {
  if (typeof crypto !== "undefined" && crypto.randomUUID) {
    return `temporary-${crypto.randomUUID()}`;
  }

  return `temporary-${Date.now()}-${Math.random().toString(36).slice(2)}`;
}

// ============================================================
// RESUME PLAYBACK
// ============================================================

export function useWatchProgress(videoId: string, enabled = true) {
  return useQuery({
    queryKey: watchKeys.progress(videoId),
    queryFn: () => getVideoProgress(videoId),
    enabled: Boolean(videoId) && enabled,
    staleTime: 30_000,
    retry: 1,
  });
}

export function useSaveWatchProgress(videoId: string) {
  const queryClient = useQueryClient();

  return useMutation({
    ...transientRetryConfig,

    mutationFn: (payload: {
      position_seconds: number;
      duration_seconds: number | null;
      completed: boolean;
    }) => saveVideoProgress(videoId, payload),

    onMutate: async (payload) => {
      const key = watchKeys.progress(videoId);

      await queryClient.cancelQueries({ queryKey: key });

      const previous = queryClient.getQueryData<VideoProgress>(key);

      queryClient.setQueryData<VideoProgress>(key, (current) => ({
        ...current,
        ...payload,
        video_id: videoId,
      }));

      return { previous };
    },

    onError: (_error, _payload, context) => {
      if (context?.previous !== undefined) {
        queryClient.setQueryData(watchKeys.progress(videoId), context.previous);
      } else {
        queryClient.removeQueries({
          queryKey: watchKeys.progress(videoId),
          exact: true,
        });
      }
    },

    onSuccess: (data) => {
      queryClient.setQueryData(watchKeys.progress(videoId), data);
    },
  });
}

// ============================================================
// VIDEO LIKES / DISLIKES
// ============================================================

export function useVideoReactions(videoId: string) {
  return useQuery({
    queryKey: watchKeys.reactions(videoId),
    queryFn: () => getVideoReactions(videoId),
    enabled: Boolean(videoId),
    staleTime: 15_000,
  });
}

export function useSetVideoReaction(videoId: string) {
  const queryClient = useQueryClient();

  return useMutation({
    ...transientRetryConfig,

    mutationFn: (reaction: "like" | "dislike") =>
      setVideoReaction(videoId, reaction),

    onMutate: async (reaction) => {
      const key = watchKeys.reactions(videoId);

      await queryClient.cancelQueries({ queryKey: key });

      const previous = queryClient.getQueryData<VideoReactionSummary>(key);

      queryClient.setQueryData<VideoReactionSummary>(
        key,
        (current) =>
          updateReactionSummary(current, reaction) as
            | VideoReactionSummary
            | undefined,
      );

      return { previous };
    },

    onError: (_error, _reaction, context) => {
      if (context?.previous !== undefined) {
        queryClient.setQueryData(
          watchKeys.reactions(videoId),
          context.previous,
        );
      }
    },

    onSuccess: (data) => {
      queryClient.setQueryData(watchKeys.reactions(videoId), data);

      void queryClient.invalidateQueries({
        queryKey: watchKeys.notifications,
      });
    },
  });
}

export function useRemoveVideoReaction(videoId: string) {
  const queryClient = useQueryClient();

  return useMutation({
    ...transientRetryConfig,

    mutationFn: () => removeVideoReaction(videoId),

    onMutate: async () => {
      const key = watchKeys.reactions(videoId);

      await queryClient.cancelQueries({ queryKey: key });

      const previous = queryClient.getQueryData<VideoReactionSummary>(key);

      queryClient.setQueryData<VideoReactionSummary>(
        key,
        (current) =>
          updateReactionSummary(current, null) as
            | VideoReactionSummary
            | undefined,
      );

      return { previous };
    },

    onError: (_error, _variables, context) => {
      if (context?.previous !== undefined) {
        queryClient.setQueryData(
          watchKeys.reactions(videoId),
          context.previous,
        );
      }
    },

    onSuccess: (data) => {
      queryClient.setQueryData(watchKeys.reactions(videoId), data);
    },
  });
}

// ============================================================
// CREATOR SUBSCRIPTIONS
// ============================================================

export function useCreatorSubscription(creatorId: string) {
  return useQuery({
    queryKey: watchKeys.subscription(creatorId),
    queryFn: () => getSubscription(creatorId),
    enabled: Boolean(creatorId),
    staleTime: 30_000,
  });
}

export function useToggleSubscription(creatorId: string) {
  const queryClient = useQueryClient();

  return useMutation({
    ...transientRetryConfig,

    mutationFn: (subscribed: boolean) =>
      subscribed
        ? unsubscribeFromCreator(creatorId)
        : subscribeToCreator(creatorId),

    onMutate: async (subscribed) => {
      const key = watchKeys.subscription(creatorId);

      await queryClient.cancelQueries({ queryKey: key });

      const previous = queryClient.getQueryData<SubscriptionSummary>(key);

      queryClient.setQueryData<SubscriptionSummary>(key, (current) => {
        if (!current || current.is_subscribed === !subscribed) {
          return current;
        }

        return {
          ...current,
          is_subscribed: !subscribed,
          subscriber_count: Math.max(
            0,
            current.subscriber_count + (subscribed ? -1 : 1),
          ),
        };
      });

      return { previous };
    },

    onError: (_error, _subscribed, context) => {
      if (context?.previous !== undefined) {
        queryClient.setQueryData(
          watchKeys.subscription(creatorId),
          context.previous,
        );
      }
    },

    onSuccess: (data) => {
      queryClient.setQueryData(watchKeys.subscription(creatorId), data);

      void queryClient.invalidateQueries({
        queryKey: watchKeys.notifications,
      });
    },
  });
}

// ============================================================
// COMMENTS
// ============================================================

export function useComments(videoId: string) {
  return useQuery({
    queryKey: watchKeys.comments(videoId),
    queryFn: () => getComments(videoId, 50, 0),
    enabled: Boolean(videoId),
    staleTime: 15_000,
  });
}

export function useCommentReplies(commentId: string) {
  return useQuery({
    queryKey: watchKeys.replies(commentId),
    queryFn: () => getReplies(commentId, 50, 0),
    enabled: false,
    staleTime: 15_000,
  });
}

// ============================================================
// CREATE COMMENT / REPLY
// ============================================================

export function useCreateComment(videoId: string) {
  const queryClient = useQueryClient();

  return useMutation({
    ...transientRetryConfig,

    mutationFn: (variables: { content: string; parentId?: string | null }) =>
      createComment(videoId, variables.content, variables.parentId),

    onMutate: async (variables) => {
      const commentsKey = watchKeys.comments(videoId);
      const parentId = variables.parentId ?? null;

      await queryClient.cancelQueries({ queryKey: commentsKey });

      if (parentId) {
        await queryClient.cancelQueries({
          queryKey: watchKeys.replies(parentId),
        });
      }

      const previousComments =
        queryClient.getQueryData<PaginatedComments>(commentsKey);

      const previousReplies = parentId
        ? queryClient.getQueryData<PaginatedComments>(
            watchKeys.replies(parentId),
          )
        : undefined;

      const temporaryId = createTemporaryId();

      const optimisticComment: WatchComment = {
        id: temporaryId,
        video_id: videoId,
        user_id: "",
        parent_id: parentId,
        content: variables.content,
        display_name: "You",
        avatar_url: null,
        reply_count: 0,
        created_at: new Date().toISOString(),
      };

      if (parentId) {
        queryClient.setQueryData<PaginatedComments>(
          watchKeys.replies(parentId),
          (current) => ({
            items: [optimisticComment, ...(current?.items ?? [])],
            total: (current?.total ?? 0) + 1,
            limit: current?.limit ?? 50,
            offset: current?.offset ?? 0,
          }),
        );

        queryClient.setQueryData<PaginatedComments>(commentsKey, (current) =>
          updateCommentList(current, (items) =>
            items.map((item) =>
              item.id === parentId
                ? {
                    ...item,
                    reply_count: (item.reply_count ?? 0) + 1,
                  }
                : item,
            ),
          ),
        );
      } else {
        queryClient.setQueryData<PaginatedComments>(commentsKey, (current) => ({
          items: [optimisticComment, ...(current?.items ?? [])],
          total: (current?.total ?? 0) + 1,
          limit: current?.limit ?? 50,
          offset: current?.offset ?? 0,
        }));
      }

      return {
        previousComments,
        previousReplies,
        parentId,
        temporaryId,
      };
    },

    onError: (_error, _variables, context) => {
      if (!context) return;

      if (context.previousComments !== undefined) {
        queryClient.setQueryData(
          watchKeys.comments(videoId),
          context.previousComments,
        );
      }

      if (context.parentId && context.previousReplies !== undefined) {
        queryClient.setQueryData(
          watchKeys.replies(context.parentId),
          context.previousReplies,
        );
      }
    },

    onSuccess: async (createdComment, variables, context) => {
      const parentId = variables.parentId ?? null;

      if (!parentId) {
        queryClient.setQueryData<PaginatedComments>(
          watchKeys.comments(videoId),
          (current) => {
            if (!current) return current;

            return {
              ...current,
              items: current.items.map((item) =>
                item.id === context?.temporaryId ? createdComment : item,
              ),
            };
          },
        );
      } else {
        queryClient.setQueryData<PaginatedComments>(
          watchKeys.replies(parentId),
          (current) => {
            if (!current) return current;

            return {
              ...current,
              items: current.items.map((item) =>
                item.id === context?.temporaryId ? createdComment : item,
              ),
            };
          },
        );
      }

      await queryClient.invalidateQueries({
        queryKey: watchKeys.comments(videoId),
      });

      if (parentId) {
        await queryClient.invalidateQueries({
          queryKey: watchKeys.replies(parentId),
        });
      }

      void queryClient.invalidateQueries({
        queryKey: watchKeys.notifications,
      });
    },
  });
}

// ============================================================
// DELETE COMMENT / REPLY
// ============================================================

export function useDeleteComment(videoId: string) {
  const queryClient = useQueryClient();

  return useMutation({
    ...transientRetryConfig,

    mutationFn: (commentId: string) => deleteComment(commentId),

    onMutate: async (commentId) => {
      const commentsKey = watchKeys.comments(videoId);
      const repliesPrefix = ["watch", "replies"] as const;

      await queryClient.cancelQueries({ queryKey: commentsKey });
      await queryClient.cancelQueries({ queryKey: repliesPrefix });

      const snapshots = [
        ...snapshotQueries(queryClient, commentsKey),
        ...snapshotQueries(queryClient, repliesPrefix),
      ];

      let deletedParentId: string | null = null;

      // Find the deleted comment/reply in the relevant comment caches.
      const commentCaches = queryClient.getQueriesData<PaginatedComments>({
        queryKey: commentsKey,
      });

      const replyCaches = queryClient.getQueriesData<PaginatedComments>({
        queryKey: repliesPrefix,
      });

      const allCommentCaches = [...commentCaches, ...replyCaches];

      for (const [key, current] of allCommentCaches) {
        if (!current?.items) continue;

        const deleted = current.items.find(
          (comment) => comment.id === commentId,
        );

        if (deleted) {
          deletedParentId = deleted.parent_id;
          queryClient.setQueryData<PaginatedComments>(
            key,
            updateCommentList(current, (items) =>
              items.filter((item) => item.id !== commentId),
            ),
          );
        }
      }

      // Decrement the parent reply count when deleting a reply.
      if (deletedParentId) {
        queryClient.setQueryData<PaginatedComments>(commentsKey, (current) =>
          updateCommentList(current, (items) =>
            items.map((item) =>
              item.id === deletedParentId
                ? {
                    ...item,
                    reply_count: Math.max(0, (item.reply_count ?? 0) - 1),
                  }
                : item,
            ),
          ),
        );
      }

      return { snapshots };
    },

    onError: (_error, _commentId, context) => {
      if (context?.snapshots) {
        restoreSnapshots(queryClient, context.snapshots);
      }
    },

    onSuccess: async () => {
      await queryClient.invalidateQueries({
        queryKey: watchKeys.comments(videoId),
      });

      await queryClient.invalidateQueries({
        queryKey: ["watch", "replies"],
      });
    },
  });
}

// ============================================================
// COMMENT LIKES / DISLIKES
// ============================================================

export function useCommentReactions(commentId: string) {
  return useQuery({
    queryKey: watchKeys.commentReactions(commentId),
    queryFn: () => getCommentReactions(commentId),
    enabled: Boolean(commentId),
    staleTime: 15_000,
  });
}

export function useSetCommentReaction(commentId: string) {
  const queryClient = useQueryClient();

  return useMutation({
    ...transientRetryConfig,

    mutationFn: (reaction: "like" | "dislike") =>
      setCommentReaction(commentId, reaction),

    onMutate: async (reaction) => {
      const key = watchKeys.commentReactions(commentId);

      await queryClient.cancelQueries({ queryKey: key });

      const previous = queryClient.getQueryData<CommentReactionSummary>(key);

      queryClient.setQueryData<CommentReactionSummary>(
        key,
        (current) =>
          updateReactionSummary(current, reaction) as
            | CommentReactionSummary
            | undefined,
      );

      return { previous };
    },

    onError: (_error, _reaction, context) => {
      if (context?.previous !== undefined) {
        queryClient.setQueryData(
          watchKeys.commentReactions(commentId),
          context.previous,
        );
      }
    },

    onSuccess: (data) => {
      queryClient.setQueryData(watchKeys.commentReactions(commentId), data);
    },
  });
}

export function useRemoveCommentReaction(commentId: string) {
  const queryClient = useQueryClient();

  return useMutation({
    ...transientRetryConfig,

    mutationFn: () => removeCommentReaction(commentId),

    onMutate: async () => {
      const key = watchKeys.commentReactions(commentId);

      await queryClient.cancelQueries({ queryKey: key });

      const previous = queryClient.getQueryData<CommentReactionSummary>(key);

      queryClient.setQueryData<CommentReactionSummary>(
        key,
        (current) =>
          updateReactionSummary(current, null) as
            | CommentReactionSummary
            | undefined,
      );

      return { previous };
    },

    onError: (_error, _variables, context) => {
      if (context?.previous !== undefined) {
        queryClient.setQueryData(
          watchKeys.commentReactions(commentId),
          context.previous,
        );
      }
    },

    onSuccess: (data) => {
      queryClient.setQueryData(watchKeys.commentReactions(commentId), data);
    },
  });
}

// ============================================================
// NOTIFICATIONS
// ============================================================

export function useNotifications(enabled = true) {
  return useQuery({
    queryKey: watchKeys.notifications,
    queryFn: () => getNotifications(),
    enabled,
    staleTime: Infinity,
    refetchOnWindowFocus: false,
    refetchOnReconnect: false,
  });
}

type NotificationCache = {
  items: Array<{
    id: string;
    is_read: boolean;
    read_at?: string | null;
  }>;
  unread_count: number;
  total: number;
  limit: number;
  offset: number;
};

export function useMarkNotificationRead() {
  const queryClient = useQueryClient();

  return useMutation({
    ...transientRetryConfig,

    mutationFn: (notificationId: string) =>
      markNotificationRead(notificationId),

    onMutate: async (notificationId) => {
      const key = watchKeys.notifications;

      await queryClient.cancelQueries({ queryKey: key });

      const previous = queryClient.getQueryData<NotificationCache>(key);

      queryClient.setQueryData<NotificationCache>(key, (current) => {
        if (!current) return current;

        const target = current.items.find((item) => item.id === notificationId);

        if (!target || target.is_read) return current;

        return {
          ...current,
          items: current.items.map((item) =>
            item.id === notificationId
              ? {
                  ...item,
                  is_read: true,
                  read_at: new Date().toISOString(),
                }
              : item,
          ),
          unread_count: Math.max(0, current.unread_count - 1),
        };
      });

      return { previous };
    },

    onError: (_error, _id, context) => {
      if (context?.previous !== undefined) {
        queryClient.setQueryData(watchKeys.notifications, context.previous);
      }
    },

    onSuccess: () => {
      void queryClient.invalidateQueries({
        queryKey: watchKeys.notifications,
      });
    },
  });
}

export function useMarkAllNotificationsRead() {
  const queryClient = useQueryClient();

  return useMutation({
    ...transientRetryConfig,

    mutationFn: markAllNotificationsRead,

    onMutate: async () => {
      const key = watchKeys.notifications;

      await queryClient.cancelQueries({ queryKey: key });

      const previous = queryClient.getQueryData<NotificationCache>(key);

      queryClient.setQueryData<NotificationCache>(key, (current) => {
        if (!current) return current;

        const readAt = new Date().toISOString();

        return {
          ...current,
          items: current.items.map((item) => ({
            ...item,
            is_read: true,
            read_at: item.read_at ?? readAt,
          })),
          unread_count: 0,
        };
      });

      return { previous };
    },

    onError: (_error, _variables, context) => {
      if (context?.previous !== undefined) {
        queryClient.setQueryData(watchKeys.notifications, context.previous);
      }
    },

    onSuccess: () => {
      void queryClient.invalidateQueries({
        queryKey: watchKeys.notifications,
      });
    },
  });
}

// ============================================================
// VIDEO METADATA
// ============================================================

export function useUpdateVideoMetadata(videoId: string) {
  const queryClient = useQueryClient();

  return useMutation({
    ...transientRetryConfig,

    mutationFn: (payload: { title: string; description: string }) =>
      updateVideoMetadata(videoId, payload),

    onMutate: async (payload) => {
      const videoKey = watchKeys.video(videoId);

      await queryClient.cancelQueries({ queryKey: videoKey });

      const previous = queryClient.getQueryData(videoKey);

      queryClient.setQueryData<Record<string, unknown>>(videoKey, (current) =>
        current
          ? {
              ...current,
              title: payload.title,
              description: payload.description,
            }
          : current,
      );

      return { previous };
    },

    onError: (_error, _payload, context) => {
      if (context?.previous !== undefined) {
        queryClient.setQueryData(watchKeys.video(videoId), context.previous);
      }
    },

    onSuccess: () => {
      void queryClient.invalidateQueries({
        queryKey: watchKeys.video(videoId),
      });

      void queryClient.invalidateQueries({
        queryKey: ["videos"],
      });
    },
  });
}
