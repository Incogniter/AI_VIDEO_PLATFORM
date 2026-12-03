import { apiClient } from "./client";

// =====================================================
// TYPES
// =====================================================

export type ChatUser = {
  user_id: string;
  display_name: string;
  avatar_url: string | null;
};

export type Conversation = {
  conversation_id: string;
  other_user: ChatUser;
  last_message: string | null;
  last_message_sender_id: string | null;
  last_message_at: string | null;
  unread_count: number;
  created_at: string;
};

export type ConversationListResponse = {
  items: Conversation[];
  total: number;
  unread_total: number;
  limit: number;
  offset: number;
};

export type ChatMessage = {
  message_id: string;
  sender_id: string;
  sender_display_name: string;
  sender_avatar_url: string | null;
  content: string;
  created_at: string;
  edited_at: string | null;
  is_read: boolean;
};

export type MessagesResponse = {
  items: ChatMessage[];
  has_more: boolean;
  conversation_id: string;
};

export type CreateConversationResponse = {
  conversation_id: string;
  created: boolean;
};

export type SendMessageResponse = ChatMessage & {
  conversation_id: string;
  recipient_id: string;
};

export type ReadConversationResponse = {
  conversation_id: string;
  reader_id: string;
  recipient_id: string | null;
  status: string;
};

// =====================================================
// API
// =====================================================

export async function getConversations(limit = 50, offset = 0) {
  const { data } = await apiClient.get<ConversationListResponse>(
    "/chat/conversations",
    {
      params: { limit, offset },
    },
  );

  return data;
}

export async function createConversation(recipientId: string) {
  const { data } = await apiClient.post<CreateConversationResponse>(
    "/chat/conversations",
    {
      recipient_id: recipientId,
    },
  );

  return data;
}

export async function getMessages(
  conversationId: string,
  limit = 40,
  before?: string,
) {
  const { data } = await apiClient.get<MessagesResponse>(
    `/chat/conversations/${encodeURIComponent(conversationId)}/messages`,
    {
      params: {
        limit,
        ...(before ? { before } : {}),
      },
    },
  );

  return data;
}

export async function sendMessage(conversationId: string, content: string) {
  const { data } = await apiClient.post<SendMessageResponse>(
    `/chat/conversations/${encodeURIComponent(conversationId)}/messages`,
    {
      content,
    },
  );

  return data;
}

export async function markConversationRead(conversationId: string) {
  const { data } = await apiClient.post<ReadConversationResponse>(
    `/chat/conversations/${encodeURIComponent(conversationId)}/read`,
  );

  return data;
}
