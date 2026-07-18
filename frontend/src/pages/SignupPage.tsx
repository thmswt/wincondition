import { useState } from "react";
import { Navigate, Link, useNavigate, useSearchParams } from "react-router-dom";
import { useAuth, useSignup } from "../api/hooks";
import { ErrorNote, Panel } from "../components/ui";

const labelCls = "font-display text-[10px] tracking-[1.5px] text-arena-faint";
const inputCls =
  "w-full rounded-lg border border-arena-border2 bg-arena-panel px-3 py-2 text-[13px] text-arena-text outline-none focus:border-arena-gold/50";

const PAGE_BACKGROUND = { background: "var(--arena-shell-gradient)" };

export default function SignupPage() {
  const { data: user, isLoading } = useAuth();
  const navigate = useNavigate();
  const signup = useSignup();
  const [searchParams] = useSearchParams();
  // Registration is invite-only - this page is only reachable via a link an
  // admin generated (Admin.tsx's INVITES panel), which always carries both.
  const inviteToken = searchParams.get("invite");
  const invitedEmail = searchParams.get("email") ?? "";
  const [email, setEmail] = useState(invitedEmail);
  const [password, setPassword] = useState("");

  if (!isLoading && user) return <Navigate to="/app" replace />;

  if (!inviteToken) {
    return (
      <div
        className="flex h-screen w-full items-center justify-center text-arena-text"
        style={PAGE_BACKGROUND}
      >
        <Panel className="w-[380px] p-6 text-center">
          <div className="text-[15px] font-bold">Invite required</div>
          <div className="mt-2 text-[13px] leading-[1.5] text-arena-muted">
            This app is invite-only right now. Ask an admin for a signup
            link, or{" "}
            <Link to="/login" className="text-arena-gold hover:underline">
              log in
            </Link>{" "}
            if you already have an account.
          </div>
        </Panel>
      </div>
    );
  }

  const submit = () => {
    signup.mutate(
      { email, password, inviteToken },
      { onSuccess: () => navigate("/app", { replace: true }) }
    );
  };

  return (
    <div
      className="flex h-screen w-full items-center justify-center text-arena-text"
      style={PAGE_BACKGROUND}
    >
      <Panel className="w-[380px] p-6">
        <div className="mb-5 text-center">
          <div className="text-[18px] font-extrabold tracking-[0.5px]">
            WIN<span className="text-arena-gold">CONDITION</span>
          </div>
          <div className="mt-1 text-[13px] text-arena-muted">Create an account</div>
        </div>

        <form
          className="flex flex-col gap-3"
          onSubmit={(e) => {
            e.preventDefault();
            submit();
          }}
        >
          <label className="flex flex-col gap-[6px]">
            <span className={labelCls}>Email</span>
            <input
              type="email"
              autoFocus={!invitedEmail}
              value={email}
              readOnly={!!invitedEmail}
              onChange={(e) => setEmail(e.target.value)}
              className={`${inputCls} ${invitedEmail ? "opacity-70" : ""}`}
            />
          </label>
          <label className="flex flex-col gap-[6px]">
            <span className={labelCls}>
              Password
              <span className="ml-2 font-normal tracking-normal text-arena-faint/70">
                8+ characters
              </span>
            </span>
            <input
              type="password"
              autoFocus={!!invitedEmail}
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              className={inputCls}
            />
          </label>
          {signup.error && <ErrorNote error={signup.error} />}

          <button
            type="submit"
            disabled={!email || password.length < 8 || signup.isPending}
            className="mt-2 rounded-md bg-arena-gold px-3 py-[9px] text-[13px] font-bold text-[#000000] disabled:opacity-50"
          >
            {signup.isPending ? "Creating account…" : "Sign up"}
          </button>
        </form>

        <div className="mt-4 text-center text-[12px] text-arena-faint">
          Already have an account?{" "}
          <Link to="/login" className="text-arena-gold hover:underline">
            Log in
          </Link>
        </div>
      </Panel>
    </div>
  );
}
