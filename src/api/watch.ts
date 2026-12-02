import { apiClient } from "./client";

export type VideoReaction = "like" | "dislike" | null;

export type VideoProgress = {
  position_seconds: number;
  duration_seconds: number | null;
  completed: boolean;
};

export type VideoReactionSummary = {
  likes: number;
  dislikes: number;
};

export type WatchComment = {
  id: string;
  video_id: string;
  user_id: string;
  parent_id: string | null;
  body: string;
  created_at: string;
  author: string;
  avatar_url: string | null;
  replies: WatchComment[];
};

export type WatchNotification = {
  id: string;
  actor_id: string | null;
  video_id: string | null;
  comment_id: string | null;
  type: string;
  message: string;
  is_read: boolean;
  created_at: string;
};

const WATCH = "/watch";

export async function updateVideoMetadata(
  videoId: string,
  payload: {
    title: string;
    description: string;
  },
) {
  const { data } = await apiClient.patch(
    `${WATCH}/videos/${videoId}/metadata`,
    payload,
  );

  return data;
}

export async function getVideoProgress(videoId: string) {
  const { data } = await apiClient.get<VideoProgress>(
    `${WATCH}/videos/${videoId}/progress`,
  );

  return data;
}

export async function saveVideoProgress(
  videoId: string,
  payload: VideoProgress,
) {
  const { data } = await apiClient.put(
    `${WATCH}/videos/${videoId}/progress`,
    payload,
  );

  return data;
}

export async function getSubscription(creatorId: string) {
  const { data } = await apiClient.get<{ subscribed: boolean }>(
    `${WATCH}/creators/${creatorId}/subscription`,
  );

  return data;
}

export async function subscribeToCreator(creatorId: string) {
  const { data } = await apiClient.post(
    `${WATCH}/creators/${creatorId}/subscription`,
  );

  return data;
}

export async function unsubscribeFromCreator(creatorId: string) {
  const { data } = await apiClient.delete(
    `${WATCH}/creators/${creatorId}/subscription`,
  );

  return data;
}

export async function getVideoReactions(videoId: string) {
  const { data } = await apiClient.get<VideoReactionSummary>(
    `${WATCH}/videos/${videoId}/reactions`,
  );

  return data;
}

export async function setVideoReaction(
  videoId: string,
  reaction: Exclude<VideoReaction, null>,
) {
  const { data } = await apiClient.put(`${WATCH}/videos/${videoId}/reactions`, {
    reaction,
  });

  return data;
}

export async function removeVideoReaction(videoId: string) {
  const { data } = await apiClient.delete(
    `${WATCH}/videos/${videoId}/reactions`,
  );

  return data;
}

export async function getComments(videoId: string) {
  const { data } = await apiClient.get<{
    items: WatchComment[];
    limit: number;
    offset: number;
  }>(`${WATCH}/videos/${videoId}/comments`);

  return data;
}

export async function getReplies(commentId: string) {
  const { data } = await apiClient.get<{ items: WatchComment[] }>(
    `${WATCH}/comments/${commentId}/replies`,
  );

  return data;
}

export async function createComment(
  videoId: string,
  body: string,
  parentId?: string | null,
) {
  const { data } = await apiClient.post(`${WATCH}/videos/${videoId}/comments`, {
    body,
    parent_id: parentId ?? null,
  });

  return data;
}

export async function deleteComment(commentId: string) {
  const { data } = await apiClient.delete(`${WATCH}/comments/${commentId}`);

  return data;
}

export async function getNotifications() {
  const { data } = await apiClient.get<{
    items: WatchNotification[];
    unread_count: number;
  }>(`${WATCH}/notifications`);

  return data;
}

export async function markNotificationRead(notificationId: string) {
  const { data } = await apiClient.patch(
    `${WATCH}/notifications/${notificationId}/read`,
  );

  return data;
}
