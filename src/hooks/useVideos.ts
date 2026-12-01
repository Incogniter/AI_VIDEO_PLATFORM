import { useQuery } from "@tanstack/react-query";
import { getMyVideos } from "../api/videos";

export function useVideos(limit = 20, offset = 0) {
  return useQuery({
    queryKey: ["videos", { limit, offset }],
    queryFn: () => getMyVideos(limit, offset),
    staleTime: 10_000,
    refetchInterval: (query) => {
      const videos = query.state.data?.items ?? [];

      const hasActiveProcessing = videos.some(
        (video) => video.status === "uploaded" || video.status === "processing",
      );

      return hasActiveProcessing ? 5000 : false;
    },
    retry: false,
  });
}
