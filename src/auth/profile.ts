import type { User } from "@supabase/supabase-js";
import { GUEST_NAME } from "../constants/app";
import { supabase } from "../auth/supabase";

export function getDisplayName(user: User | null) {
  if (!user) return GUEST_NAME;

  const metadata = user.user_metadata ?? {};

  const displayName =
    metadata.display_name || metadata.full_name || metadata.name;

  if (typeof displayName === "string" && displayName.trim()) {
    return displayName.trim();
  }

  return user.email?.split("@")[0] || GUEST_NAME;
}

export function getAvatarUrl(user: User | null) {
  if (!user) return null;

  const metadata = user.user_metadata ?? {};

  const avatar = metadata.avatar_url || metadata.picture || metadata.avatar;

  return typeof avatar === "string" && avatar.trim() ? avatar : null;
}

export function getAvatarInitials(name: string) {
  const words = name.trim().split(/\s+/).filter(Boolean);

  if (!words.length) return "G";

  return words
    .slice(0, 2)
    .map((word) => word[0].toUpperCase())
    .join("");
}

export type UserProfile = {
  id: string;
  display_name: string | null;
  bio: string;
  avatar_url: string | null;
  created_at: string;
  updated_at: string;
};

const PROFILE_TABLE = "profiles";
const AVATAR_BUCKET = "profile-avatars";
const MAX_AVATAR_SIZE = 5 * 1024 * 1024;

const ALLOWED_TYPES = ["image/jpeg", "image/png", "image/webp"];

function getSupabase() {
  if (!supabase) {
    throw new Error("Supabase is not configured.");
  }

  return supabase;
}

export async function getProfile(userId: string): Promise<UserProfile | null> {
  const client = getSupabase();

  const { data, error } = await client
    .from(PROFILE_TABLE)
    .select("*")
    .eq("id", userId)
    .maybeSingle();

  if (error) throw error;

  return data as UserProfile | null;
}

export async function saveProfile(data: {
  id: string;
  display_name: string;
  bio: string;
}) {
  const client = getSupabase();

  const { data: result, error } = await client
    .from(PROFILE_TABLE)
    .upsert(
      {
        id: data.id,
        display_name: data.display_name.trim(),
        bio: data.bio.trim(),
      },
      {
        onConflict: "id",
      },
    )
    .select()
    .single();

  if (error) throw error;

  return result as UserProfile;
}

export async function uploadProfileAvatar(
  userId: string,
  file: File,
): Promise<string> {
  const client = getSupabase();

  if (!ALLOWED_TYPES.includes(file.type)) {
    throw new Error("Use a JPG, PNG or WebP image.");
  }

  if (file.size > MAX_AVATAR_SIZE) {
    throw new Error("Avatar image must be 5 MB or smaller.");
  }

  const extension =
    file.type === "image/jpeg" ? "jpg" : file.type.split("/")[1];

  const filePath = `${userId}/avatar-${Date.now()}.${extension}`;

  const { error: uploadError } = await client.storage
    .from(AVATAR_BUCKET)
    .upload(filePath, file, {
      cacheControl: "3600",
      contentType: file.type,
      upsert: false,
    });

  if (uploadError) throw uploadError;

  const { data } = client.storage.from(AVATAR_BUCKET).getPublicUrl(filePath);

  return data.publicUrl;
}

export async function deleteProfileAvatar(avatarUrl: string, userId: string) {
  const client = getSupabase();

  const marker = `/storage/v1/object/public/${AVATAR_BUCKET}/`;

  const index = avatarUrl.indexOf(marker);

  if (index === -1) return;

  const filePath = decodeURIComponent(avatarUrl.slice(index + marker.length));

  if (!filePath.startsWith(`${userId}/`)) {
    throw new Error("Invalid avatar ownership.");
  }

  const { error } = await client.storage.from(AVATAR_BUCKET).remove([filePath]);

  if (error) throw error;
}