import {
  useInfiniteQuery,
  useMutation,
  useQuery,
  useQueryClient,
} from "@tanstack/react-query";

import {
  createConversation,
  getConversations,
  getMessages,
  markConversationRead,
  sendMessage,
} from "../api/chat";

// =====================================================
// QUERY KEYS
// =====================================================

export const chatKeys = {
  all: ["chat"] as const,

  conversations: () => [...chatKeys.all, "conversations"] as const,

  messages: (conversationId: string) =>
    [...chatKeys.all, "messages", conversationId] as const,
};

// =====================================================
// CONVERSATIONS
// =====================================================

export function useConversations(enabled = true) {
  return useQuery({
    queryKey: chatKeys.conversations(),
    queryFn: () => getConversations(50, 0),
    enabled,
    staleTime: 10_000,
    refetchOnWindowFocus: true,
    retry: 1,
  });
}

// =====================================================
// CREATE CONVERSATION
// =====================================================

export function useCreateConversation() {
  const queryClient = useQueryClient();

  return useMutation({
    mutationFn: createConversation,

    onSuccess: async () => {
      await queryClient.invalidateQueries({
        queryKey: chatKeys.conversations(),
      });
    },
  });
}

// =====================================================
// MESSAGE HISTORY
// =====================================================

export function useMessages(conversationId: string | null) {
  return useInfiniteQuery({
    queryKey: chatKeys.messages(conversationId ?? ""),

    queryFn: ({ pageParam }) =>
      getMessages(conversationId!, 40, pageParam as string | undefined),

    initialPageParam: undefined as string | undefined,

    enabled: Boolean(conversationId),

    getNextPageParam: (lastPage) => {
      if (!lastPage.has_more || lastPage.items.length === 0) {
        return undefined;
      }

      return lastPage.items[0].message_id;
    },

    staleTime: 5_000,

    retry: 1,
  });
}

// =====================================================
// SEND MESSAGE
// =====================================================

export function useSendMessage() {
  const queryClient = useQueryClient();

  return useMutation({
    mutationFn: ({
      conversationId,
      content,
    }: {
      conversationId: string;
      content: string;
    }) => sendMessage(conversationId, content),

    onSuccess: async (_data, variables) => {
      await Promise.all([
        queryClient.invalidateQueries({
          queryKey: chatKeys.messages(variables.conversationId),
        }),

        queryClient.invalidateQueries({
          queryKey: chatKeys.conversations(),
        }),
      ]);
    },
  });
}

// =====================================================
// MARK CONVERSATION READ
// =====================================================

export function useMarkConversationRead() {
  const queryClient = useQueryClient();

  return useMutation({
    mutationFn: markConversationRead,

    onSuccess: async (_data, conversationId) => {
      await Promise.all([
        queryClient.invalidateQueries({
          queryKey: chatKeys.conversations(),
        }),

        queryClient.invalidateQueries({
          queryKey: chatKeys.messages(conversationId),
        }),
      ]);
    },
  });
}
