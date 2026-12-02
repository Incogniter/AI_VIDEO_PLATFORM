import { useInfiniteQuery, useQuery } from "@tanstack/react-query";
import { getPublicVideos, getVideoById } from "../api/videos";

const PAGE_SIZE = 20;

export function useVideos(search = "") {
  return useInfiniteQuery({
    queryKey: ["videos", "public", search],

    queryFn: ({ pageParam }) => getPublicVideos(PAGE_SIZE, pageParam, search),

    initialPageParam: 0,

    getNextPageParam: (lastPage) => {
      const nextOffset = lastPage.offset + lastPage.items.length;

      return nextOffset < lastPage.total ? nextOffset : undefined;
    },

    staleTime: 30_000,
    retry: 1,
  });
}

export function useVideo(videoId: string) {
  return useQuery({
    queryKey: ["video", videoId],

    queryFn: () => getVideoById(videoId),

    enabled: Boolean(videoId),

    staleTime: 60_000,

    retry: 1,
  });
}