import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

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
} from "../api/watch";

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

// PROGRESS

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
    mutationFn: (payload: {
      position_seconds: number;
      duration_seconds: number | null;
      completed: boolean;
    }) => saveVideoProgress(videoId, payload),

    onSuccess: (data) => {
      queryClient.setQueryData(watchKeys.progress(videoId), data);
    },
  });
}

// VIDEO REACTIONS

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
    mutationFn: (reaction: "like" | "dislike") =>
      setVideoReaction(videoId, reaction),

    onSuccess: (data) => {
      queryClient.setQueryData(watchKeys.reactions(videoId), data);

      queryClient.invalidateQueries({
        queryKey: watchKeys.notifications,
      });
    },
  });
}

export function useRemoveVideoReaction(videoId: string) {
  const queryClient = useQueryClient();

  return useMutation({
    mutationFn: () => removeVideoReaction(videoId),

    onSuccess: (data) => {
      queryClient.setQueryData(watchKeys.reactions(videoId), data);
    },
  });
}

// SUBSCRIPTIONS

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
    mutationFn: (subscribed: boolean) =>
      subscribed
        ? unsubscribeFromCreator(creatorId)
        : subscribeToCreator(creatorId),

    onSuccess: (data) => {
      queryClient.setQueryData(watchKeys.subscription(creatorId), data);

      queryClient.invalidateQueries({
        queryKey: watchKeys.notifications,
      });
    },
  });
}

// COMMENTS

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

export function useCreateComment(videoId: string) {
  const queryClient = useQueryClient();

  return useMutation({
    mutationFn: (variables: { content: string; parentId?: string | null }) =>
      createComment(videoId, variables.content, variables.parentId),

    onSuccess: async (_data, variables) => {
      await queryClient.invalidateQueries({
        queryKey: watchKeys.comments(videoId),
      });

      if (variables.parentId) {
        await queryClient.invalidateQueries({
          queryKey: watchKeys.replies(variables.parentId),
        });
      }

      queryClient.invalidateQueries({
        queryKey: watchKeys.notifications,
      });
    },
  });
}

export function useDeleteComment(videoId: string) {
  const queryClient = useQueryClient();

  return useMutation({
    mutationFn: (commentId: string) => deleteComment(commentId),

    onSuccess: async () => {
      await queryClient.invalidateQueries({
        queryKey: watchKeys.comments(videoId),
      });

      queryClient.invalidateQueries({
        queryKey: ["watch", "replies"],
      });
    },
  });
}

// COMMENT REACTIONS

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
    mutationFn: (reaction: "like" | "dislike") =>
      setCommentReaction(commentId, reaction),

    onSuccess: (data) => {
      queryClient.setQueryData(watchKeys.commentReactions(commentId), data);
    },
  });
}

export function useRemoveCommentReaction(commentId: string) {
  const queryClient = useQueryClient();

  return useMutation({
    mutationFn: () => removeCommentReaction(commentId),

    onSuccess: (data) => {
      queryClient.setQueryData(watchKeys.commentReactions(commentId), data);
    },
  });
}

// NOTIFICATIONS

export function useNotifications(enabled = true) {
  return useQuery({
    queryKey: watchKeys.notifications,
    queryFn: () => getNotifications(),
    enabled,
    staleTime: 15_000,
    refetchInterval: 30_000,
  });
}

export function useMarkNotificationRead() {
  const queryClient = useQueryClient();

  return useMutation({
    mutationFn: (notificationId: string) =>
      markNotificationRead(notificationId),

    onSuccess: () => {
      queryClient.invalidateQueries({
        queryKey: watchKeys.notifications,
      });
    },
  });
}

export function useMarkAllNotificationsRead() {
  const queryClient = useQueryClient();

  return useMutation({
    mutationFn: markAllNotificationsRead,

    onSuccess: () => {
      queryClient.invalidateQueries({
        queryKey: watchKeys.notifications,
      });
    },
  });
}

// VIDEO METADATA

export function useUpdateVideoMetadata(videoId: string) {
  const queryClient = useQueryClient();

  return useMutation({
    mutationFn: (payload: { title: string; description: string }) =>
      updateVideoMetadata(videoId, payload),

    onSuccess: () => {
      queryClient.invalidateQueries({
        queryKey: watchKeys.video(videoId),
      });

      queryClient.invalidateQueries({
        queryKey: ["videos"],
      });
    },
  });
}
