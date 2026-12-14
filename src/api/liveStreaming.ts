import { apiClient } from "./client";

export type LiveStreamVisibility = "public" | "unlisted";

export interface LiveStream {
  id: string;
  host_user_id: string;
  title: string;
  description: string;
  visibility: LiveStreamVisibility;
  status: "created" | "live" | "ended";
  thumbnail_url: string | null;
  started_at: string | null;
  ended_at: string | null;
  created_at: string;
  share_token?: string;
}

export interface LiveStreamListResponse {
  items: LiveStream[];
  total: number;
  limit: number;
  offset: number;
}

export interface LiveKitTokenResponse {
  stream_id: string;
  livekit_url: string;
  room_name: string;
  token: string;
  role: "host" | "viewer";
  token_expires_in: number;
}

export async function createLiveStream(payload: {
  title: string;
  description: string;
  visibility: LiveStreamVisibility;
}) {
  const response = await apiClient.post<LiveStream>("/live/streams", payload);

  return response.data;
}

export async function getPublicLiveStreams() {
  const response = await apiClient.get<LiveStreamListResponse>("/live/streams");

  return response.data;
}

export async function getMyLiveStreams() {
  const response = await apiClient.get<LiveStreamListResponse>("/live/mine");

  return response.data;
}

export async function getLiveStream(streamId: string) {
  const response = await apiClient.get<LiveStream>(
    `/live/streams/${encodeURIComponent(streamId)}`,
  );

  return response.data;
}

export async function resolveUnlistedStream(shareToken: string) {
  const response = await apiClient.get<LiveStream>(
    `/live/unlisted/${encodeURIComponent(shareToken)}`,
  );

  return response.data;
}

export async function startLiveStream(streamId: string) {
  const response = await apiClient.post<LiveKitTokenResponse>(
    `/live/streams/${encodeURIComponent(streamId)}/start`,
  );

  return response.data;
}

export async function getLiveStreamToken(
  streamId: string,
  shareToken?: string,
) {
  const response = await apiClient.post<LiveKitTokenResponse>(
    `/live/streams/${encodeURIComponent(streamId)}/token`,
    null,
    {
      params: shareToken ? { share_token: shareToken } : undefined,
    },
  );

  return response.data;
}

export async function endLiveStream(streamId: string) {
  const response = await apiClient.post(
    `/live/streams/${encodeURIComponent(streamId)}/end`,
  );

  return response.data;
}
