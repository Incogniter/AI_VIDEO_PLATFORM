import {
  useInfiniteQuery,
  useQuery,
  type InfiniteData,
} from "@tanstack/react-query";

import {
  getMyRecentlyPublishedVideo,
  getMyVideos,
  type VideoListResponse,
} from "../api/videos";

const PAGE_SIZE = 20;

interface UseMyVideosOptions {
  enabled?: boolean;
}

type MyVideosQueryKey = readonly ["my-videos"];

export function useMyVideos(options: UseMyVideosOptions = {}) {
  return useInfiniteQuery<
    VideoListResponse,
    Error,
    InfiniteData<VideoListResponse, number>,
    MyVideosQueryKey,
    number
  >({
    queryKey: ["my-videos"],

    queryFn: ({ pageParam }) => getMyVideos(PAGE_SIZE, pageParam),

    initialPageParam: 0,

    getNextPageParam: (lastPage): number | undefined => {
      const nextOffset = lastPage.offset + lastPage.items.length;

      return nextOffset < lastPage.total ? nextOffset : undefined;
    },

    enabled: options.enabled ?? true,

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
