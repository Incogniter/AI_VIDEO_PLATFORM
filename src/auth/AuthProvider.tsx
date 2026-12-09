import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useRef,
  useState,
  type ReactNode,
} from "react";

import type { User } from "@supabase/supabase-js";

import { isSupabaseConfigured, supabase } from "./supabase";
import { APP_ROUTES } from "../constants/app";
import { getCurrentBackendUser, type BackendUser } from "../api/auth";

type AuthContextValue = {
  user: User | null;
  backendUser: BackendUser | null;

  isAuthLoading: boolean;
  isAuthorizationLoading: boolean;
  isSupabaseConfigured: boolean;

  refreshAuthorization: () => Promise<void>;

  signInWithGoogle: () => Promise<void>;
  sendMagicLink: (email: string, requestId: string) => Promise<void>;
  sendPhoneOtp: (phone: string) => Promise<void>;
  verifyPhoneOtp: (phone: string, token: string) => Promise<void>;
  updateDisplayName: (displayName: string) => Promise<void>;
  signOut: () => Promise<void>;
};

const AuthContext = createContext<AuthContextValue | null>(null);

function requireSupabase() {
  if (!supabase) {
    throw new Error("Auth is not configured.");
  }

  return supabase;
}

export function AuthProvider({ children }: { children: ReactNode }) {
  const [user, setUser] = useState<User | null>(null);
  const [backendUser, setBackendUser] = useState<BackendUser | null>(null);

  const [isAuthLoading, setIsAuthLoading] = useState(true);
  const [isAuthorizationLoading, setIsAuthorizationLoading] = useState(false);

  const authorizationRequestVersion = useRef(0);

  const loadAuthorization = useCallback(async (userId: string) => {
    const requestVersion = ++authorizationRequestVersion.current;

    setIsAuthorizationLoading(true);
    setBackendUser(null);

    try {
      const result = await getCurrentBackendUser();

      if (requestVersion !== authorizationRequestVersion.current) {
        return;
      }

      if (result.id !== userId) {
        setBackendUser(null);
        return;
      }

      setBackendUser(result);
    } catch (error) {
      if (requestVersion === authorizationRequestVersion.current) {
        console.error("Failed to load backend authorization:", error);
        setBackendUser(null);
      }
    } finally {
      if (requestVersion === authorizationRequestVersion.current) {
        setIsAuthorizationLoading(false);
      }
    }
  }, []);

  // Allow components to manually refresh backend permissions.
  const refreshAuthorization = useCallback(async () => {
    if (!user) {
      authorizationRequestVersion.current += 1;
      setBackendUser(null);
      setIsAuthorizationLoading(false);
      return;
    }

    await loadAuthorization(user.id);
  }, [user, loadAuthorization]);

  useEffect(() => {
    if (!supabase) {
      setIsAuthLoading(false);
      setIsAuthorizationLoading(false);
      return;
    }

    let active = true;

    const {
      data: { subscription },
    } = supabase.auth.onAuthStateChange((event, session) => {
      const nextUser = session?.user ?? null;

      // Token refresh does not change the user's identity or permissions.
      // Do not make another backend /me request.
      if (event === "TOKEN_REFRESHED") {
        setUser(nextUser);
        setIsAuthLoading(false);
        return;
      }

      authorizationRequestVersion.current += 1;

      setUser(nextUser);
      setBackendUser(null);
      setIsAuthLoading(false);

      if (nextUser) {
        void loadAuthorization(nextUser.id);
      } else {
        setIsAuthorizationLoading(false);
      }
    });

    const versionAtSessionLookup = authorizationRequestVersion.current;

    void supabase.auth
      .getSession()
      .then(({ data, error }) => {
        if (!active) return;

        if (
          !error &&
          authorizationRequestVersion.current === versionAtSessionLookup
        ) {
          const sessionUser = data.session?.user ?? null;

          setUser(sessionUser);

          if (sessionUser) {
            void loadAuthorization(sessionUser.id);
          } else {
            setBackendUser(null);
            setIsAuthorizationLoading(false);
          }
        }

        setIsAuthLoading(false);
      })
      .catch(() => {
        if (active) {
          setIsAuthLoading(false);
        }
      });

    return () => {
      active = false;
      authorizationRequestVersion.current += 1;
      subscription.unsubscribe();
    };
  }, [loadAuthorization]);

  async function signInWithGoogle() {
    const { error } = await requireSupabase().auth.signInWithOAuth({
      provider: "google",
      options: {
        redirectTo: window.location.origin,
      },
    });

    if (error) throw error;
  }

  async function sendMagicLink(email: string, requestId: string) {
    const redirectUrl = new URL(
      APP_ROUTES.mobileVerify,
      window.location.origin,
    );

    redirectUrl.searchParams.set("deviceLoginRequestId", requestId);

    const result = await requireSupabase().auth.signInWithOtp({
      email,
      options: {
        emailRedirectTo: redirectUrl.toString(),
        shouldCreateUser: true,
      },
    });

    if (result.error) throw result.error;
  }

  async function sendPhoneOtp(phone: string) {
    const result = await requireSupabase().auth.signInWithOtp({
      phone,
      options: {
        shouldCreateUser: true,
      },
    });

    if (result.error) throw result.error;
  }

  async function verifyPhoneOtp(phone: string, token: string) {
    const result = await requireSupabase().auth.verifyOtp({
      phone,
      token,
      type: "sms",
    });

    if (result.error) throw result.error;

    setUser(result.data.user);

    if (result.data.user) {
      void loadAuthorization(result.data.user.id);
    }
  }

  async function updateDisplayName(displayName: string) {
    const { data, error } = await requireSupabase().auth.updateUser({
      data: {
        display_name: displayName.trim(),
      },
    });

    if (error) throw error;

    setUser(data.user);
  }

  async function signOut() {
    const { error } = await requireSupabase().auth.signOut();

    if (error) throw error;

    authorizationRequestVersion.current += 1;

    setUser(null);
    setBackendUser(null);
    setIsAuthorizationLoading(false);
  }

  return (
    <AuthContext.Provider
      value={{
        user,
        backendUser,

        isAuthLoading,
        isAuthorizationLoading,
        isSupabaseConfigured,

        refreshAuthorization,

        signInWithGoogle,
        sendMagicLink,
        sendPhoneOtp,
        verifyPhoneOtp,
        updateDisplayName,
        signOut,
      }}
    >
      {children}
    </AuthContext.Provider>
  );
}

export function useAuth() {
  const context = useContext(AuthContext);

  if (!context) {
    throw new Error("useAuth must be used within AuthProvider.");
  }

  return context;
}
