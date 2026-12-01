import { useQuery } from "@tanstack/react-query";
import { getVideos } from "../api/videos";

export function useMyVideos(limit = 20, offset = 0) {
  return useQuery({
    queryKey: ["my-videos", { limit, offset }],

    queryFn: () => getVideos(limit, offset),

    staleTime: 30_000,

    retry: false,

    enabled: true,
  });
}
