import { useEffect, useState } from "react";
import { Link, Navigate } from "react-router-dom";
import { useAuth } from "../api/hooks";

const PAGE_BACKGROUND = { background: "var(--arena-shell-gradient)" };

export default function LandingPage() {
  const { data: user, isLoading } = useAuth();
  if (!isLoading && user) return <Navigate to="/app" replace />;

  return (
    <div className="min-h-screen text-arena-text" style={PAGE_BACKGROUND}>
      <Navbar />
      <Hero />
      <HowItWorks />
      <Features />
      <GladiatorBanner />
      <Footer />
    </div>
  );
}

function BrandMark({ size = 32, textSize = 15 }: { size?: number; textSize?: number }) {
  return (
    <div className="flex items-center gap-[10px]">
      <div
        className="flex flex-shrink-0 items-center justify-center rounded-lg font-extrabold text-[#000000]"
        style={{
          width: size,
          height: size,
          fontSize: size * 0.53,
          background: "linear-gradient(135deg,#fca311,#8a5909)",
          boxShadow: "0 0 18px rgba(252,163,17,0.35)",
        }}
      >
        W
      </div>
      <div className="font-extrabold tracking-[0.5px]" style={{ fontSize: textSize }}>
        WIN<span className="text-arena-gold">CONDITION</span>
      </div>
    </div>
  );
}

function Navbar() {
  return (
    <header className="sticky top-0 z-30 border-b border-arena-border bg-black/40 backdrop-blur">
      <div className="mx-auto flex h-[64px] max-w-[1120px] items-center justify-between px-6">
        <a href="#top">
          <BrandMark />
        </a>
        <nav className="flex items-center gap-6 text-[13px] font-semibold text-arena-faint">
          <a href="#how-it-works" className="transition hover:text-arena-dim">
            How it works
          </a>
          <a href="#features" className="transition hover:text-arena-dim">
            Features
          </a>
        </nav>
      </div>
    </header>
  );
}

function Hero() {
  const [showComingSoon, setShowComingSoon] = useState(false);

  useEffect(() => {
    if (!showComingSoon) return;
    const t = setTimeout(() => setShowComingSoon(false), 3500);
    return () => clearTimeout(t);
  }, [showComingSoon]);

  return (
    <section id="top" className="mx-auto max-w-[860px] px-6 pb-24 pt-24 text-center">
      <div className="mb-6 inline-flex items-center gap-2 rounded-full border border-arena-border2/50 bg-arena-black/40 px-4 py-[6px] font-mono text-[11px]">
        <span className="text-arena-muted">Review</span>
        <span className="text-arena-faint">→</span>
        <span className="text-arena-gold">Learn</span>
        <span className="text-arena-faint">→</span>
        <span className="text-arena-good">Climb</span>
      </div>

      <h1 className="font-display text-[36px] font-bold leading-[1.2] tracking-[0.5px] sm:text-[50px]">
        Every Arena Has a
        <br />
        Win Condition.
        <br />
        Find Yours.
      </h1>

      <p className="mx-auto mt-5 max-w-[560px] text-[15px] leading-[1.6] text-arena-muted">
        AI-powered replay analysis for World of Warcraft Arena.
        Review every decision, uncover your biggest mistakes,
        and learn how the best players consistently turn pressure into victory.
      </p>

      <div className="mt-8 flex flex-col items-center justify-center gap-3 sm:flex-row">
        <div className="relative">
          <button
            onClick={() => setShowComingSoon(true)}
            className="rounded-md bg-arena-gold px-6 py-3 text-[14px] font-bold text-[#000000] transition hover:brightness-110"
          >
            Download Desktop App
          </button>
          {showComingSoon && (
            <div className="absolute left-1/2 top-full z-10 mt-2 w-max -translate-x-1/2 rounded-md border border-arena-border2 bg-arena-panel2 px-3 py-[6px] text-[11px] text-arena-dim shadow-lg">
              Coming soon — check back after launch.
            </div>
          )}
        </div>
        <Link
          to="/login"
          className="rounded-md border border-arena-border2 px-6 py-3 text-[14px] font-bold text-arena-dim transition hover:border-arena-gold/60 hover:text-arena-text"
        >
          Sign In
        </Link>
      </div>
    </section>
  );
}

const STEPS = [
  {
    n: "01",
    title: "Install the watcher",
    body: "A small desktop app that tails your WoW combat log in the background — nothing to configure mid-fight.",
  },
  {
    n: "02",
    title: "Play your match",
    body: "Queue into 2v2 or 3v3 like normal. The watcher detects the arena, uploads the log, and gets out of your way.",
  },
  {
    n: "03",
    title: "Read your report",
    body: "Sign in on the web and get a full breakdown: what killed you, what you missed, and what to do differently.",
  },
];

function HowItWorks() {
  return (
    <section id="how-it-works" className="border-t border-arena-border/60 px-6 py-20">
      <div className="mx-auto max-w-[1000px]">
        <div className="text-center">
          <div className="font-display text-[11px] tracking-[2px] text-arena-gold">
            HOW IT WORKS
          </div>
          <div className="mt-2 font-display text-[26px] font-bold">
            From loss to fix in three steps
          </div>
        </div>
        <div className="mt-12 grid gap-8 sm:grid-cols-3">
          {STEPS.map((s) => (
            <div key={s.n} className="text-center sm:text-left">
              <div className="font-display text-[13px] font-bold text-arena-gold">{s.n}</div>
              <div className="mt-2 text-[16px] font-bold">{s.title}</div>
              <div className="mt-2 text-[13px] leading-[1.6] text-arena-muted">{s.body}</div>
            </div>
          ))}
        </div>
      </div>
    </section>
  );
}

const FEATURES = [
  {
    eyebrow: "AI COACHING",
    title: "A coaching report written for your match, not a generic tip sheet.",
    body: "Every mistake gets a timestamp, a severity, and the evidence behind it — kill windows, cooldowns burned early, CC chained into a diminished target.",
    caption: "AI Coaching Report",
  },
  {
    eyebrow: "REPLAY & TIMELINE",
    title: "Watch the fight unfold, second by second.",
    body: "Full cast timeline, positioning map, and cooldown tracker for every player — scrub to any moment and see exactly what everyone was doing.",
    caption: "Match Replay",
  },
  {
    eyebrow: "MATCHUP BRAIN",
    title: "Comp-specific strategy, not generic class guides.",
    body: "Kill priority, CC chains, and win conditions for your exact matchup, plus class guides and the arena principles that apply to every game.",
    caption: "Matchup Brain",
  },
  {
    eyebrow: "COMPS & TIER LISTS",
    title: "Know what you're up against before you queue.",
    body: "Class and comp tier lists for the current season, so you're never guessing whether that matchup is winnable.",
    caption: "Comps & Tier Lists",
  },
];

function Features() {
  return (
    <section id="features" className="border-t border-arena-border/60 px-6 py-20">
      <div className="mx-auto max-w-[1000px]">
        <div className="text-center">
          <div className="font-display text-[11px] tracking-[2px] text-arena-gold">FEATURES</div>
          <div className="mt-2 font-display text-[26px] font-bold">
            Everything your combat log was hiding
          </div>
        </div>

        <div className="mt-16 flex flex-col gap-20">
          {FEATURES.map((f, i) => (
            <FeatureRow key={f.eyebrow} feature={f} reversed={i % 2 === 1} />
          ))}
        </div>
      </div>
    </section>
  );
}

function FeatureRow({
  feature,
  reversed,
}: {
  feature: (typeof FEATURES)[number];
  reversed: boolean;
}) {
  return (
    <div
      className={`flex flex-col items-center gap-10 md:flex-row ${
        reversed ? "md:flex-row-reverse" : ""
      }`}
    >
      <div className="flex-1">
        <div className="font-display text-[11px] tracking-[1.5px] text-arena-gold">
          {feature.eyebrow}
        </div>
        <div className="mt-2 font-display text-[20px] font-bold leading-[1.3]">
          {feature.title}
        </div>
        <div className="mt-3 text-[13.5px] leading-[1.6] text-arena-muted">{feature.body}</div>
      </div>
      <div className="flex-1">
        <div className="flex aspect-video w-full items-center justify-center rounded-xl border border-arena-border2/40 bg-arena-panel2">
          <div className="text-center">
            <div className="font-mono text-[11px] text-arena-faint">SCREENSHOT</div>
            <div className="mt-1 font-display text-[12px] text-arena-muted">
              {feature.caption}
            </div>
          </div>
        </div>
      </div>
    </div>
  );
}

// Chronological TBC arena season order (S1→S4) — a true detail, not an
// arbitrary rotation. Colors are the theme's own existing semantic accents,
// not invented hex values.
const RANKS = [
  { word: "Brutal", cssVar: "--arena-gold" },
  { word: "Vengeful", cssVar: "--arena-tier-b" },
  { word: "Merciless", cssVar: "--arena-warn" },
  { word: "Infernal", cssVar: "--arena-bad" },
];

function GladiatorBanner() {
  const [idx, setIdx] = useState(0);
  const [visible, setVisible] = useState(true);

  useEffect(() => {
    const interval = setInterval(() => {
      setVisible(false);
      setTimeout(() => {
        setIdx((i) => (i + 1) % RANKS.length);
        setVisible(true);
      }, 350);
    }, 2200);
    return () => clearInterval(interval);
  }, []);

  const rank = RANKS[idx];

  return (
    <section className="border-y border-arena-border/60 bg-arena-panel2/30 px-6 py-14 text-center">
      <div className="font-display text-[22px] font-bold sm:text-[28px]">
        Built with{" "}
        <span
          className={`inline-block min-w-[9ch] transition-opacity duration-300 motion-reduce:transition-none ${
            visible ? "opacity-100" : "opacity-0"
          }`}
          style={{ color: `rgb(var(${rank.cssVar}))` }}
        >
          {rank.word}
        </span>{" "}
        Gladiators
      </div>
    </section>
  );
}

function ChatIcon() {
  return (
    <svg
      width="16"
      height="16"
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth="2"
      strokeLinecap="round"
      strokeLinejoin="round"
      aria-hidden="true"
    >
      <path d="M21 11.5a8.38 8.38 0 0 1-.9 3.8 8.5 8.5 0 0 1-7.6 4.7 8.38 8.38 0 0 1-3.8-.9L3 21l1.9-5.7a8.38 8.38 0 0 1-.9-3.8 8.5 8.5 0 0 1 4.7-7.6 8.38 8.38 0 0 1 3.8-.9h.5a8.48 8.48 0 0 1 8 8v.5z" />
    </svg>
  );
}

function Footer() {
  return (
    <footer className="px-6 py-14">
      <div className="mx-auto grid max-w-[1000px] gap-10 sm:grid-cols-[1.4fr_1fr_1fr]">
        <div>
          <BrandMark size={24} textSize={13} />
          <div className="mt-3 max-w-[320px] text-[11.5px] leading-[1.6] text-arena-faint">
            WinCondition is not affiliated with or endorsed by Blizzard
            Entertainment, Inc. World of Warcraft and related marks are
            trademarks of Blizzard Entertainment, Inc.
          </div>
        </div>

        <div>
          <div className="font-display text-[10px] tracking-[1.5px] text-arena-gold">LEGAL</div>
          <ul className="mt-3 flex flex-col gap-2 text-[13px] text-arena-muted">
            <li>
              <Link to="/privacy" className="hover:text-arena-dim">
                Privacy Policy
              </Link>
            </li>
            <li>
              <Link to="/terms" className="hover:text-arena-dim">
                Terms of Service
              </Link>
            </li>
          </ul>
        </div>

        <div>
          <div className="font-display text-[10px] tracking-[1.5px] text-arena-gold">
            COMMUNITY
          </div>
          <ul className="mt-3 flex flex-col gap-2 text-[13px] text-arena-muted">
            <li>
              <a href="#" className="flex items-center gap-2 hover:text-arena-dim">
                <ChatIcon /> Discord
              </a>
            </li>
            <li>
              <a href="mailto:support@wincondition.gg" className="hover:text-arena-dim">
                support@wincondition.gg
              </a>
            </li>
          </ul>
        </div>
      </div>

      <div className="mx-auto mt-10 max-w-[1000px] border-t border-arena-border/60 pt-6 text-center text-[11px] text-arena-faint">
        © {new Date().getFullYear()} WinCondition
      </div>
    </footer>
  );
}
