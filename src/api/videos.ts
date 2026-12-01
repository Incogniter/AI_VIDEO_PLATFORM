import { apiClient } from "./client";
import { API_ROUTES } from "../constants/app";

export type VideoStatus =
  | "uploading"
  | "uploaded"
  | "processing"
  | "ready"
  | "failed";

export type VideoSummary = {
  video_id: string;

  title: string;
  description: string;

  original_filename: string | null;
  mime_type: string | null;

  size_bytes: number | null;
  duration_seconds: number | null;

  thumbnail_url: string | null;
  video_url: string | null;

  visibility: "public" | "private";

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

export async function getVideos(
  limit = 20,
  offset = 0,
): Promise<VideoListResponse> {
  const response = await apiClient.get<VideoListResponse>(API_ROUTES.videos, {
    params: {
      limit,
      offset,
    },
  });

  return response.data;
}
