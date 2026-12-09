import type { ReactNode } from "react";
import { Navigate } from "react-router-dom";

import { useAuth } from "./AuthProvider";
import PageSkeleton from "../components/PageSkeleton/PageSkeleton";

import type { Permission } from "../api/auth";

type Props = {
  permissions: Permission[];
  children: ReactNode;
};

export default function RequirePermission({ permissions, children }: Props) {
  const { user, backendUser, isAuthLoading, isAuthorizationLoading } =
    useAuth();

  if (isAuthLoading || isAuthorizationLoading) {
    return <PageSkeleton />;
  }

  if (!user) {
    return <Navigate to="/" replace />;
  }

  const grantedPermissions = backendUser?.permissions ?? [];

  const authorized = permissions.every((permission) =>
    grantedPermissions.includes(permission),
  );

  if (!authorized) {
    return <Navigate to="/" replace />;
  }

  return children;
}
