import {
  Suspense,
  useEffect,
  useRef,
  useState,
  type FormEvent,
  type MouseEvent,
} from "react";
import { useConversations, useChatRealtime } from "../../hooks/useChat";
import { NavLink, Outlet, useNavigate } from "react-router-dom";
import ChatToast from "../Notifications/ChatToast";
import {
  Compass,
  House,
  Menu,
  MessageCircle,
  Plus,
  Search,
  UserRound,
  X,
  BriefcaseBusiness,
} from "lucide-react";
import { useLocation } from "react-router-dom";
import { useQuery } from "@tanstack/react-query";
import { getSearchSuggestions } from "../../api/profiles";
import { useAuth } from "../../auth/AuthProvider";
import { useAuthDialog } from "../../auth/AuthDialogProvider";
import { getDisplayName } from "../../auth/profile";
import Notifications from "../Notifications/Notifications";
import { APP_BRAND, APP_ROUTES } from "../../constants/app";
import { useApiHealth } from "../../hooks/useApiHealth";
import { useProfile } from "../../hooks/useProfile";
import PageSkeleton from "../PageSkeleton/PageSkeleton";
import UserAvatar from "../UserAvatar/UserAvatar";
import "./AppShell.css";
import GoLiveButton from "../../components/GoLiveButton/GoLiveButton";
const links: {
  label: string;
  to?: string;
  icon: typeof House;
  badge?: string;
}[] = [
  { label: "Home", to: APP_ROUTES.home, icon: House },
  { label: "Explore", to: APP_ROUTES.explore, icon: Compass },
  { label: "Upload", icon: Plus },
  { label: "Inbox", to: APP_ROUTES.inbox, icon: MessageCircle },
  {
    label: "Portal",
    to: APP_ROUTES.jobPilot,
    icon: BriefcaseBusiness,
  },
  { label: "You", to: APP_ROUTES.profile, icon: UserRound },
];

export default function AppShell() {
  const [searchOpen, setSearchOpen] = useState(false);
  const [query, setQuery] = useState("");
  const [debouncedQuery, setDebouncedQuery] = useState("");
  const [activeSuggestion, setActiveSuggestion] = useState(-1);
  const navigate = useNavigate();

const { user, backendUser } = useAuth();
  const { requestAuth } = useAuthDialog();
  const canAccessJobPilot =
    backendUser?.permissions.includes("jobpilot:access") ?? false;
    const visibleLinks = links.filter(
      (link) => link.label !== "JobPilot" || canAccessJobPilot,
    );
  useChatRealtime(user?.id);
  const conversationsQuery = useConversations(Boolean(user));

  const unreadMessages =
    conversationsQuery.data?.unread_total ??
    conversationsQuery.data?.items.reduce(
      (total, conversation) => total + conversation.unread_count,
      0,
    ) ??
    0;

  const inboxBadge = unreadMessages > 99 ? "99+" : String(unreadMessages);
  const apiHealth = useApiHealth();
  const apiIsHealthy = apiHealth.data?.status === "healthy";

  const profileQuery = useProfile();
  const profile = profileQuery.data;

  const displayName = profile?.display_name?.trim() || getDisplayName(user);

  const avatarUrl = profile?.avatar_url || undefined;

  const searchFormRef = useRef<HTMLFormElement>(null);
  const mobileMenuRef = useRef<HTMLButtonElement>(null);
    const location = useLocation();

    const isLiveStudio = location.pathname === "/live/studio";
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
  useEffect(() => {
    const timer = window.setTimeout(() => {
      setDebouncedQuery(query.trim());
      setActiveSuggestion(-1);
    }, 250);

    return () => window.clearTimeout(timer);
  }, [query]);
  const suggestionsQuery = useQuery({
    queryKey: ["search-suggestions", debouncedQuery],
    queryFn: () => getSearchSuggestions(debouncedQuery),
    enabled: searchOpen && debouncedQuery.length >= 2,
    staleTime: 30_000,
    retry: false,
  });
  const suggestions = [
    ...(suggestionsQuery.data?.users ?? []).map((item) => ({
      type: "user" as const,
      id: item.user_id,
      title: item.display_name,
      avatarUrl: item.avatar_url,
    })),
    ...(suggestionsQuery.data?.videos ?? []).map((item) => ({
      type: "video" as const,
      id: item.video_id,
      title: item.title,
      thumbnailUrl: item.thumbnail_url,
      creatorName: item.creator_display_name,
      creatorAvatarUrl: item.creator_avatar_url,
    })),
  ];
  function selectSuggestion(index: number) {
    const item = suggestions[index];

    if (!item) return;

    if (item.type === "user") {
      navigate(
        user?.id === item.id
          ? APP_ROUTES.profile
          : `/users/${encodeURIComponent(item.id)}`,
      );
    } else {
      navigate(`/watch/${encodeURIComponent(item.id)}`);
    }

    setQuery("");
    setDebouncedQuery("");
    setActiveSuggestion(-1);
    setSearchOpen(false);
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
      <ChatToast />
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

        <nav
          className="side-nav"
          aria-label="Main navigation"
          aria-disabled={isLiveStudio}
        >
          {visibleLinks.map(({ label, to, icon: Icon, badge }) =>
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
                {label === "Inbox" && unreadMessages > 0 ? (
                  <span className="nav-badge nav-badge-unread">
                    {inboxBadge}
                  </span>
                ) : (
                  badge && <span className="nav-badge">{badge}</span>
                )}{" "}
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
          {canAccessJobPilot && (
            <NavLink
              to="/jobpilot"
              className={({ isActive }) =>
                `nav-item${isActive ? " active" : ""}`
              }
            >
              <span>JobPilot</span>
            </NavLink>
          )}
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
                onKeyDown={(event) => {
                  const suggestionsAreCurrent =
                    debouncedQuery === query.trim() &&
                    debouncedQuery.length >= 2 &&
                    !suggestionsQuery.isFetching;

                  if (!suggestionsAreCurrent || suggestions.length === 0) {
                    if (event.key === "Escape") {
                      setActiveSuggestion(-1);
                      setSearchOpen(false);
                    }
                    return;
                  }

                  if (event.key === "ArrowDown") {
                    event.preventDefault();

                    setActiveSuggestion((current) =>
                      current >= suggestions.length - 1 ? 0 : current + 1,
                    );
                  }

                  if (event.key === "ArrowUp") {
                    event.preventDefault();

                    setActiveSuggestion((current) =>
                      current <= 0 ? suggestions.length - 1 : current - 1,
                    );
                  }

                  if (event.key === "Enter" && activeSuggestion >= 0) {
                    event.preventDefault();
                    selectSuggestion(activeSuggestion);
                  }

                  if (event.key === "Escape") {
                    setActiveSuggestion(-1);
                    setSearchOpen(false);
                  }
                }}
                onChange={(event) => {
                  setActiveSuggestion(-1);
                  setQuery(event.target.value);
                }}
                onFocus={() => setSearchOpen(true)}
              />
              {searchOpen && query.trim().length >= 2 && (
                <div className="search-suggestions">
                  {debouncedQuery !== query.trim() ||
                  debouncedQuery.length < 2 ||
                  suggestionsQuery.isFetching ? (
                    <div className="search-suggestion-state">Searching...</div>
                  ) : suggestionsQuery.isError ? (
                    <div className="search-suggestion-state error">
                      Suggestions are temporarily unavailable.
                    </div>
                  ) : suggestions.length === 0 ? (
                    <div className="search-suggestion-state">
                      No people or videos found.
                    </div>
                  ) : (
                    <>
                      {suggestionsQuery.data?.users.length ? (
                        <div className="search-suggestion-group">
                          <span className="search-suggestion-heading">
                            PEOPLE
                          </span>

                          {suggestions.map((item, index) => {
                            if (item.type !== "user") return null;

                            return (
                              <button
                                key={`user-${item.id}`}
                                type="button"
                                className={`search-suggestion-item ${
                                  activeSuggestion === index ? "active" : ""
                                }`}
                                onMouseEnter={() => setActiveSuggestion(index)}
                                onClick={() => selectSuggestion(index)}
                              >
                                <UserAvatar
                                  user={null}
                                  name={item.title}
                                  avatarUrl={item.avatarUrl}
                                />

                                <span className="search-suggestion-copy">
                                  <strong>{item.title}</strong>
                                  <small>Creator</small>
                                </span>
                              </button>
                            );
                          })}
                        </div>
                      ) : null}

                      {suggestionsQuery.data?.videos.length ? (
                        <div className="search-suggestion-group">
                          <span className="search-suggestion-heading">
                            VIDEOS
                          </span>

                          {suggestions.map((item, index) => {
                            if (item.type !== "video") return null;

                            return (
                              <button
                                key={`video-${item.id}`}
                                type="button"
                                className={`search-suggestion-item ${
                                  activeSuggestion === index ? "active" : ""
                                }`}
                                onMouseEnter={() => setActiveSuggestion(index)}
                                onClick={() => selectSuggestion(index)}
                              >
                                <div className="search-suggestion-thumbnail">
                                  {item.thumbnailUrl ? (
                                    <img src={item.thumbnailUrl} alt="" />
                                  ) : (
                                    <Search size={16} />
                                  )}
                                </div>

                                <span className="search-suggestion-copy">
                                  <strong>{item.title}</strong>

                                  <small className="search-suggestion-creator">
                                    <UserAvatar
                                      user={null}
                                      name={item.creatorName}
                                      avatarUrl={item.creatorAvatarUrl}
                                      size="small"
                                      className="search-suggestion-creator-avatar"
                                    />

                                    <span>{item.creatorName}</span>
                                  </small>
                                </span>
                              </button>
                            );
                          })}
                        </div>
                      ) : null}
                    </>
                  )}
                </div>
              )}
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

            <GoLiveButton />
            {/* Notifications */}
            <Notifications />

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
        <nav
          className="mobile-nav"
          aria-label="Mobile navigation"
          aria-disabled={isLiveStudio}
        >
          {links.map(({ label, to, icon: Icon }) =>
            label === "Upload" ? (
              <button
                key={label}
                type="button"
                className="mobile-nav-item mobile-nav-button"
                onClick={requestUpload}
              >
                <Icon size={20} />
                <span>{label}</span>a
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

                {label === "Inbox" && unreadMessages > 0 && (
                  <span className="mobile-nav-badge">{inboxBadge}</span>
                )}
              </NavLink>
            ),
          )}
        </nav>
      </div>
      <GoLiveButton mobile />
    </div>
  );
}
