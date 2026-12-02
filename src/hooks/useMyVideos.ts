import { useInfiniteQuery, useQuery } from "@tanstack/react-query";
import { getMyRecentlyPublishedVideo, getMyVideos } from "../api/videos";

const PAGE_SIZE = 20;

export function useMyVideos() {
  return useInfiniteQuery({
    queryKey: ["my-videos"],

    queryFn: ({ pageParam }) => getMyVideos(PAGE_SIZE, pageParam),

    initialPageParam: 0,

    getNextPageParam: (lastPage) => {
      const nextOffset = lastPage.offset + lastPage.items.length;

      return nextOffset < lastPage.total ? nextOffset : undefined;
    },

    staleTime: 30_000,
    retry: false,
  });
}

export function useMyRecentlyPublishedVideo(enabled = true) {
  return useQuery({
    queryKey: ["my-recently-published-video"],

    queryFn: getMyRecentlyPublishedVideo,

    enabled,

    staleTime: 30_000,
    retry: false,
  });
}