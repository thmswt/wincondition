import { Link } from "react-router-dom";
import { Panel } from "../components/ui";

const PAGE_BACKGROUND = { background: "var(--arena-shell-gradient)" };

/** Placeholder for /privacy and /terms — no legal copy exists yet (needs
 * actual review before real users sign up under it), just a real,
 * non-dead-linking route so the footer has somewhere honest to point. */
export default function LegalStub({ title }: { title: string }) {
  return (
    <div
      className="flex h-screen w-full items-center justify-center px-6 text-arena-text"
      style={PAGE_BACKGROUND}
    >
      <Panel className="w-[420px] p-6 text-center">
        <div className="font-display text-[10px] tracking-[1.5px] text-arena-gold">
          {title.toUpperCase()}
        </div>
        <div className="mt-3 text-[15px] font-bold">Coming soon</div>
        <div className="mt-2 text-[13px] leading-[1.5] text-arena-muted">
          We're still drafting this. Check back before the beta opens, or
          reach out at{" "}
          <a href="mailto:support@wincondition.gg" className="text-arena-gold hover:underline">
            support@wincondition.gg
          </a>{" "}
          with questions.
        </div>
        <Link
          to="/"
          className="mt-4 inline-block text-[12px] text-arena-faint hover:text-arena-dim"
        >
          ← Back home
        </Link>
      </Panel>
    </div>
  );
}
