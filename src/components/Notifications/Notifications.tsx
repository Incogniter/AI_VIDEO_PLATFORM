import { useEffect, useRef, useState } from "react";
import { useNavigate } from "react-router-dom";
import { Bell, CheckCheck } from "lucide-react";

import { useAuth } from "../../auth/AuthProvider";
import { useAuthDialog } from "../../auth/AuthDialogProvider";

import {
  useMarkAllNotificationsRead,
  useMarkNotificationRead,
  useNotifications,
} from "../../hooks/useWatch";

import { useNotificationRealtime } from "../../hooks/useNotificationRealtime";

import type { WatchNotification } from "../../api/watch";

import "./Notifications.css";

function formatNotificationTime(date: string) {
  const timestamp = new Date(date).getTime();

  if (!Number.isFinite(timestamp)) return "";

  const difference = Math.max(0, Date.now() - timestamp);
  const minutes = Math.floor(difference / 60_000);

  if (minutes < 1) return "Just now";
  if (minutes < 60) return `${minutes}m ago`;

  const hours = Math.floor(minutes / 60);

  if (hours < 24) return `${hours}h ago`;

  const days = Math.floor(hours / 24);

  if (days < 7) return `${days}d ago`;

  return new Date(date).toLocaleDateString();
}

export default function Notifications() {
  const [isOpen, setIsOpen] = useState(false);

  const wrapperRef = useRef<HTMLDivElement>(null);

  const navigate = useNavigate();

  const { user } = useAuth();
  const { requestAuth } = useAuthDialog();

  const notificationsQuery = useNotifications(Boolean(user));

  const markNotificationRead = useMarkNotificationRead();
  const markAllNotificationsRead = useMarkAllNotificationsRead();

  const notifications = notificationsQuery.data?.items ?? [];
  const unreadCount = notificationsQuery.data?.unread_count ?? 0;

  // Keep notifications updated across the application.
  useNotificationRealtime(user?.id);

  // Close dropdown when clicking outside or pressing Escape.
  useEffect(() => {
    function handlePointerDown(event: PointerEvent) {
      if (
        event.target instanceof Node &&
        !wrapperRef.current?.contains(event.target)
      ) {
        setIsOpen(false);
      }
    }

    function handleKeyDown(event: KeyboardEvent) {
      if (event.key === "Escape") {
        setIsOpen(false);
      }
    }

    document.addEventListener("pointerdown", handlePointerDown);
    document.addEventListener("keydown", handleKeyDown);

    return () => {
      document.removeEventListener("pointerdown", handlePointerDown);
      document.removeEventListener("keydown", handleKeyDown);
    };
  }, []);

  function toggleNotifications() {
    if (!user) {
      requestAuth();
      return;
    }

    setIsOpen((previous) => !previous);
  }

function handleNotificationClick(notification: WatchNotification) {
  if (!notification.is_read) {
    markNotificationRead.mutate(notification.id);
  }

  setIsOpen(false);

  if (notification.conversation_id) {
    navigate(`/inbox?conversation=${notification.conversation_id}`);
    return;
  }

  if (notification.video_id) {
    navigate(`/watch/${notification.video_id}`);
  }
}

  function handleMarkAllRead() {
    if (unreadCount > 0 && !markAllNotificationsRead.isPending) {
      markAllNotificationsRead.mutate();
    }
  }

  return (
    <div className="notification-wrapper" ref={wrapperRef}>
      <button
        type="button"
        className="icon-button notification-button"
        aria-label={`Notifications${
          unreadCount ? `, ${unreadCount} unread` : ""
        }`}
        aria-expanded={isOpen}
        aria-haspopup="dialog"
        onClick={toggleNotifications}
      >
        <Bell size={19} />

        {unreadCount > 0 && (
          <span className="notification-count">
            {unreadCount > 99 ? "99+" : unreadCount}
          </span>
        )}
      </button>

      {isOpen && (
        <section
          className="notification-panel"
          role="dialog"
          aria-label="Notifications"
        >
          <div className="notification-panel-header">
            <div>
              <h3>Notifications</h3>
              <span>{unreadCount} unread</span>
            </div>

            <button
              type="button"
              className="notification-mark-all"
              onClick={handleMarkAllRead}
              disabled={unreadCount === 0 || markAllNotificationsRead.isPending}
            >
              <CheckCheck size={15} />
              Mark all read
            </button>
          </div>

          <div className="notification-list">
            {notificationsQuery.isLoading ? (
              <div className="notification-empty">Loading notifications...</div>
            ) : notificationsQuery.isError ? (
              <div className="notification-empty">
                <p>Could not load notifications.</p>

                <button
                  type="button"
                  onClick={() => notificationsQuery.refetch()}
                >
                  Try again
                </button>
              </div>
            ) : notifications.length === 0 ? (
              <div className="notification-empty">
                <Bell size={25} />
                <strong>You're all caught up</strong>
                <span>New activity will appear here.</span>
              </div>
            ) : (
              notifications.map((notification) => (
                <button
                  type="button"
                  key={notification.id}
                  className={`notification-item ${
                    notification.is_read ? "" : "unread"
                  }`}
                  onClick={() => handleNotificationClick(notification)}
                >
                  <div className="notification-avatar">
                    {notification.actor_avatar ? (
                      <img src={notification.actor_avatar} alt="" />
                    ) : (
                      <span>
                        {(
                          notification.actor_name?.trim()?.[0] ?? "S"
                        ).toUpperCase()}
                      </span>
                    )}
                  </div>

                  <div className="notification-content">
                    <p>
                      {notification.type === "new_message"
                        ? `${notification.actor_name || "Someone"} sent you a message: ${notification.message}`
                        : notification.message}
                    </p>

                    <time dateTime={notification.created_at}>
                      {formatNotificationTime(notification.created_at)}
                    </time>
                  </div>

                  {!notification.is_read && (
                    <span className="notification-unread-dot" />
                  )}
                </button>
              ))
            )}
          </div>

          {notifications.length > 0 && (
            <div className="notification-panel-footer">
              <span>
                Showing {notifications.length} of{" "}
                {notificationsQuery.data?.total ?? 0}
              </span>
            </div>
          )}
        </section>
      )}
    </div>
  );
}
