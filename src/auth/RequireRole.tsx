import type { ReactNode } from 'react'
import { Navigate } from 'react-router-dom'

import { useAuth } from './AuthProvider'
import PageSkeleton from '../components/PageSkeleton/PageSkeleton'

import type { UserRole } from '../api/auth'

type Props = {
  roles: UserRole[]
  children: ReactNode
}

export default function RequireRole({ roles, children }: Props) {
  const {
    user,
    backendUser,
    isAuthLoading,
    isAuthorizationLoading,
  } = useAuth()

  if (isAuthLoading || isAuthorizationLoading) {
    return <PageSkeleton />
  }

  if (!user) {
    return <Navigate to="/" replace />
  }

  if (!backendUser || !roles.includes(backendUser.user_roles)) {
    return <Navigate to="/" replace />
  }

  return children
}