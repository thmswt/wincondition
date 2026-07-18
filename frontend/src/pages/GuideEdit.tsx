import { useEffect, useMemo, useState } from "react";
import { useNavigate, useParams } from "react-router-dom";
import {
  useCreateGuide,
  useDeleteGuide,
  useGuide,
  useUpdateGuide,
} from "../api/hooks";
import type { MatchupGuideInput } from "../api/types";
import { ErrorNote, PageHeader, Spinner } from "../components/ui";
import { classColor, classesFromComp } from "../lib/wow";

// The form edits danger/opener/notes as text (one per line) and converts
// to/from string[] at the API edge. Kill order is a proper string[] the whole
// way through — it's built by clicking enemy-class buttons, not typed.
interface FormState {
  bracket: string;
  friendlyComp: string;
  enemyComp: string;
  title: string;
  difficulty: string;
  winCondition: string;
  killOrder: string[];
  opener: string;
  dangers: string;
  notes: string;
}

const EMPTY: FormState = {
  bracket: "2v2",
  friendlyComp: "ANY",
  enemyComp: "",
  title: "",
  difficulty: "",
  winCondition: "",
  killOrder: [],
  opener: "",
  dangers: "",
  notes: "",
};

const lines = (s: string) =>
  s.split("\n").map((x) => x.trim()).filter(Boolean);

const labelCls = "font-display text-[10px] tracking-[1.5px] text-arena-faint";
const inputCls =
  "w-full rounded-lg border border-arena-border2 bg-arena-panel px-3 py-2 text-[13px] text-arena-text outline-none focus:border-arena-gold/50";

function Field({
  label,
  hint,
  children,
}: {
  label: string;
  hint?: string;
  children: React.ReactNode;
}) {
  return (
    <label className="flex flex-col gap-[6px]">
      <span className={labelCls}>
        {label}
        {hint && (
          <span className="ml-2 font-normal tracking-normal text-arena-faint/70">
            {hint}
          </span>
        )}
      </span>
      {children}
    </label>
  );
}

export default function GuideEdit() {
  const { id } = useParams();
  const isEdit = !!id;
  const navigate = useNavigate();

  const { data, isLoading } = useGuide(id);
  const create = useCreateGuide();
  const update = useUpdateGuide(id ?? "");
  const del = useDeleteGuide();

  const [form, setForm] = useState<FormState>(EMPTY);

  // Populate once the guide loads (edit mode): arrays -> editable text.
  useEffect(() => {
    if (data) {
      setForm({
        bracket: data.bracket,
        friendlyComp: data.friendlyComp,
        enemyComp: data.enemyComp,
        title: data.title,
        difficulty: data.difficulty,
        winCondition: data.winCondition,
        killOrder: data.killOrder,
        opener: data.opener.join("\n"),
        dangers: data.dangers.join("\n"),
        notes: data.notes.join("\n"),
      });
    }
  }, [data]);

  const set =
    (key: Exclude<keyof FormState, "killOrder">) =>
    (e: React.ChangeEvent<HTMLInputElement | HTMLTextAreaElement | HTMLSelectElement>) =>
      setForm((f) => ({ ...f, [key]: e.target.value }));

  const addKill = (cls: string) =>
    setForm((f) => ({ ...f, killOrder: [...f.killOrder, cls] }));
  const removeKill = (i: number) =>
    setForm((f) => ({ ...f, killOrder: f.killOrder.filter((_, idx) => idx !== i) }));

  const enemyClasses = useMemo(
    () => classesFromComp(form.enemyComp),
    [form.enemyComp]
  );
  const killPalette = enemyClasses.filter((c) => !form.killOrder.includes(c));

  const saving = create.isPending || update.isPending;
  const saveError =
    (create.error || update.error) instanceof Error
      ? ((create.error || update.error) as Error).message
      : null;

  const onSave = () => {
    const payload: MatchupGuideInput = {
      bracket: form.bracket,
      friendlyComp: form.friendlyComp,
      enemyComp: form.enemyComp,
      title: form.title,
      difficulty: form.difficulty,
      winCondition: form.winCondition,
      killOrder: form.killOrder,
      opener: lines(form.opener),
      dangers: lines(form.dangers),
      notes: lines(form.notes),
    };
    const action = isEdit ? update : create;
    action.mutate(payload, { onSuccess: () => navigate("/brain/matchups") });
  };

  const onDelete = () => {
    if (id && window.confirm(`Delete guide "${form.title || id}"?`)) {
      del.mutate(id, { onSuccess: () => navigate("/brain/matchups") });
    }
  };

  if (isEdit && isLoading) return <Spinner />;

  return (
    <div className="h-screen overflow-auto px-7 py-6">
      <PageHeader
        title={isEdit ? "Edit Matchup Guide" : "New Matchup Guide"}
        subtitle="Curated strategy — feeds the AI coach as retrieval context."
        right={
          <div className="flex items-center gap-2">
            <button
              onClick={() => navigate("/brain/matchups")}
              className="rounded-lg border border-arena-border2 px-[14px] py-2 text-[13px] text-arena-muted hover:text-arena-dim"
            >
              Cancel
            </button>
            {isEdit && (
              <button
                onClick={onDelete}
                disabled={del.isPending}
                className="rounded-lg border border-arena-bad/40 px-[14px] py-2 text-[13px] text-arena-bad hover:bg-arena-bad/10 disabled:opacity-50"
              >
                Delete
              </button>
            )}
            <button
              onClick={onSave}
              disabled={saving || !form.enemyComp.trim()}
              className="rounded-lg bg-arena-gold px-[14px] py-2 text-[13px] font-bold text-[#000000] disabled:opacity-50"
            >
              {saving ? "Saving…" : "Save"}
            </button>
          </div>
        }
      />

      {saveError && (
        <div className="mb-4">
          <ErrorNote error={saveError} />
        </div>
      )}

      <div className="max-w-[820px] space-y-4 rounded-xl border border-arena-border bg-arena-panel p-5">
        <div className="grid grid-cols-1 gap-4 sm:grid-cols-3">
          <Field label="BRACKET">
            <select value={form.bracket} onChange={set("bracket")} className={inputCls}>
              <option value="2v2">2v2</option>
              <option value="3v3">3v3</option>
            </select>
          </Field>
          <Field label="FRIENDLY COMP">
            <input value={form.friendlyComp} onChange={set("friendlyComp")} placeholder="ANY / LD …" className={inputCls} />
          </Field>
          <Field label="ENEMY COMP">
            <input value={form.enemyComp} onChange={set("enemyComp")} placeholder="RMP / Spellcleave …" className={inputCls} />
          </Field>
        </div>

        <div className="grid grid-cols-1 gap-4 sm:grid-cols-[1fr_160px]">
          <Field label="TITLE">
            <input value={form.title} onChange={set("title")} placeholder="auto: friendly vs enemy" className={inputCls} />
          </Field>
          <Field label="DIFFICULTY">
            <select value={form.difficulty} onChange={set("difficulty")} className={inputCls}>
              <option value="">—</option>
              <option value="Easy">Easy</option>
              <option value="Medium">Medium</option>
              <option value="Hard">Hard</option>
            </select>
          </Field>
        </div>

        <Field label="WIN CONDITION">
          <textarea value={form.winCondition} onChange={set("winCondition")} rows={2} className={inputCls} />
        </Field>

        <Field label="KILL ORDER" hint="click an enemy class to add, × to remove">
          <div className="mb-2 flex flex-wrap gap-[6px]">
            {form.killOrder.map((cls, i) => {
              const col = classColor(cls);
              return (
                <div
                  key={`${cls}-${i}`}
                  className="flex items-center gap-[6px] rounded-md border py-[4px] pl-[9px] pr-[4px]"
                  style={{ background: `${col}1a`, borderColor: `${col}66` }}
                >
                  <span
                    className="whitespace-nowrap text-[12px] font-semibold"
                    style={{ color: col }}
                  >
                    {i + 1}. {cls}
                  </span>
                  <button
                    type="button"
                    onClick={() => removeKill(i)}
                    className="flex h-4 w-4 items-center justify-center rounded bg-black/30 text-[10px] text-arena-gold"
                  >
                    ✕
                  </button>
                </div>
              );
            })}
            {form.killOrder.length === 0 && (
              <span className="text-[12px] text-arena-faint">No priority set yet.</span>
            )}
          </div>
          <div className="flex flex-wrap gap-[5px]">
            {killPalette.map((cls) => {
              const col = classColor(cls);
              return (
                <button
                  type="button"
                  key={cls}
                  onClick={() => addKill(cls)}
                  className="flex items-center gap-[5px] rounded-md border border-dashed px-2 py-[4px]"
                  style={{ background: `${col}10`, borderColor: `${col}55` }}
                >
                  <span className="text-[11px] text-arena-faint">+ </span>
                  <span className="text-[11px] font-semibold" style={{ color: col }}>
                    {cls}
                  </span>
                </button>
              );
            })}
            {enemyClasses.length === 0 && (
              <span className="text-[12px] text-arena-faint">
                Enter an enemy comp above to see class buttons.
              </span>
            )}
            {enemyClasses.length > 0 && killPalette.length === 0 && (
              <span className="text-[12px] text-arena-faint">All enemy classes added.</span>
            )}
          </div>
        </Field>

        <Field label="OPENER" hint="one per line">
          <textarea value={form.opener} onChange={set("opener")} rows={3} className={inputCls} />
        </Field>

        <Field label="DANGER" hint="one per line">
          <textarea value={form.dangers} onChange={set("dangers")} rows={4} className={inputCls} />
        </Field>

        <Field label="NOTES" hint="one per line">
          <textarea value={form.notes} onChange={set("notes")} rows={3} className={inputCls} />
        </Field>
      </div>
    </div>
  );
}
