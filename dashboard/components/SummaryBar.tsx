export function SummaryBar({ counts }: { counts: Record<string, number> }) {
  const item = (label: string, key: string) =>
    counts[key] != null ? (
      <span>
        <span className="font-mono text-zinc-100">{counts[key].toLocaleString()}</span>{" "}
        <span className="text-faint">{label}</span>
      </span>
    ) : null;
  return (
    <div className="flex flex-wrap gap-x-5 gap-y-1 text-sm">
      {item("sourced", "merged_deduped")}
      {item("rated", "projectable")}
      {item("in focus", "in_focus")}
    </div>
  );
}
