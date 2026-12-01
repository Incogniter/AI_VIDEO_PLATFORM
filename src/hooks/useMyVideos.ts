import { useInfiniteQuery } from "@tanstack/react-query";
import { getVideos } from "../api/videos";

const PAGE_SIZE = 20;

export function useMyVideos() {
  return useInfiniteQuery({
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
