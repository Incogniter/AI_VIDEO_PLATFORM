import { createClient } from '@supabase/supabase-js'

export const SUPABASE_URL = import.meta.env.VITE_SUPABASE_URL?.trim() ?? ''
export const SUPABASE_STORAGE_URL =
  import.meta.env.VITE_SUPABASE_STORAGE_URL?.trim() ||
  (SUPABASE_URL
    ? SUPABASE_URL.replace(".supabase.co", ".storage.supabase.co")
    : "");

export const SUPABASE_PUBLISHABLE_KEY = import.meta.env.VITE_SUPABASE_PUBLISHABLE_KEY?.trim() ?? ''

export const isSupabaseConfigured = Boolean(SUPABASE_URL && SUPABASE_PUBLISHABLE_KEY)
console.log("[TUS] Environment check:", {
  storageUrlConfigured: Boolean(SUPABASE_STORAGE_URL),
  publishableKeyConfigured: Boolean(SUPABASE_PUBLISHABLE_KEY),
});
export const supabase = isSupabaseConfigured
  ? createClient(SUPABASE_URL, SUPABASE_PUBLISHABLE_KEY, {
      auth: {
        autoRefreshToken: true,
        detectSessionInUrl: true,
        persistSession: true,
      },
    })
  : null
