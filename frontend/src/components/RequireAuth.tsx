import type { ReactNode } from "react";
import { Navigate } from "react-router-dom";
import { useAuth } from "../api/hooks";

/** Gates every route except /login and /signup behind a real session. */
export function RequireAuth({ children }: { children: ReactNode }) {
  const { data: user, isLoading } = useAuth();

  if (isLoading) {
    return (
      <div className="flex h-screen w-full items-center justify-center font-display text-[12px] tracking-wide text-arena-faint">
        Loading…
      </div>
    );
  }
  if (!user) return <Navigate to="/login" replace />;
  return <>{children}</>;
}
