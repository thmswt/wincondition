import { useState } from "react";
import {
  useAdminUsers,
  useAuth,
  useCreateInvite,
  useInvites,
  useRevokeInvite,
  useUpdateUserActive,
  useUpdateUserRole,
} from "../api/hooks";
import type { AdminUserSummary, InviteCreated, InviteSummary, Role } from "../api/types";
import { ErrorNote, PageHeader, Panel } from "../components/ui";

export default function Admin() {
  return (
    <div className="h-screen overflow-auto px-8 py-6">
      <PageHeader
        title="Admin"
        subtitle="Invite new users and manage existing accounts."
      />
      <Panel className="max-w-[720px] p-5">
        <div className="mb-3 font-display text-[10px] tracking-[1.5px] text-arena-gold">
          INVITES
        </div>
        <InvitesPanel />
      </Panel>

      <Panel className="mt-5 max-w-[720px] p-5">
        <div className="mb-3 font-display text-[10px] tracking-[1.5px] text-arena-gold">
          USERS
        </div>
        <UsersPanel />
      </Panel>
    </div>
  );
}

function signupUrl(invite: { token: string; email: string }): string {
  return `${window.location.origin}/signup?invite=${encodeURIComponent(
    invite.token
  )}&email=${encodeURIComponent(invite.email)}`;
}

function InvitesPanel() {
  const { data: invites } = useInvites();
  const create = useCreateInvite();
  const revoke = useRevokeInvite();
  const [email, setEmail] = useState("");
  const [justCreated, setJustCreated] = useState<InviteCreated | null>(null);

  const handleCreate = () => {
    const trimmed = email.trim();
    if (!trimmed) return;
    create.mutate(trimmed, {
      onSuccess: (invite) => {
        setJustCreated(invite);
        setEmail("");
      },
    });
  };

  return (
    <div>
      {justCreated && (
        <div className="mb-3 rounded-lg border border-arena-gold/40 bg-arena-gold/10 p-3">
          <div className="mb-1 text-[12px] font-bold text-arena-gold">
            Copy this link now — it won't be shown again.
          </div>
          <div className="flex items-center gap-2">
            <code className="min-w-0 flex-1 truncate rounded bg-arena-black px-2 py-1 font-display text-[12px] text-arena-text">
              {signupUrl(justCreated)}
            </code>
            <button
              onClick={() => navigator.clipboard.writeText(signupUrl(justCreated))}
              className="flex-shrink-0 rounded-md border border-arena-border2 px-[9px] py-[3px] text-[11px] text-arena-muted hover:text-arena-dim"
            >
              Copy
            </button>
            <button
              onClick={() => setJustCreated(null)}
              className="flex-shrink-0 rounded-md border border-arena-border2 px-[9px] py-[3px] text-[11px] text-arena-muted hover:text-arena-dim"
            >
              Done
            </button>
          </div>
        </div>
      )}

      <div className="flex items-center gap-2">
        <input
          value={email}
          onChange={(e) => setEmail(e.target.value)}
          placeholder="invitee@example.com"
          className="min-w-0 flex-1 rounded-lg border border-arena-border2 bg-arena-black px-3 py-[7px] font-display text-[12px] text-arena-text placeholder:text-arena-faint focus:outline-none focus:ring-1 focus:ring-arena-gold/40"
        />
        <button
          onClick={handleCreate}
          disabled={create.isPending || !email.trim()}
          className="flex-shrink-0 rounded-md bg-arena-gold px-3 py-[7px] text-[12px] font-bold text-[#000000] disabled:opacity-50"
        >
          {create.isPending ? "Creating…" : "Create invite"}
        </button>
      </div>
      {create.error && <ErrorNote error={create.error} />}

      <div className="mt-3">
        {invites && invites.length === 0 && (
          <div className="py-2 text-[13px] text-arena-muted">No invites yet.</div>
        )}
        {invites?.map((inv) => (
          <InviteRow
            key={inv.id}
            invite={inv}
            onRevoke={() => revoke.mutate(inv.id)}
            busy={revoke.isPending}
          />
        ))}
      </div>
    </div>
  );
}

const STATUS_COLOR: Record<InviteSummary["status"], string> = {
  pending: "text-arena-dim",
  redeemed: "text-arena-good",
  expired: "text-arena-faint",
  revoked: "text-arena-faint",
};

function InviteRow({
  invite,
  onRevoke,
  busy,
}: {
  invite: InviteSummary;
  onRevoke: () => void;
  busy: boolean;
}) {
  return (
    <div
      className={`border-t border-arena-rowline py-[10px] text-[13px] ${
        invite.status !== "pending" ? "opacity-70" : ""
      }`}
    >
      <div className="flex items-center justify-between gap-3">
        <div className="min-w-0">
          <div className="truncate font-display text-arena-dim">{invite.email}</div>
          <div className="mt-[2px] text-[11px] text-arena-faint">
            created {new Date(invite.createdAt).toLocaleDateString()} · expires{" "}
            {new Date(invite.expiresAt).toLocaleDateString()}
          </div>
        </div>
        <div className="flex flex-shrink-0 items-center gap-2">
          <span
            className={`text-[11px] font-semibold capitalize ${STATUS_COLOR[invite.status]}`}
          >
            {invite.status}
          </span>
          {invite.status === "pending" && (
            <button
              onClick={onRevoke}
              disabled={busy}
              className="rounded-md border border-arena-bad/40 px-[9px] py-[3px] text-[11px] text-arena-bad hover:bg-arena-bad/10 disabled:opacity-50"
            >
              Revoke
            </button>
          )}
        </div>
      </div>
    </div>
  );
}

function UsersPanel() {
  const { data: me } = useAuth();
  const { data: users } = useAdminUsers();
  const updateRole = useUpdateUserRole();
  const updateActive = useUpdateUserActive();

  return (
    <div>
      {users && users.length === 0 && (
        <div className="py-2 text-[13px] text-arena-muted">No users yet.</div>
      )}
      {users?.map((u) => (
        <UserRow
          key={u.id}
          user={u}
          isSelf={u.id === me?.id}
          onSetRole={(role) => updateRole.mutate({ id: u.id, role })}
          onSetActive={(isActive) => updateActive.mutate({ id: u.id, isActive })}
          busy={updateRole.isPending || updateActive.isPending}
        />
      ))}
    </div>
  );
}

function UserRow({
  user,
  isSelf,
  onSetRole,
  onSetActive,
  busy,
}: {
  user: AdminUserSummary;
  isSelf: boolean;
  onSetRole: (role: Role) => void;
  onSetActive: (isActive: boolean) => void;
  busy: boolean;
}) {
  return (
    <div
      className={`border-t border-arena-rowline py-[10px] text-[13px] ${
        !user.isActive ? "opacity-50" : ""
      }`}
    >
      <div className="flex items-center justify-between gap-3">
        <div className="min-w-0">
          <div className="truncate font-display text-arena-dim">
            {user.displayName || user.email}
            {isSelf && <span className="ml-2 text-arena-faint">(you)</span>}
          </div>
          <div className="mt-[2px] text-[11px] text-arena-faint">
            {user.email} · joined {new Date(user.createdAt).toLocaleDateString()}
          </div>
        </div>
        <div className="flex flex-shrink-0 items-center gap-2">
          <select
            value={user.role}
            disabled={isSelf || busy}
            onChange={(e) => onSetRole(e.target.value as Role)}
            className="rounded-md border border-arena-border2 bg-arena-black px-2 py-[3px] text-[11px] text-arena-dim disabled:opacity-50"
          >
            <option value="member">Member</option>
            <option value="admin">Admin</option>
          </select>
          <button
            onClick={() => onSetActive(!user.isActive)}
            disabled={isSelf || busy}
            className={`rounded-md border px-[9px] py-[3px] text-[11px] disabled:opacity-50 ${
              user.isActive
                ? "border-arena-bad/40 text-arena-bad hover:bg-arena-bad/10"
                : "border-arena-good/40 text-arena-good hover:bg-arena-good/10"
            }`}
          >
            {user.isActive ? "Deactivate" : "Reactivate"}
          </button>
        </div>
      </div>
    </div>
  );
}
