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
  authorizationError: string | null;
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
  const [authorizationError, setAuthorizationError] = useState<string | null>(
    null,
  );

  const authorizationRequestVersion = useRef(0);
  const backendUserRef = useRef<BackendUser | null>(null);
  const userRef = useRef<User | null>(null);

  const updateBackendUser = useCallback((value: BackendUser | null) => {
    backendUserRef.current = value;
    setBackendUser(value);
  }, []);

  const updateUser = useCallback((value: User | null) => {
    userRef.current = value;
    setUser(value);
  }, []);

  const loadAuthorization = useCallback(
    async (userId: string) => {
      const requestVersion = ++authorizationRequestVersion.current;

      // Keep existing authorization when refreshing the same user's data.
      // Clear it only when the authenticated identity has changed.
      if (backendUserRef.current?.id !== userId) {
        updateBackendUser(null);
      }

      setAuthorizationError(null);
      setIsAuthorizationLoading(true);

      try {
        const result = await getCurrentBackendUser();

        if (requestVersion !== authorizationRequestVersion.current) {
          return;
        }

        if (result.id !== userId) {
          updateBackendUser(null);
          setAuthorizationError(
            "The authenticated user does not match the backend user.",
          );
          return;
        }

        updateBackendUser(result);
      } catch (error) {
        if (requestVersion === authorizationRequestVersion.current) {
          console.error("Failed to load backend authorization:", error);

          // Do not discard previously validated authorization for this user.
          if (backendUserRef.current?.id !== userId) {
            updateBackendUser(null);
          }

          setAuthorizationError(
            "Unable to verify your account permissions. Please try again.",
          );
        }
      } finally {
        if (requestVersion === authorizationRequestVersion.current) {
          setIsAuthorizationLoading(false);
        }
      }
    },
    [updateBackendUser],
  );

  const refreshAuthorization = useCallback(async () => {
    const currentUser = userRef.current;

    if (!currentUser) {
      authorizationRequestVersion.current += 1;

      updateBackendUser(null);
      setAuthorizationError(null);
      setIsAuthorizationLoading(false);

      return;
    }

    await loadAuthorization(currentUser.id);
  }, [loadAuthorization, updateBackendUser]);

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
      const previousUser = userRef.current;

      // Token refresh does not change identity or permissions.
      if (event === "TOKEN_REFRESHED") {
        updateUser(nextUser);
        setIsAuthLoading(false);
        return;
      }

      // Signed out: invalidate pending authorization requests and clear state.
      if (!nextUser) {
        authorizationRequestVersion.current += 1;

        updateUser(null);
        updateBackendUser(null);

        setAuthorizationError(null);
        setIsAuthLoading(false);
        setIsAuthorizationLoading(false);

        return;
      }

      const identityChanged = previousUser?.id !== nextUser.id;

      updateUser(nextUser);
      setIsAuthLoading(false);

      if (identityChanged) {
        authorizationRequestVersion.current += 1;

        updateBackendUser(null);
        setAuthorizationError(null);

        void loadAuthorization(nextUser.id);
        return;
      }

      // Same user: don't repeatedly fetch authorization if already loaded.
      if (backendUserRef.current?.id === nextUser.id) {
        return;
      }

      // Retry authorization only when it hasn't been successfully loaded.
      if (!isAuthorizationLoading) {
        void loadAuthorization(nextUser.id);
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

          updateUser(sessionUser);

          if (!sessionUser) {
            updateBackendUser(null);
            setAuthorizationError(null);
            setIsAuthorizationLoading(false);
          } else if (backendUserRef.current?.id !== sessionUser.id) {
            void loadAuthorization(sessionUser.id);
          }
        }

        setIsAuthLoading(false);
      })
      .catch((error) => {
        if (active) {
          console.error("Failed to restore auth session:", error);
          setIsAuthLoading(false);
        }
      });

    return () => {
      active = false;

      authorizationRequestVersion.current += 1;
      subscription.unsubscribe();
    };
  }, [loadAuthorization, updateBackendUser, updateUser]);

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

    updateUser(result.data.user);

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

    updateUser(data.user);
  }

  async function signOut() {
    const { error } = await requireSupabase().auth.signOut();

    if (error) throw error;

    authorizationRequestVersion.current += 1;

    updateUser(null);
    updateBackendUser(null);

    setAuthorizationError(null);
    setIsAuthorizationLoading(false);
  }

  return (
    <AuthContext.Provider
      value={{
        user,
        backendUser,

        isAuthLoading,
        isAuthorizationLoading,
        authorizationError,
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
