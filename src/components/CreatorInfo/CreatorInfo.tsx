import { Link } from "react-router-dom";

import { useAuth } from "../../auth/AuthProvider";
import { useAuthDialog } from "../../auth/AuthDialogProvider";

import UserAvatar from "../UserAvatar/UserAvatar";

import {
  useCreatorSubscription,
  useToggleSubscription,
} from "../../hooks/useWatch";

import "./CreatorInfo.css";

type Props = {
  creatorId: string;
  displayName: string;
  avatarUrl?: string | null;
  bio?: string | null;
};

export default function CreatorInfo({
  creatorId,
  displayName,
  avatarUrl,
  bio,
}: Props) {
  const { user } = useAuth();
  const { requestAuth } = useAuthDialog();

  const {
    data: subscription,
    isLoading,
    isError,
  } = useCreatorSubscription(creatorId);

  const toggleSubscription = useToggleSubscription(creatorId);

  const isOwnChannel = user?.id === creatorId;

  const isSubscribed = subscription?.is_subscribed ?? false;

  const profilePath = isOwnChannel
    ? "/you"
    : `/users/${encodeURIComponent(creatorId)}`;

  async function handleSubscription() {
    if (!user) {
      requestAuth();
      return;
    }

    try {
      await toggleSubscription.mutateAsync(isSubscribed);
    } catch (error) {
      console.error("Could not update subscription:", error);
    }
  }

  return (
    <div className="watch-creator">
      <Link
        to={profilePath}
        className="watch-creator-identity"
        aria-label={`View ${displayName}'s profile`}
      >
        <UserAvatar
          user={null}
          name={displayName}
          avatarUrl={avatarUrl}
          size="large"
        />

        <div className="watch-creator-copy">
          <strong>{displayName}</strong>

          <span>
            {subscription
              ? `${subscription.subscriber_count.toLocaleString()} subscribers`
              : isLoading
                ? "Loading subscribers..."
                : "Subscriber count unavailable"}
          </span>

          {bio?.trim() && <p className="watch-creator-bio">{bio}</p>}
        </div>
      </Link>

      {!isOwnChannel && (
        <button
          type="button"
          className={`watch-subscribe-button ${
            isSubscribed ? "subscribed" : ""
          }`}
          onClick={handleSubscription}
          disabled={isLoading || isError || toggleSubscription.isPending}
        >
          {toggleSubscription.isPending
            ? "Please wait..."
            : isLoading
              ? "Loading..."
              : isSubscribed
                ? "Subscribed"
                : "Subscribe"}
        </button>
      )}
    </div>
  );
}
