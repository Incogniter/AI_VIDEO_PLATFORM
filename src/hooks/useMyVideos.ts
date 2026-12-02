import {
  useInfiniteQuery,
  useQuery,
  type InfiniteData,
  type UseInfiniteQueryResult,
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

const MY_VIDEOS_QUERY_KEY = ["my-videos"] as const;

type MyVideosData = InfiniteData<VideoListResponse, number>;

export function useMyVideos(
  options: UseMyVideosOptions = {},
): UseInfiniteQueryResult<MyVideosData, Error> {
  return useInfiniteQuery<
    VideoListResponse,
    Error,
    MyVideosData,
    typeof MY_VIDEOS_QUERY_KEY,
    number
  >({
    queryKey: MY_VIDEOS_QUERY_KEY,

    queryFn: ({ pageParam }) =>
      getMyVideos(PAGE_SIZE, pageParam),

    initialPageParam: 0,

    getNextPageParam: (lastPage) => {
      const nextOffset =
        lastPage.offset + lastPage.items.length;

      return nextOffset < lastPage.total
        ? nextOffset
        : undefined;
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