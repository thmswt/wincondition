import { PageHeader, Panel } from "../components/ui";

// Practice routines generated from the most-flagged mistakes across matches.
export default function Drills() {
  return (
    <div className="h-screen overflow-auto px-8 py-6">
      <PageHeader
        title="Drills"
        subtitle="Targeted practice routines generated from your most-flagged mistakes."
      />
      <Panel className="p-6 text-[13px] text-arena-muted">
        Drills are generated from recurring mistake categories detected across
        your matches. Analyze more logs to surface patterns worth drilling.
      </Panel>
    </div>
  );
}
