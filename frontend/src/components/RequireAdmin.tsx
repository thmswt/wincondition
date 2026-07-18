import type { ReactNode } from "react";
import { Navigate } from "react-router-dom";
import { useAuth } from "../api/hooks";

/** Gates /admin behind role==="admin" - nested inside RequireAuth's route,
 * so the "logged in at all" check is already handled there; this only adds
 * the role check on top (redirecting a non-admin to /app, the authenticated
 * home - not "/", which is the public landing page and would just bounce
 * them again via its own already-authenticated redirect). */
export function RequireAdmin({ children }: { children: ReactNode }) {
  const { data: user, isLoading } = useAuth();

  if (isLoading) {
    return (
      <div className="flex h-screen w-full items-center justify-center font-display text-[12px] tracking-wide text-arena-faint">
        Loading…
      </div>
    );
  }
  if (!user) return <Navigate to="/login" replace />;
  if (user.role !== "admin") return <Navigate to="/app" replace />;
  return <>{children}</>;
}
