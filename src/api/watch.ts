import { apiClient } from "./client";

export type VideoReaction = "like" | "dislike" | null;

export type VideoProgress = {
  video_id?: string;
  position_seconds: number;
  duration_seconds: number | null;
  completed: boolean;
  updated_at?: string | null;
};

export type VideoReactionSummary = {
  video_id: string;
  likes: number;
  dislikes: number;
  my_reaction: VideoReaction;
};

export type SubscriptionSummary = {
  creator_id: string;
  display_name: string | null;
  avatar_url: string | null;
  subscriber_count: number;
  is_subscribed: boolean;
};

export type WatchComment = {
  id: string;
  video_id: string;
  user_id: string;
  parent_id: string | null;
  content: string;
  body: string;
  display_name: string | null;
  author: string | null;
  avatar_url: string | null;
  reply_count?: number;
  created_at: string;
  updated_at?: string;
};

export type CommentReactionSummary = {
  comment_id: string;
  likes: number;
  dislikes: number;
  my_reaction: VideoReaction;
};

export type WatchNotification = {
  id: string;
  actor_id: string | null;
  actor_name?: string | null;
  actor_avatar?: string | null;
  video_id: string | null;
  comment_id: string | null;
  type: string;
  message: string;
  is_read: boolean;
  created_at: string;
  read_at?: string | null;
};

const WATCH = "/watch";

// =========================================================
// VIDEO METADATA
// =========================================================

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

// =========================================================
// RESUME PLAYBACK
// =========================================================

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
  const { data } = await apiClient.put<VideoProgress>(
    `${WATCH}/videos/${videoId}/progress`,
    payload,
  );

  return data;
}

// =========================================================
// SUBSCRIPTIONS
// =========================================================

export async function getSubscription(creatorId: string) {
  const { data } = await apiClient.get<SubscriptionSummary>(
    `${WATCH}/creators/${creatorId}/subscription`,
  );

  return data;
}

export async function subscribeToCreator(creatorId: string) {
  const { data } = await apiClient.post<SubscriptionSummary>(
    `${WATCH}/creators/${creatorId}/subscription`,
  );

  return data;
}

export async function unsubscribeFromCreator(creatorId: string) {
  const { data } = await apiClient.delete<SubscriptionSummary>(
    `${WATCH}/creators/${creatorId}/subscription`,
  );

  return data;
}

// =========================================================
// VIDEO REACTIONS
// =========================================================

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
  const { data } = await apiClient.put<VideoReactionSummary>(
    `${WATCH}/videos/${videoId}/reactions`,
    { reaction },
  );

  return data;
}

export async function removeVideoReaction(videoId: string) {
  const { data } = await apiClient.delete<VideoReactionSummary>(
    `${WATCH}/videos/${videoId}/reactions`,
  );

  return data;
}

// =========================================================
// COMMENTS
// =========================================================

export async function getComments(videoId: string) {
  const { data } = await apiClient.get<{
    items: WatchComment[];
    total: number;
    limit: number;
    offset: number;
  }>(`${WATCH}/videos/${videoId}/comments`);

  return data;
}

export async function getReplies(commentId: string) {
  const { data } = await apiClient.get<{
    items: WatchComment[];
    limit: number;
    offset: number;
  }>(`${WATCH}/comments/${commentId}/replies`);

  return data;
}

export async function createComment(
  videoId: string,
  body: string,
  parentId?: string | null,
) {
  const { data } = await apiClient.post<WatchComment>(
    `${WATCH}/videos/${videoId}/comments`,
    {
      content: body,
      parent_id: parentId ?? null,
    },
  );

  return data;
}

export async function deleteComment(commentId: string) {
  const { data } = await apiClient.delete(
    `${WATCH}/comments/${commentId}`,
  );

  return data;
}

// =========================================================
// COMMENT REACTIONS
// =========================================================

export async function getCommentReactions(commentId: string) {
  const { data } = await apiClient.get<CommentReactionSummary>(
    `${WATCH}/comments/${commentId}/reactions`,
  );

  return data;
}

export async function setCommentReaction(
  commentId: string,
  reaction: Exclude<VideoReaction, null>,
) {
  const { data } = await apiClient.put<CommentReactionSummary>(
    `${WATCH}/comments/${commentId}/reactions`,
    { reaction },
  );

  return data;
}

export async function removeCommentReaction(commentId: string) {
  const { data } = await apiClient.delete<CommentReactionSummary>(
    `${WATCH}/comments/${commentId}/reactions`,
  );

  return data;
}

// =========================================================
// NOTIFICATIONS
// =========================================================

export async function getNotifications() {
  const { data } = await apiClient.get<{
    items: WatchNotification[];
    unread_count: number;
    limit: number;
    offset: number;
  }>(`${WATCH}/notifications`);

  return data;
}

export async function markNotificationRead(notificationId: string) {
  const { data } = await apiClient.patch(
    `${WATCH}/notifications/${notificationId}/read`,
  );

  return data;
}

export async function markAllNotificationsRead() {
  const { data } = await apiClient.patch(
    `${WATCH}/notifications/read-all`,
  );

  return data;
}