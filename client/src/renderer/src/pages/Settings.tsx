import { useEffect, useState } from "react";
import { actions, useConfig, useDetectedLogDirs } from "../lib/ipc";
import { Label, Panel, PageHeader, Toggle, ThemeSegmented } from "../components/ui";
import type { Theme } from "@shared/types";

const THEME_OPTIONS: Array<{ value: Theme; label: string }> = [
  { value: "dark", label: "Dark" },
  { value: "light", label: "Light" },
  { value: "system", label: "System" },
];

type ConnectionState = {
  checking: boolean;
  result: "ok" | "unreachable" | "bad-key" | null;
  detail?: string;
};

export default function Settings() {
  const [config, updateConfig] = useConfig();
  const detected = useDetectedLogDirs();

  const [apiKey, setApiKey] = useState("");
  const [apiKeyVisible, setApiKeyVisible] = useState(false);
  const [backendUrl, setBackendUrl] = useState("");
  const [frontendUrl, setFrontendUrl] = useState("");
  const [logDir, setLogDir] = useState("");
  const [arenaAnalyticsPath, setArenaAnalyticsPath] = useState("");
  const [conn, setConn] = useState<ConnectionState>({ checking: false, result: null });

  useEffect(() => {
    if (!config) return;
    setApiKey(config.apiKey);
    setBackendUrl(config.backendUrl);
    setFrontendUrl(config.frontendUrl);
    setLogDir(config.wowLogDir);
    setArenaAnalyticsPath(config.arenaAnalyticsPath);
  }, [config]);

  if (!config) {
    return <div className="p-8 text-[13px] text-arena-faint">Loading…</div>;
  }

  const testConnection = async () => {
    setConn({ checking: true, result: null });
    const key = apiKey.trim();
    try {
      // Whatever root the user configured (bare backend origin for direct
      // local dev, or https://domain/api once behind the Caddy reverse
      // proxy in a hosted deployment) applies uniformly to every path below
      // — /health included. Special-casing /health to strip a leading
      // "/api" here (while /matches below didn't) previously sent the two
      // checks to two different roots and produced a false "unreachable"/
      // "bad key" split that had nothing to do with the actual key.
      const base = backendUrl.trim().replace(/\/+$/, "");
      const health = await fetch(`${base}/health`).catch(() => null);
      if (!health || !health.ok) {
        setConn({ checking: false, result: "unreachable" });
        return;
      }
      if (!key) {
        setConn({ checking: false, result: "ok" });
        return;
      }
      const check = await fetch(`${base}/matches?limit=1`, {
        headers: { Authorization: `Bearer ${key}` },
      });
      if (check.ok) {
        setConn({ checking: false, result: "ok" });
        return;
      }
      const body = await check.json().catch(() => null);
      setConn({
        checking: false,
        result: "bad-key",
        detail: `HTTP ${check.status}${body?.detail ? ` — ${body.detail}` : ""}`,
      });
    } catch (err) {
      setConn({
        checking: false,
        result: "unreachable",
        detail: err instanceof Error ? err.message : String(err),
      });
    }
  };

  return (
    <div className="h-full overflow-auto px-8 pb-6">
      <PageHeader title="Settings" subtitle="Configure the watcher and your account." />

      <Panel className="max-w-[680px] p-5">
        <Label>Appearance</Label>
        <div className="mt-3 flex items-center justify-between">
          <div>
            <div className="text-[12.5px] font-semibold">Theme</div>
            <div className="text-[11px] text-arena-faint">
              "System" follows your OS's light/dark setting.
            </div>
          </div>
          <ThemeSegmented
            value={config.theme}
            onChange={(theme) => updateConfig({ theme })}
            options={THEME_OPTIONS}
          />
        </div>
      </Panel>

      <Panel className="mt-5 max-w-[680px] p-5">
        <Label>API &amp; Backend</Label>
        <div className="mt-3 flex flex-col gap-3">
          <div>
            <div className="mb-[6px] text-[12.5px] font-semibold">API key</div>
            <div className="flex gap-2">
              <input
                type={apiKeyVisible ? "text" : "password"}
                value={apiKey}
                onChange={(e) => setApiKey(e.target.value)}
                onBlur={() => {
                  const trimmed = apiKey.trim();
                  setApiKey(trimmed);
                  updateConfig({ apiKey: trimmed });
                }}
                placeholder="ac_live_…"
                className="min-w-0 flex-1 rounded-lg border border-arena-border2 bg-arena-black px-3 py-[9px] font-display text-[12.5px] text-arena-text placeholder:text-arena-faint focus:outline-none focus:ring-1 focus:ring-arena-gold/40"
              />
              <button
                onClick={() => setApiKeyVisible((v) => !v)}
                className="flex-none rounded-md border border-arena-border2 bg-arena-raised px-3 text-[12px] text-arena-dim"
              >
                {apiKeyVisible ? "Hide" : "Show"}
              </button>
            </div>
            <div className="mt-[6px] text-[11px] text-arena-faint">
              Minted automatically when you logged in — paste a different one
              here (e.g. a specifically-labeled key from the web app's
              Settings → API Keys page) to swap it out.
            </div>
          </div>

          <div>
            <div className="mb-[6px] text-[12.5px] font-semibold">Backend URL</div>
            <input
              value={backendUrl}
              onChange={(e) => setBackendUrl(e.target.value)}
              onBlur={() => {
                const trimmed = backendUrl.trim();
                setBackendUrl(trimmed);
                updateConfig({ backendUrl: trimmed });
              }}
              placeholder="http://localhost:8000"
              className="w-full rounded-lg border border-arena-border2 bg-arena-black px-3 py-[9px] font-display text-[12.5px] text-arena-text placeholder:text-arena-faint focus:outline-none focus:ring-1 focus:ring-arena-gold/40"
            />
            <div className="mt-[6px] text-[11px] text-arena-faint">
              No trailing path — e.g. <code>http://localhost:8000</code> for a local
              backend, or <code>https://wincondition.example.com/api</code> once it's
              behind the hosted deployment's Caddy reverse proxy.
            </div>
          </div>

          <div>
            <div className="mb-[6px] text-[12.5px] font-semibold">Web app URL</div>
            <input
              value={frontendUrl}
              onChange={(e) => setFrontendUrl(e.target.value)}
              onBlur={() => {
                const trimmed = frontendUrl.trim();
                setFrontendUrl(trimmed);
                updateConfig({ frontendUrl: trimmed });
              }}
              placeholder="http://localhost:5173"
              className="w-full rounded-lg border border-arena-border2 bg-arena-black px-3 py-[9px] font-display text-[12.5px] text-arena-text placeholder:text-arena-faint focus:outline-none focus:ring-1 focus:ring-arena-gold/40"
            />
            <div className="mt-[6px] text-[11px] text-arena-faint">
              Only used for "Open in web app" links (Match Upload History below)
              — a different origin from Backend URL in dev (Vite's own port,
              5173), but usually the same domain (no <code>/api</code>) once
              hosted.
            </div>
          </div>

          <div className="flex items-center gap-3 border-t border-arena-rowline pt-3">
            <button
              onClick={testConnection}
              disabled={conn.checking}
              className="rounded-md border border-arena-border2 bg-arena-raised px-3 py-[7px] text-[12px] text-arena-dim disabled:opacity-50"
            >
              {conn.checking ? "Checking…" : "Test connection"}
            </button>
            {conn.result === "ok" && (
              <span className="text-[12px] text-arena-good">Connected.</span>
            )}
            {conn.result === "unreachable" && (
              <span className="text-[12px] text-arena-bad">
                Backend unreachable{conn.detail ? ` (${conn.detail})` : "."}
              </span>
            )}
            {conn.result === "bad-key" && (
              <span className="text-[12px] text-arena-bad">
                API key rejected{conn.detail ? ` (${conn.detail})` : "."}
              </span>
            )}
          </div>
        </div>
      </Panel>

      <Panel className="mt-5 max-w-[680px] p-5">
        <Label>Watcher</Label>
        <div className="mt-3 flex flex-col gap-3">
          <div>
            <div className="mb-[6px] text-[12.5px] font-semibold">Combat log folder</div>
            <div className="flex gap-2">
              <input
                value={logDir}
                onChange={(e) => setLogDir(e.target.value)}
                onBlur={() => updateConfig({ wowLogDir: logDir })}
                placeholder="C:\Program Files (x86)\World of Warcraft\_anniversary_\Logs"
                className="min-w-0 flex-1 rounded-lg border border-arena-border2 bg-arena-black px-3 py-[9px] font-display text-[12px] text-arena-text placeholder:text-arena-faint focus:outline-none focus:ring-1 focus:ring-arena-gold/40"
              />
              <button
                onClick={async () => {
                  const picked = await actions.browseForLogDir();
                  if (picked) {
                    setLogDir(picked);
                    updateConfig({ wowLogDir: picked });
                  }
                }}
                className="flex-none rounded-md border border-arena-border2 bg-arena-raised px-3 text-[12px] text-arena-dim"
              >
                Browse…
              </button>
            </div>
            {detected.length > 0 && (
              <div className="mt-2 flex flex-wrap gap-2">
                {detected.map((d) => (
                  <button
                    key={d.path}
                    onClick={() => {
                      setLogDir(d.path);
                      updateConfig({ wowLogDir: d.path });
                    }}
                    className="rounded-md border border-arena-border2 px-[9px] py-[3px] text-[11px] text-arena-muted hover:text-arena-dim"
                  >
                    Use {d.label}
                  </button>
                ))}
              </div>
            )}
          </div>

          <div className="border-t border-arena-rowline pt-3">
            <div className="mb-[6px] text-[12.5px] font-semibold">
              ArenaAnalytics SavedVariables
            </div>
            <div className="flex gap-2">
              <input
                value={arenaAnalyticsPath}
                onChange={(e) => setArenaAnalyticsPath(e.target.value)}
                onBlur={() => {
                  const trimmed = arenaAnalyticsPath.trim();
                  setArenaAnalyticsPath(trimmed);
                  updateConfig({ arenaAnalyticsPath: trimmed });
                }}
                placeholder="C:\...\WTF\Account\<ACCOUNT>"
                className="min-w-0 flex-1 rounded-lg border border-arena-border2 bg-arena-black px-3 py-[9px] font-display text-[12px] text-arena-text placeholder:text-arena-faint focus:outline-none focus:ring-1 focus:ring-arena-gold/40"
              />
              <button
                onClick={async () => {
                  const picked = await actions.browseForArenaAnalyticsFile();
                  if (picked) {
                    setArenaAnalyticsPath(picked);
                    updateConfig({ arenaAnalyticsPath: picked });
                  }
                }}
                className="flex-none rounded-md border border-arena-border2 bg-arena-raised px-3 text-[12px] text-arena-dim"
              >
                Browse…
              </button>
            </div>
            <div className="mt-[6px] text-[11px] leading-[1.4] text-arena-faint">
              Adds faction, race, rated/skirmish, MMR, and rating to matches that
              correlate against the ArenaAnalytics addon's recorded history — none
              of which are in the combat log itself. Sent alongside every match
              upload; leave blank to turn this off.
              <br />
              Enter just the account folder (as above) and the realm/character
              are filled in automatically from whichever character is
              currently your active claimed character. A full path ending in{" "}
              <code>ArenaAnalytics.lua</code> still works exactly as before,
              if you'd rather always read one specific character's file.
            </div>
          </div>

          <ToggleRow
            title="Auto-start watcher on launch"
            hint="Begin watching as soon as the app opens."
            on={config.autoStart}
            onChange={(v) => updateConfig({ autoStart: v })}
          />
          <ToggleRow
            title="Minimize to tray"
            hint="Closing the window keeps the watcher running in the background."
            on={config.minimizeToTray}
            onChange={(v) => updateConfig({ minimizeToTray: v })}
          />
          <ToggleRow
            title="Notify on upload result"
            hint="System notification on upload success or failure."
            on={config.notifyOnUpload}
            onChange={(v) => updateConfig({ notifyOnUpload: v })}
          />
        </div>
      </Panel>
    </div>
  );
}

function ToggleRow({
  title,
  hint,
  on,
  onChange,
}: {
  title: string;
  hint: string;
  on: boolean;
  onChange: (next: boolean) => void;
}) {
  return (
    <div className="flex items-center justify-between border-t border-arena-rowline pt-3">
      <div>
        <div className="text-[12.5px] font-semibold">{title}</div>
        <div className="text-[11px] text-arena-faint">{hint}</div>
      </div>
      <Toggle on={on} onChange={onChange} />
    </div>
  );
}
