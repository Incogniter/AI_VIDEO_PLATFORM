import { useEffect, useState } from "react";
import type { User } from "@supabase/supabase-js";

import { getAvatarInitials, getAvatarUrl } from "../../auth/profile";

import "./UserAvatar.css";

type Props = {
  user: User | null;
  name: string;
  avatarUrl?: string | null;
  className?: string;
  size?: "small" | "large" | "medium";
};

export default function UserAvatar({
  user,
  name,
  avatarUrl,
  className = "",
  size = "small",
}: Props) {
  const [imageFailed, setImageFailed] = useState(false);

  const imageUrl = avatarUrl || getAvatarUrl(user);

  useEffect(() => {
    setImageFailed(false);
  }, [imageUrl]);

  return (
    <span
      className={`avatar user-avatar user-avatar-${size} ${className}`}
      aria-label={`${name} profile picture`}
    >
      {imageUrl && !imageFailed ? (
        <img
          src={imageUrl}
          alt=""
          referrerPolicy="no-referrer"
          onError={() => setImageFailed(true)}
        />
      ) : (
        getAvatarInitials(name)
      )}
    </span>
  );
}
