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

import { useEffect } from "react";
import { supabase } from "../auth/supabase";

type ChatMessageEvent = {
  id?: string;
  message_id?: string;
  conversation_id: string;
  sender_id: string;
  content: string;
  created_at: string;
  edited_at?: string | null;
};

type ChatReadEvent = {
  conversation_id: string;
  reader_id: string;
  last_read_at: string | null;
};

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
    staleTime: 30_000,
    refetchOnWindowFocus: false,
    refetchOnReconnect: false,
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

// =====================================================
// CHAT REALTIME
// =====================================================

export function useChatRealtime(userId: string | undefined) {
  const queryClient = useQueryClient();

  useEffect(() => {
    if (!userId || !supabase) return;

    let disposed = false;

    const topic = `chat:user:${userId}`;
    const supabaseClient = supabase;

    const refreshChat = () => {
      if (disposed) return;

      void queryClient.invalidateQueries({
        queryKey: chatKeys.all,
      });
    };

    const handleMessage = async (payload: ChatMessageEvent) => {
      if (!payload?.conversation_id || !payload.sender_id) return;

      refreshChat();

      // Do not show a toast for messages sent by the current user.
      if (payload.sender_id === userId) return;

      const activeConversation =
        window.location.pathname === "/inbox"
          ? new URLSearchParams(window.location.search).get("conversation")
          : null;

      if (activeConversation === payload.conversation_id) {
        try {
          await markConversationRead(payload.conversation_id);

          refreshChat();
        } catch (error) {
          console.error(
            "[Chat Realtime] Could not mark conversation as read:",
            error,
          );
        }

        return;
      }

      window.dispatchEvent(
        new CustomEvent("synapse:chat-toast", {
          detail: {
            conversationId: payload.conversation_id,
            senderId: payload.sender_id,
            senderName: "New message",
            senderAvatar: null,
            content: payload.content || "Sent you a message.",
          },
        }),
      );
    };

    const handleRead = (payload: ChatReadEvent) => {
      if (!payload?.conversation_id) return;

      void queryClient.invalidateQueries({
        queryKey: chatKeys.messages(payload.conversation_id),
      });

      refreshChat();
    };

    const channel = supabaseClient
      .channel(topic, {
        config: {
          private: true,
        },
      })
      .on("broadcast", { event: "chat.message.created" }, ({ payload }) => {
        void handleMessage(payload as ChatMessageEvent);
      })
      .on("broadcast", { event: "chat.message.read" }, ({ payload }) => {
        handleRead(payload as ChatReadEvent);
      })
      .subscribe((status, error) => {
        console.info("[Chat Realtime]", {
          topic,
          status,
          error: error?.message,
        });

        if (status === "SUBSCRIBED") {
          refreshChat();
        }
      });

    return () => {
      disposed = true;

      void supabaseClient.removeChannel(channel);
    };
  }, [userId, queryClient]);
}