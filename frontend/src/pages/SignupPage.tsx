import { useState } from "react";
import { Navigate, Link, useNavigate } from "react-router-dom";
import { useAuth, useSignup } from "../api/hooks";
import { ErrorNote, Panel } from "../components/ui";

const labelCls = "font-display text-[10px] tracking-[1.5px] text-arena-faint";
const inputCls =
  "w-full rounded-lg border border-arena-border2 bg-arena-panel px-3 py-2 text-[13px] text-arena-text outline-none focus:border-arena-gold/50";

const PAGE_BACKGROUND = {
  background:
    "radial-gradient(125% 120% at 50% -10%,#211810 0%,#140e09 52%,#0a0705 100%)",
};

export default function SignupPage() {
  const { data: user, isLoading } = useAuth();
  const navigate = useNavigate();
  const signup = useSignup();
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [displayName, setDisplayName] = useState("");

  if (!isLoading && user) return <Navigate to="/" replace />;

  const submit = () => {
    signup.mutate(
      { email, password, displayName: displayName.trim() || undefined },
      { onSuccess: () => navigate("/", { replace: true }) }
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
            ARENA<span className="text-arena-gold">MIND</span>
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
              autoFocus
              value={email}
              onChange={(e) => setEmail(e.target.value)}
              className={inputCls}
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
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              className={inputCls}
            />
          </label>
          <label className="flex flex-col gap-[6px]">
            <span className={labelCls}>
              Character name
              <span className="ml-2 font-normal tracking-normal text-arena-faint/70">
                optional — shows your win/loss record in Comps
              </span>
            </span>
            <input
              value={displayName}
              onChange={(e) => setDisplayName(e.target.value)}
              className={inputCls}
            />
          </label>

          {signup.error && <ErrorNote error={signup.error} />}

          <button
            type="submit"
            disabled={!email || password.length < 8 || signup.isPending}
            className="mt-2 rounded-md bg-arena-gold px-3 py-[9px] text-[13px] font-bold text-[#1c1206] disabled:opacity-50"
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
