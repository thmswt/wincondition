import { useEffect, useState } from "react";
import { actions, useConfig } from "../lib/ipc";

/** Full-page gate shown whenever no API key is configured yet (App.tsx).
 * Logs in with the same email/password as the web app — no registration
 * here, an account is created on the web app first. Includes its own
 * Backend URL field since Settings (where that's normally edited) is
 * itself gated behind login. */
export default function Login() {
  const [config, updateConfig] = useConfig();
  const [backendUrl, setBackendUrl] = useState("");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (config) setBackendUrl(config.backendUrl);
  }, [config]);

  if (!config) return null; // App.tsx already gates on config being loaded

  const handleLogin = async () => {
    // Guards a race, not the normal path: App.tsx unmounts this page the
    // instant apiKey is set (config:changed push), but a key already being
    // present here (e.g. a second click that landed just before that
    // happened) means we're already logged in - minting yet another
    // "WinCondition Desktop Client" key would just be a redundant one
    // sitting unused in the web app's API Keys list forever.
    if (config.apiKey) return;

    setBusy(true);
    setError(null);
    try {
      const trimmedUrl = backendUrl.trim();
      if (trimmedUrl !== config?.backendUrl) {
        await updateConfig({ backendUrl: trimmedUrl });
      }
      const key = await actions.loginWithPassword(email.trim(), password);
      await updateConfig({ apiKey: key });
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    } finally {
      setBusy(false);
    }
  };

  return (
    <div
      className="flex h-screen items-center justify-center overflow-hidden text-arena-text"
      style={{ background: "var(--arena-shell-gradient)", WebkitAppRegion: "drag" }}
    >
      <div
        className="w-[340px] rounded-xl border border-arena-border bg-arena-panel p-6"
        style={{ WebkitAppRegion: "no-drag" }}
      >
        <div className="mb-6 flex items-center gap-[10px]">
          <div
            className="flex h-8 w-8 items-center justify-center rounded-lg text-[17px] font-extrabold text-[#000000]"
            style={{
              background: "linear-gradient(135deg,#fca311,#8a5909)",
              boxShadow: "0 0 18px rgba(252,163,17,0.35)",
            }}
          >
            W
          </div>
          <div>
            <div className="text-[15px] font-extrabold tracking-[0.5px]">
              WIN<span className="text-arena-gold">CONDITION</span>
            </div>
            <div className="font-display text-[10px] tracking-[2px] text-arena-faint">
              WATCHER
            </div>
          </div>
        </div>

        <form
          onSubmit={(e) => {
            e.preventDefault();
            if (!busy && email.trim() && password) void handleLogin();
          }}
          className="flex flex-col gap-3"
        >
          <div>
            <div className="mb-[6px] text-[11.5px] font-semibold text-arena-dim">Email</div>
            <input
              type="email"
              value={email}
              onChange={(e) => setEmail(e.target.value)}
              autoComplete="username"
              autoFocus
              className="w-full rounded-lg border border-arena-border2 bg-arena-black px-3 py-[9px] font-display text-[13px] text-arena-text focus:outline-none focus:ring-1 focus:ring-arena-gold/40"
            />
          </div>
          <div>
            <div className="mb-[6px] text-[11.5px] font-semibold text-arena-dim">Password</div>
            <input
              type="password"
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              autoComplete="current-password"
              className="w-full rounded-lg border border-arena-border2 bg-arena-black px-3 py-[9px] font-display text-[13px] text-arena-text focus:outline-none focus:ring-1 focus:ring-arena-gold/40"
            />
          </div>

          <button
            type="submit"
            disabled={busy || !email.trim() || !password}
            className="mt-1 rounded-lg bg-arena-gold px-3 py-[10px] text-[13px] font-bold text-[#000000] disabled:opacity-50"
          >
            {busy ? "Logging in…" : "Log in"}
          </button>

          {error && <div className="text-[11.5px] text-arena-bad">{error}</div>}

          <details className="mt-1 text-[11px] text-arena-faint">
            <summary className="cursor-pointer select-none hover:text-arena-dim">
              Backend URL
            </summary>
            <input
              value={backendUrl}
              onChange={(e) => setBackendUrl(e.target.value)}
              placeholder="http://localhost:8000"
              className="mt-2 w-full rounded-lg border border-arena-border2 bg-arena-black px-3 py-[7px] font-display text-[12px] text-arena-text placeholder:text-arena-faint focus:outline-none focus:ring-1 focus:ring-arena-gold/40"
            />
            <div className="mt-[6px] leading-[1.4]">
              Only change this if you're not running a local backend on the
              default port — e.g. a hosted deployment's URL.
            </div>
          </details>
        </form>
      </div>
    </div>
  );
}
