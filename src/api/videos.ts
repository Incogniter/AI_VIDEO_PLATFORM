import { apiClient } from "./client";
import { API_ROUTES } from "../constants/app";

export type VideoStatus =
  | "uploading"
  | "uploaded"
  | "processing"
  | "ready"
  | "failed";

export type VideoVisibility = "public" | "private";

export type VideoSummary = {
  video_id: string;

  creator_id?: string | null;
  creator_display_name?: string | null;
  creator_avatar_url?: string | null;
  creator_bio?: string | null;

  title: string;
  description: string;
  original_filename: string | null;
  mime_type: string | null;
  size_bytes: number | null;
  duration_seconds: number | null;
  thumbnail_url: string | null;
  video_url: string | null;
  visibility: VideoVisibility;
  status: VideoStatus;
  created_at: string;
  updated_at: string;
};

export type VideoListResponse = {
  items: VideoSummary[];
  total: number;
  limit: number;
  offset: number;
};

export async function getMyVideos(
  limit = 20,
  offset = 0,
): Promise<VideoListResponse> {
  const response = await apiClient.get<VideoListResponse>(API_ROUTES.myVideos, {
    params: { limit, offset },
  });

  return response.data;
}

export async function getVideos(
  limit = 20,
  offset = 0,
): Promise<VideoListResponse> {
  const response = await apiClient.get<VideoListResponse>(API_ROUTES.videos, {
    params: { limit, offset },
  });

  return response.data;
}

export async function getMyRecentlyPublishedVideo(): Promise<VideoListResponse> {
  const response = await apiClient.get<VideoListResponse>(
    API_ROUTES.myRecentlyPublishedVideo,
    {
      params: {
        limit: 1,
        offset: 0,
      },
    },
  );

  return response.data;
}

export async function deleteVideo(videoId: string) {
  const response = await apiClient.delete(API_ROUTES.videoDelete(videoId), {
    timeout: 45_000,
  });

  return response.data;
}

export async function updateVideoVisibility(
  videoId: string,
  visibility: VideoVisibility,
) {
  const response = await apiClient.patch(API_ROUTES.videoVisibility(videoId), {
    visibility,
  });

  return response.data;
}

export async function retryVideoProcessing(videoId: string) {
  const response = await apiClient.post(API_ROUTES.videoRetry(videoId));

  return response.data;
}

export async function getPublicVideos(
  limit = 20,
  offset = 0,
  search?: string,
): Promise<VideoListResponse> {
  const response = await apiClient.get<VideoListResponse>(
    API_ROUTES.publicVideos,
    {
      params: {
        limit,
        offset,
        ...(search?.trim() ? { search: search.trim() } : {}),
      },
    },
  );

  return response.data;
}
export async function getVideoById(videoId: string): Promise<VideoSummary> {
  const response = await apiClient.get<VideoSummary>(
    API_ROUTES.videoDetail(videoId),
  );

  return response.data;
}