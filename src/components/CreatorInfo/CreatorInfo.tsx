import { UserRound } from "lucide-react";

import "./CreatorInfo.css";

export default function CreatorInfo() {
  return (
    <div className="watch-creator">
      <div className="watch-creator-identity">
        <div className="watch-creator-avatar">
          <UserRound size={23} />
        </div>

        <div className="watch-creator-copy">
          <strong>Community creator</strong>
          <span>Creator information coming soon</span>
        </div>
      </div>

      <button
        type="button"
        className="watch-subscribe-button"
        disabled
        title="Subscriptions will be available in a future update"
      >
        Subscribe
      </button>
    </div>
  );
}
