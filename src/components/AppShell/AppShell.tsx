import {
  Suspense,
  useEffect,
  useRef,
  useState,
  type FormEvent,
  type MouseEvent,
} from "react";

import { NavLink, Outlet, useNavigate } from "react-router-dom";

import {
  Bell,
  Check,
  CheckCheck,
  Compass,
  House,
  Menu,
  MessageCircle,
  Plus,
  Search,
  UserRound,
  X,
} from "lucide-react";

import { useAuth } from "../../auth/AuthProvider";
import { useAuthDialog } from "../../auth/AuthDialogProvider";
import { getDisplayName } from "../../auth/profile";
import {
  useMarkAllNotificationsRead,
  useMarkNotificationRead,
  useNotifications,
} from "../../hooks/useWatch";

import { useNotificationRealtime } from "../../hooks/useNotificationRealtime";
import { APP_BRAND, APP_ROUTES } from "../../constants/app";
import { useApiHealth } from "../../hooks/useApiHealth";
import { useProfile } from "../../hooks/useProfile";
import PageSkeleton from "../PageSkeleton/PageSkeleton";
import UserAvatar from "../UserAvatar/UserAvatar";
import "./AppShell.css";

const links: {
  label: string;
  to?: string;
  icon: typeof House;
  badge?: string;
}[] = [
  { label: "Home", to: APP_ROUTES.home, icon: House },
  { label: "Explore", to: APP_ROUTES.explore, icon: Compass },
  { label: "Upload", icon: Plus },
  { label: "Inbox", to: APP_ROUTES.inbox, icon: MessageCircle, badge: "2" },
  { label: "You", to: APP_ROUTES.profile, icon: UserRound },
];

export default function AppShell() {
  const [searchOpen, setSearchOpen] = useState(false);
  const [query, setQuery] = useState("");

  const navigate = useNavigate();

  const { user } = useAuth();
  const { requestAuth } = useAuthDialog();
const [notificationsOpen, setNotificationsOpen] = useState(false);

const notificationsRef = useRef<HTMLDivElement>(null);

const notificationsQuery = useNotifications(Boolean(user));

const markNotificationRead = useMarkNotificationRead();
const markAllNotificationsRead = useMarkAllNotificationsRead();

const notifications = notificationsQuery.data?.items ?? [];

const unreadCount = notificationsQuery.data?.unread_count ?? 0;

useNotificationRealtime(user?.id);
  const apiHealth = useApiHealth();
  const apiIsHealthy = apiHealth.data?.status === "healthy";

  const profileQuery = useProfile();
  const profile = profileQuery.data;

  const displayName = profile?.display_name?.trim() || getDisplayName(user);

  const avatarUrl = profile?.avatar_url || undefined;

  const searchFormRef = useRef<HTMLFormElement>(null);
  const mobileMenuRef = useRef<HTMLButtonElement>(null);

  // Close search when clicking outside the search form and menu button.
  useEffect(() => {
    function handleOutsideClick(event: PointerEvent) {
      const target = event.target;

      if (!(target instanceof Node)) return;

      const clickedSearch = searchFormRef.current?.contains(target);

      const clickedMenu = mobileMenuRef.current?.contains(target);

      if (!clickedSearch && !clickedMenu) {
        setSearchOpen(false);
      }
    }

    function handleEscape(event: KeyboardEvent) {
      if (event.key === "Escape") {
        setSearchOpen(false);
      }
    }

    document.addEventListener("pointerdown", handleOutsideClick);
    document.addEventListener("keydown", handleEscape);

    return () => {
      document.removeEventListener("pointerdown", handleOutsideClick);
      document.removeEventListener("keydown", handleEscape);
    };
  }, []);
function toggleNotifications() {
  if (!user) {
    requestAuth();
    return;
  }

  setNotificationsOpen((previous) => !previous);
}

function handleNotificationClick(notification: (typeof notifications)[number]) {
  if (!notification.is_read) {
    markNotificationRead.mutate(notification.id);
  }

  setNotificationsOpen(false);

  if (notification.video_id) {
    navigate(`/watch/${notification.video_id}`);
  }
}

function handleMarkAllRead() {
  if (unreadCount > 0) {
    markAllNotificationsRead.mutate();
  }
}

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
  function submitSearch(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();

    const searchTerm = query.trim();

    if (!searchTerm) return;

    navigate(`${APP_ROUTES.explore}?q=${encodeURIComponent(searchTerm)}`);

    setSearchOpen(false);
  }

  function clearSearch() {
    setQuery("");
    searchFormRef.current?.querySelector("input")?.focus();
  }

  function toggleSearch() {
    setSearchOpen((previous) => !previous);
  }

  function requestUpload() {
    if (user) {
      navigate(APP_ROUTES.upload);
    } else {
      requestAuth(APP_ROUTES.upload);
    }
  }

  function handlePrivateNavigation(
    event: MouseEvent<HTMLAnchorElement>,
    path: string,
  ) {
    if (!user && path === APP_ROUTES.inbox) {
      event.preventDefault();
      requestAuth(APP_ROUTES.inbox);
    }
  }

  return (
    <div className="app-frame">
      {/* Desktop Sidebar */}
      <aside className="sidebar">
        <NavLink
          to={APP_ROUTES.home}
          className="brand"
          aria-label="Streamline home"
        >
          <span className="brand-mark">
            <span />
          </span>

          <span>{APP_BRAND}</span>
        </NavLink>

        <div className="nav-label">YOUR SPACE</div>

        <nav className="side-nav" aria-label="Main navigation">
          {links.map(({ label, to, icon: Icon, badge }) =>
            label === "Upload" ? (
              <button
                key={label}
                type="button"
                className="nav-item nav-button"
                onClick={requestUpload}
              >
                <Icon size={19} strokeWidth={1.8} />
                <span>{label}</span>
              </button>
            ) : (
              <NavLink
                key={label}
                to={to!}
                end={to === APP_ROUTES.home}
                onClick={(event) => handlePrivateNavigation(event, to!)}
                className={({ isActive }) =>
                  `nav-item${isActive ? " active" : ""}`
                }
              >
                <Icon size={19} strokeWidth={1.8} />

                <span>{label}</span>

                {badge && <span className="nav-badge">{badge}</span>}
              </NavLink>
            ),
          )}
        </nav>

        {/* Sidebar Bottom */}
        <div className="sidebar-bottom">
          <div
            className={`api-status ${
              apiIsHealthy
                ? "online"
                : apiHealth.isLoading
                  ? "connecting"
                  : "offline"
            }`}
            title={
              apiHealth.data?.service ||
              apiHealth.error?.message ||
              "API connection status"
            }
          >
            <span className="api-status-dot" />

            {apiIsHealthy
              ? "API connected"
              : apiHealth.isLoading
                ? "Connecting to API"
                : "API unavailable"}
          </div>

          <div className="creator-card">
            <div className="creator-card-icon">
              <Plus size={17} />
            </div>

            <strong>Create something</strong>

            <span>Upload a video and share your perspective.</span>

            <button
              type="button"
              className="text-link upload-cta"
              onClick={requestUpload}
            >
              Upload video <span>↗</span>
            </button>
          </div>

          <button
            type="button"
            className="profile-row"
            onClick={() => navigate(APP_ROUTES.profile)}
          >
            <UserAvatar
              user={user}
              name={displayName}
              avatarUrl={avatarUrl}
              className="top-avatar"
            />

            <span className="profile-meta">
              <strong>{displayName}</strong>

              <small>{user?.email || user?.phone || "Guest account"}</small>
            </span>

            <span className="profile-more">···</span>
          </button>
        </div>
      </aside>

      {/* Main Content */}
      <div className="main-column">
        {/* Header */}
        <header className="topbar">
          {/* Mobile Search Toggle */}
          <button
            ref={mobileMenuRef}
            type="button"
            className="mobile-menu icon-button"
            aria-label={searchOpen ? "Close search" : "Open search"}
            aria-expanded={searchOpen}
            onClick={toggleSearch}
          >
            {searchOpen ? <X size={20} /> : <Menu size={20} />}
          </button>

          {/* Mobile Brand */}
          <NavLink to={APP_ROUTES.home} className="mobile-brand">
            <span className="brand-mark">
              <span />
            </span>

            {APP_BRAND}
          </NavLink>

          {/* Header Actions */}
          <div className="topbar-actions">
            {/* Search */}
            <form
              ref={searchFormRef}
              className={`search-box ${searchOpen ? "search-box-open" : ""}`}
              onSubmit={submitSearch}
              onClick={() => setSearchOpen(true)}
            >
              <Search size={18} className="search-icon" />

              <input
                aria-label="Search videos, creators, topics"
                placeholder="Search videos, creators, topics..."
                value={query}
                onChange={(event) => setQuery(event.target.value)}
                onFocus={() => setSearchOpen(true)}
              />

              {/* Clear Search */}
              {query && (
                <button
                  type="button"
                  className="search-clear"
                  aria-label="Clear search"
                  onClick={(event) => {
                    event.stopPropagation();
                    clearSearch();
                  }}
                >
                  <X size={15} />
                </button>
              )}

              <kbd>⌘ K</kbd>
            </form>
            {/* Notifications */}
            {/* Notifications */}
            <div className="notification-wrapper" ref={notificationsRef}>
              <button
                type="button"
                className="icon-button notification-button"
                aria-label={`Notifications${unreadCount ? `, ${unreadCount} unread` : ""}`}
                aria-expanded={notificationsOpen}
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

              {notificationsOpen && (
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
                      disabled={
                        unreadCount === 0 || markAllNotificationsRead.isPending
                      }
                    >
                      <CheckCheck size={15} />
                      Mark all read
                    </button>
                  </div>

                  <div className="notification-list">
                    {notificationsQuery.isLoading ? (
                      <div className="notification-empty">
                        Loading notifications...
                      </div>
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
                            <p>{notification.message}</p>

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

            {/* Profile */}
            <button
              type="button"
              className="profile-avatar-button"
              aria-label="Your profile"
              onClick={() => navigate(APP_ROUTES.profile)}
            >
              <UserAvatar
                user={user}
                name={displayName}
                avatarUrl={avatarUrl}
                className="top-avatar"
              />
            </button>
          </div>
        </header>

        {/* Page Content */}
        <main className="page-content">
          <Suspense fallback={<PageSkeleton />}>
            <Outlet />
          </Suspense>
        </main>

        {/* Mobile Bottom Navigation */}
        <nav className="mobile-nav" aria-label="Mobile navigation">
          {links.map(({ label, to, icon: Icon }) =>
            label === "Upload" ? (
              <button
                key={label}
                type="button"
                className="mobile-nav-item mobile-nav-button"
                onClick={requestUpload}
              >
                <Icon size={20} />
                <span>{label}</span>
              </button>
            ) : (
              <NavLink
                key={label}
                to={to!}
                end={to === APP_ROUTES.home}
                onClick={(event) => handlePrivateNavigation(event, to!)}
                className={({ isActive }) =>
                  `mobile-nav-item${isActive ? " active" : ""}`
                }
              >
                <Icon size={20} />
                <span>{label}</span>
              </NavLink>
            ),
          )}
        </nav>
      </div>
    </div>
  );
}
