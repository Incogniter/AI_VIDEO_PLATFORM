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
};

export default function CreatorInfo({
  creatorId,
  displayName,
  avatarUrl,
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

  function handleSubscription() {
    if (!user) {
      requestAuth();
      return;
    }

    toggleSubscription.mutate(isSubscribed);
  }

  return (
    <div className="watch-creator">
      <div className="watch-creator-identity">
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
              : "Community creator"}
          </span>
        </div>
      </div>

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
