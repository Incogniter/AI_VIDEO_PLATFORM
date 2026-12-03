import { apiClient } from "./client";

export type PublicProfile = {
  user_id: string;
  display_name: string;
  bio: string;
  avatar_url: string | null;
  created_at: string;
};

export type PublicProfileVideos = {
  items: {
    video_id: string;
    creator_id: string;
    title: string;
    description: string;
    thumbnail_url: string | null;
    video_url: string | null;
    created_at: string;
    duration_seconds: number | null;
    size_bytes: number | null;
    visibility: "public";
    status: "ready";
  }[];
  total: number;
  limit: number;
  offset: number;
};

export type SearchSuggestions = {
  users: {
    user_id: string;
    display_name: string;
    avatar_url: string | null;
  }[];
  videos: {
    video_id: string;
    title: string;
    thumbnail_url: string | null;
    creator_id: string;
    creator_display_name: string;
    creator_avatar_url: string | null;
  }[];
};

export async function getPublicProfile(userId: string) {
  const { data } = await apiClient.get<PublicProfile>(
    `/profiles/${encodeURIComponent(userId)}`,
  );

  return data;
}

export async function getPublicProfileVideos(
  userId: string,
  limit = 30,
  offset = 0,
) {
  const { data } = await apiClient.get<PublicProfileVideos>(
    `/profiles/${encodeURIComponent(userId)}/videos`,
    { params: { limit, offset } },
  );

  return data;
}

export async function getSearchSuggestions(query: string) {
  const { data } = await apiClient.get<SearchSuggestions>(
    "/search/suggestions",
    { params: { q: query, limit: 6 } },
  );

  return data;
}
