import {
  useEffect,
  useMemo,
  useRef,
  useState,
  type FormEvent,
  type KeyboardEvent,
} from "react";

import { useNavigate, useSearchParams } from "react-router-dom";

import {
  ArrowLeft,
  ArrowUp,
  CheckCheck,
  MessageCircle,
  Search,
  UserRound,
  LoaderCircle,
} from "lucide-react";

import { useAuth } from "../../auth/AuthProvider";

import {
  useConversations,
  useCreateConversation,
  useMarkConversationRead,
  useMessages,
  useSendMessage,
} from "../../hooks/useChat";

import type { ChatMessage, Conversation } from "../../api/chat";

import UserAvatar from "../../components/UserAvatar/UserAvatar";

import "./InboxPage.css";

// =====================================================
// HELPERS
// =====================================================

function formatMessageTime(value: string) {
  return new Intl.DateTimeFormat(undefined, {
    hour: "numeric",
    minute: "2-digit",
  }).format(new Date(value));
}

function formatConversationTime(value: string | null) {
  if (!value) return "";

  const date = new Date(value);
  const now = new Date();

  const sameDay =
    date.getFullYear() === now.getFullYear() &&
    date.getMonth() === now.getMonth() &&
    date.getDate() === now.getDate();

  if (sameDay) {
    return formatMessageTime(value);
  }

  const yesterday = new Date(now);

  yesterday.setDate(now.getDate() - 1);

  const isYesterday =
    date.getFullYear() === yesterday.getFullYear() &&
    date.getMonth() === yesterday.getMonth() &&
    date.getDate() === yesterday.getDate();

  if (isYesterday) return "Yesterday";

  return new Intl.DateTimeFormat(undefined, {
    day: "numeric",
    month: "short",
  }).format(date);
}

function formatDateDivider(value: string) {
  const date = new Date(value);
  const today = new Date();

  if (date.toDateString() === today.toDateString()) {
    return "Today";
  }

  const yesterday = new Date();

  yesterday.setDate(yesterday.getDate() - 1);

  if (date.toDateString() === yesterday.toDateString()) {
    return "Yesterday";
  }

  return new Intl.DateTimeFormat(undefined, {
    day: "numeric",
    month: "long",
    year: "numeric",
  }).format(date);
}

function isSameDay(a: string, b: string) {
  return new Date(a).toDateString() === new Date(b).toDateString();
}

// =====================================================
// MESSAGE BUBBLE
// =====================================================

function MessageBubble({
  message,
  own,
}: {
  message: ChatMessage;
  own: boolean;
}) {
  return (
    <div
      className={`chat-message-row ${own ? "own-message" : "received-message"}`}
    >
      {!own && (
        <UserAvatar
          user={null}
          name={message.sender_display_name}
          avatarUrl={message.sender_avatar_url}
          size="small"
        />
      )}

      <div className="chat-message-content">
        <div className="chat-message-bubble">{message.content}</div>

        <div className="chat-message-meta">
          <span>{formatMessageTime(message.created_at)}</span>

          {own && (
            <span
              title={message.is_read ? "Read" : "Sent"}
              className="message-read-tooltip"
            >
              <CheckCheck
                size={14}
                className={`message-read-icon ${
                  message.is_read ? "is-read" : "is-sent"
                }`}
                aria-label={message.is_read ? "Read" : "Sent"}
              />
            </span>
          )}
        </div>
      </div>
    </div>
  );
}

// =====================================================
// CONVERSATION ITEM
// =====================================================

function ConversationItem({
  conversation,
  active,
  currentUserId,
  onClick,
}: {
  conversation: Conversation;
  active: boolean;
  currentUserId: string;
  onClick: () => void;
}) {
  const name = conversation.other_user.display_name || "Creator";

  const isOwnLastMessage =
    conversation.last_message_sender_id === currentUserId;

  return (
    <button
      type="button"
      className={`conversation-item ${active ? "active" : ""}`}
      onClick={onClick}
    >
      <UserAvatar
        user={null}
        name={name}
        avatarUrl={conversation.other_user.avatar_url}
        size="medium"
      />

      <div className="conversation-item-copy">
        <div className="conversation-item-heading">
          <strong>{name}</strong>

          <small>{formatConversationTime(conversation.last_message_at)}</small>
        </div>

        <div className="conversation-item-preview">
          <span>
            {conversation.last_message
              ? `${isOwnLastMessage ? "You: " : ""}${conversation.last_message}`
              : "Start a conversation"}
          </span>

          {conversation.unread_count > 0 && (
            <span className="conversation-unread">
              {conversation.unread_count > 99
                ? "99+"
                : conversation.unread_count}
            </span>
          )}
        </div>
      </div>
    </button>
  );
}

// =====================================================
// MAIN PAGE
// =====================================================

export default function InboxPage() {
  const { user } = useAuth();

  const navigate = useNavigate();

  const [searchParams, setSearchParams] = useSearchParams();

  const requestedUserId = searchParams.get("user");

  const requestedConversationId = searchParams.get("conversation");

  const [activeConversationId, setActiveConversationId] = useState<
    string | null
  >(requestedConversationId);

  const [search, setSearch] = useState("");

  const [message, setMessage] = useState("");

  const [mobileChatOpen, setMobileChatOpen] = useState(false);

  const [pageError, setPageError] = useState("");

  const messagesEndRef = useRef<HTMLDivElement>(null);

  const messageContainerRef = useRef<HTMLDivElement>(null);

  const previousMessageCount = useRef(0);

  // ===================================================
  // QUERIES
  // ===================================================

  const conversationsQuery = useConversations(Boolean(user));

  const conversations = conversationsQuery.data?.items ?? [];

  const activeConversation = conversations.find(
    (item) => item.conversation_id === activeConversationId,
  );

  const messagesQuery = useMessages(activeConversationId);

  const messages = useMemo(
    () => messagesQuery.data?.pages.flatMap((page) => page.items) ?? [],
    [messagesQuery.data],
  );

  // ===================================================
  // MUTATIONS
  // ===================================================

  const createConversationMutation = useCreateConversation();

  const sendMessageMutation = useSendMessage();

  const markReadMutation = useMarkConversationRead();

  // ===================================================
  // PROFILE-TO-CHAT NAVIGATION
  // ===================================================

  useEffect(() => {
    if (!requestedUserId || !user?.id) return;

    if (requestedUserId === user.id) {
      setSearchParams({}, { replace: true });
      return;
    }

    let active = true;

    async function openConversation() {
      try {
        setPageError("");

        const result = await createConversationMutation.mutateAsync(
          requestedUserId!,
        );

        if (!active) return;

        setActiveConversationId(result.conversation_id);

        setMobileChatOpen(true);

        setSearchParams(
          {
            conversation: result.conversation_id,
          },
          {
            replace: true,
          },
        );
      } catch (error) {
        if (active) {
          setPageError(
            error instanceof Error
              ? error.message
              : "Could not open this conversation.",
          );
        }
      }
    }

    void openConversation();

    return () => {
      active = false;
    };

    // Only react to a new requested user.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [requestedUserId, user?.id]);

  // ===================================================
  // RESTORE SELECTED CONVERSATION FROM URL
  // ===================================================

  useEffect(() => {
    if (!requestedConversationId) return;

    setActiveConversationId(requestedConversationId);

    setMobileChatOpen(true);
  }, [requestedConversationId]);

  // ===================================================
  // MARK CONVERSATION AS READ
  // ===================================================

  useEffect(() => {
    if (!activeConversationId || !messagesQuery.isSuccess) {
      return;
    }

    markReadMutation.mutate(activeConversationId);

    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [activeConversationId, messagesQuery.isSuccess]);

  // ===================================================
  // AUTO SCROLL
  // ===================================================

  useEffect(() => {
    const currentCount = messages.length;

    const isNewMessage = currentCount > previousMessageCount.current;

    if (isNewMessage && !messagesQuery.isFetchingNextPage) {
      messagesEndRef.current?.scrollIntoView({
        behavior: "smooth",
      });
    }

    previousMessageCount.current = currentCount;
  }, [messages.length, messagesQuery.isFetchingNextPage]);

  // ===================================================
  // CONVERSATION FILTERING
  // ===================================================

  const filteredConversations = useMemo(() => {
    const normalized = search.trim().toLowerCase();

    if (!normalized) return conversations;

    return conversations.filter((conversation) =>
      conversation.other_user.display_name.toLowerCase().includes(normalized),
    );
  }, [conversations, search]);

  // ===================================================
  // SELECT CONVERSATION
  // ===================================================

  function selectConversation(conversation: Conversation) {
    setActiveConversationId(conversation.conversation_id);

    setMobileChatOpen(true);

    setMessage("");
    setPageError("");

    setSearchParams(
      {
        conversation: conversation.conversation_id,
      },
      {
        replace: true,
      },
    );
  }

  // ===================================================
  // SEND MESSAGE
  // ===================================================

  async function handleSendMessage(event?: FormEvent<HTMLFormElement>) {
    event?.preventDefault();

    const content = message.trim();

    if (!content || !activeConversationId || sendMessageMutation.isPending) {
      return;
    }

    setPageError("");
    setMessage("");

    try {
      await sendMessageMutation.mutateAsync({
        conversationId: activeConversationId,
        content,
      });
    } catch (error) {
      setMessage(content);

      setPageError(
        error instanceof Error ? error.message : "Message could not be sent.",
      );
    }
  }

  // ===================================================
  // COMPOSER KEYBOARD
  // ===================================================

  function handleComposerKeyDown(event: KeyboardEvent<HTMLTextAreaElement>) {
    if (
      event.key === "Enter" &&
      !event.shiftKey &&
      !event.nativeEvent.isComposing
    ) {
      event.preventDefault();

      void handleSendMessage();
    }
  }

  // ===================================================
  // LOAD OLDER MESSAGES
  // ===================================================

  async function loadOlderMessages() {
    if (!messagesQuery.hasNextPage || messagesQuery.isFetchingNextPage) {
      return;
    }

    const container = messageContainerRef.current;

    const oldHeight = container?.scrollHeight ?? 0;

    await messagesQuery.fetchNextPage();

    requestAnimationFrame(() => {
      if (!container) return;

      const newHeight = container.scrollHeight;

      container.scrollTop = newHeight - oldHeight;
    });
  }

  // ===================================================
  // BACK TO CONVERSATION LIST
  // ===================================================

  function backToConversations() {
    setMobileChatOpen(false);
  }

  // ===================================================
  // RENDER
  // ===================================================

  if (!user) return null;

  return (
    <section className="inbox-page">
      {/* HEADER */}

      <div className="inbox-page-header">
        <div>
          <p className="eyebrow">YOUR SPACE</p>

          <h1>Messages</h1>

          <p>Conversations with your community.</p>
        </div>

        <div className="inbox-header-icon">
          <MessageCircle size={21} />
        </div>
      </div>

      {/* ERROR */}

      {pageError && (
        <div className="chat-page-error" role="alert">
          <span>{pageError}</span>

          <button type="button" onClick={() => setPageError("")}>
            Dismiss
          </button>
        </div>
      )}

      {/* CHAT LAYOUT */}

      <div
        className={`chat-layout ${mobileChatOpen ? "mobile-chat-active" : ""}`}
      >
        {/* ===========================================
            LEFT: CONVERSATIONS
        =========================================== */}

        <aside className="chat-sidebar">
          <div className="chat-sidebar-header">
            <div>
              <h2>Inbox</h2>

              <span>
                {conversationsQuery.isLoading
                  ? "Loading conversations..."
                  : `${conversations.length} conversations`}
              </span>
            </div>
          </div>

          {/* SEARCH */}

          <div className="chat-search">
            <Search size={16} />

            <input
              value={search}
              onChange={(event) => setSearch(event.target.value)}
              placeholder="Search conversations..."
              aria-label="Search conversations"
            />
          </div>

          {/* CONVERSATION LIST */}

          <div className="conversation-list">
            {conversationsQuery.isLoading && (
              <div className="chat-state">
                <LoaderCircle className="spin" size={23} />

                <span>Loading conversations...</span>
              </div>
            )}

            {conversationsQuery.isError && (
              <div className="chat-state error">
                <span>Could not load conversations.</span>

                <button
                  type="button"
                  onClick={() => void conversationsQuery.refetch()}
                >
                  Try again
                </button>
              </div>
            )}

            {!conversationsQuery.isLoading &&
              !conversationsQuery.isError &&
              filteredConversations.length === 0 && (
                <div className="chat-empty-list">
                  <MessageCircle size={26} />

                  <strong>
                    {search
                      ? "No matching conversations"
                      : "No conversations yet"}
                  </strong>

                  <span>
                    {search
                      ? "Try another name."
                      : "Visit a creator's profile and select Text to start chatting."}
                  </span>
                </div>
              )}

            {filteredConversations.map((conversation) => (
              <ConversationItem
                key={conversation.conversation_id}
                conversation={conversation}
                currentUserId={user.id}
                active={conversation.conversation_id === activeConversationId}
                onClick={() => selectConversation(conversation)}
              />
            ))}
          </div>
        </aside>

        {/* ===========================================
            RIGHT: CHAT WINDOW
        =========================================== */}

        <main className="chat-main">
          {!activeConversationId ? (
            <div className="chat-welcome">
              <div className="chat-welcome-icon">
                <MessageCircle size={30} />
              </div>

              <h2>Your conversations</h2>

              <p>
                Select a conversation to continue chatting, or visit a creator
                profile to start a new one.
              </p>
            </div>
          ) : (
            <>
              {/* CONVERSATION HEADER */}

              <header className="chat-main-header">
                <button
                  type="button"
                  className="chat-back-button"
                  onClick={backToConversations}
                  aria-label="Back to conversations"
                >
                  <ArrowLeft size={19} />
                </button>

                {activeConversation && (
                  <>
                    <UserAvatar
                      user={null}
                      name={activeConversation.other_user.display_name}
                      avatarUrl={activeConversation.other_user.avatar_url}
                      size="medium"
                    />

                    <div className="chat-contact-info">
                      <strong>
                        {activeConversation.other_user.display_name}
                      </strong>

                      <span>Conversation</span>
                    </div>

                    <button
                      type="button"
                      className="chat-header-action"
                      onClick={() =>
                        navigate(
                          `/users/${encodeURIComponent(
                            activeConversation.other_user.user_id,
                          )}`,
                        )
                      }
                      title="View profile"
                    >
                      <UserRound size={18} />
                    </button>
                  </>
                )}
              </header>

              {/* MESSAGES */}

              <div className="chat-messages" ref={messageContainerRef}>
                {messagesQuery.hasNextPage && (
                  <button
                    type="button"
                    className="load-older-messages"
                    onClick={() => void loadOlderMessages()}
                    disabled={messagesQuery.isFetchingNextPage}
                  >
                    {messagesQuery.isFetchingNextPage
                      ? "Loading older messages..."
                      : "Load older messages"}
                  </button>
                )}

                {messagesQuery.isLoading && (
                  <div className="chat-state">
                    <LoaderCircle className="spin" size={24} />

                    <span>Loading messages...</span>
                  </div>
                )}

                {messagesQuery.isError && (
                  <div className="chat-state error">
                    <span>Could not load messages.</span>

                    <button
                      type="button"
                      onClick={() => void messagesQuery.refetch()}
                    >
                      Try again
                    </button>
                  </div>
                )}

                {!messagesQuery.isLoading &&
                  !messagesQuery.isError &&
                  messages.length === 0 && (
                    <div className="chat-first-message">
                      <div>
                        <MessageCircle size={24} />
                      </div>

                      <strong>Start the conversation</strong>

                      <span>Send a message to say hello.</span>
                    </div>
                  )}

                {messages.map((item, index) => {
                  const previous = messages[index - 1];

                  const showDate =
                    !previous ||
                    !isSameDay(previous.created_at, item.created_at);

                  return (
                    <div key={item.message_id}>
                      {showDate && (
                        <div className="chat-date-divider">
                          <span>{formatDateDivider(item.created_at)}</span>
                        </div>
                      )}

                      <MessageBubble
                        message={item}
                        own={item.sender_id === user.id}
                      />
                    </div>
                  );
                })}

                <div ref={messagesEndRef} />
              </div>

              {/* COMPOSER */}

              <form className="chat-composer" onSubmit={handleSendMessage}>
                <div className="chat-composer-field">
                  <textarea
                    value={message}
                    onChange={(event) => setMessage(event.target.value)}
                    onKeyDown={handleComposerKeyDown}
                    placeholder="Write a message..."
                    rows={1}
                    maxLength={5000}
                    disabled={sendMessageMutation.isPending}
                  />

                  <button
                    type="submit"
                    className="chat-composer-send"
                    disabled={!message.trim() || sendMessageMutation.isPending}
                    aria-label="Send message"
                  >
                    {sendMessageMutation.isPending ? (
                      <LoaderCircle size={17} className="spin" />
                    ) : (
                      <ArrowUp size={19} />
                    )}
                  </button>
                </div>

                <span className="chat-composer-hint">
                  Enter to send · Shift + Enter for new line
                </span>
              </form>
            </>
          )}
        </main>
      </div>
    </section>
  );
}
