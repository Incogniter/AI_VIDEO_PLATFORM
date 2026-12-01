import { useQuery } from "@tanstack/react-query";
import { getVideos } from "../api/videos";

export function useVideos(limit = 20, offset = 0) {
  return useQuery({
    queryKey: ["videos", { limit, offset }],
    queryFn: () => getVideos(limit, offset),
    staleTime: 10_000,
    retry: false,
  });
}
