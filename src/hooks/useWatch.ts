import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import {
  createComment,
  deleteComment,
  getComments,
  getNotifications,
  getReplies,
  getSubscription,
  getVideoProgress,
  getVideoReactions,
  markNotificationRead,
  removeVideoReaction,
  saveVideoProgress,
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

  notifications: ["watch", "notifications"] as const,
};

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

    onSuccess: () => {
      queryClient.invalidateQueries({
        queryKey: watchKeys.progress(videoId),
      });
    },
  });
}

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

    onSuccess: () => {
      queryClient.invalidateQueries({
        queryKey: watchKeys.reactions(videoId),
      });
    },
  });
}

export function useRemoveVideoReaction(videoId: string) {
  const queryClient = useQueryClient();

  return useMutation({
    mutationFn: () => removeVideoReaction(videoId),

    onSuccess: () => {
      queryClient.invalidateQueries({
        queryKey: watchKeys.reactions(videoId),
      });
    },
  });
}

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
    mutationFn: async (subscribed: boolean) => {
      return subscribed
        ? unsubscribeFromCreator(creatorId)
        : subscribeToCreator(creatorId);
    },

    onSuccess: () => {
      queryClient.invalidateQueries({
        queryKey: watchKeys.subscription(creatorId),
      });

      queryClient.invalidateQueries({
        queryKey: watchKeys.notifications,
      });
    },
  });
}

export function useComments(videoId: string) {
  return useQuery({
    queryKey: watchKeys.comments(videoId),
    queryFn: () => getComments(videoId),
    enabled: Boolean(videoId),
    staleTime: 15_000,
  });
}

export function useCommentReplies(commentId: string) {
  return useQuery({
    queryKey: watchKeys.replies(commentId),
    queryFn: () => getReplies(commentId),
    enabled: Boolean(commentId),
    staleTime: 15_000,
  });
}

export function useCreateComment(videoId: string) {
  const queryClient = useQueryClient();

  return useMutation({
    mutationFn: ({
      body,
      parentId,
    }: {
      body: string;
      parentId?: string | null;
    }) => createComment(videoId, body, parentId),

    onSuccess: (_data, variables) => {
      queryClient.invalidateQueries({
        queryKey: watchKeys.comments(videoId),
      });

      if (variables.parentId) {
        queryClient.invalidateQueries({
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

    onSuccess: () => {
      queryClient.invalidateQueries({
        queryKey: watchKeys.comments(videoId),
      });
    },
  });
}

export function useNotifications() {
  return useQuery({
    queryKey: watchKeys.notifications,
    queryFn: getNotifications,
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
