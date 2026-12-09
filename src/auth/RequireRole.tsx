import type { ReactNode } from "react";
import { Navigate } from "react-router-dom";

import { useAuth } from "./AuthProvider";
import PageSkeleton from "../components/PageSkeleton/PageSkeleton";

import type { UserRole } from "../api/auth";

type Props = {
  roles: UserRole[];
  children: ReactNode;
};

export default function RequireRole({ roles, children }: Props) {
  const {
    user,
    backendUser,
    isAuthLoading,
    isAuthorizationLoading,
    authorizationError,
    refreshAuthorization,
  } = useAuth();

  if (isAuthLoading || isAuthorizationLoading) {
    return <PageSkeleton />;
  }

  if (!user) {
    return <Navigate to="/" replace />;
  }

  // Authorization could not be verified.
  // Do not redirect the user just because the API temporarily failed.
  if (authorizationError || !backendUser) {
    return (
      <div
        style={{
          minHeight: "60vh",
          display: "flex",
          flexDirection: "column",
          alignItems: "center",
          justifyContent: "center",
          gap: "12px",
          padding: "24px",
          textAlign: "center",
        }}
      >
        <h2>Unable to verify permissions</h2>

        <p>We couldn't verify your account permissions. Please try again.</p>

        <button
          type="button"
          onClick={() => void refreshAuthorization()}
          style={{
            padding: "10px 20px",
            cursor: "pointer",
          }}
        >
          Retry
        </button>
      </div>
    );
  }

  // Redirect only when we successfully know the user's role.
  if (!roles.includes(backendUser.user_roles)) {
    return <Navigate to="/" replace />;
  }

  return children;
}
