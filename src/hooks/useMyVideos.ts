import {
  useInfiniteQuery,
  type InfiniteData,
  type UseInfiniteQueryResult,
} from "@tanstack/react-query";

import { getVideos, type VideoListResponse } from "../api/videos";

const PAGE_SIZE = 20;

export function useMyVideos(): UseInfiniteQueryResult<
  InfiniteData<VideoListResponse, number>,
  Error
> {
  return useInfiniteQuery<
    VideoListResponse,
    Error,
    InfiniteData<VideoListResponse, number>,
    ["my-videos"],
    number
  >({
    queryKey: ["my-videos"],

    queryFn: ({ pageParam }) => getVideos(PAGE_SIZE, pageParam),

    initialPageParam: 0,

    getNextPageParam: (lastPage) => {
      const nextOffset = lastPage.offset + lastPage.items.length;

      return nextOffset < lastPage.total ? nextOffset : undefined;
    },

    staleTime: 30_000,
    retry: false,
  });
}
