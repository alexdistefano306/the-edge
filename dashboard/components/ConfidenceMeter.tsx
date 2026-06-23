export function ConfidenceMeter({ probOver, lean, className = "w-32" }:
  { probOver: number | null; lean: string; className?: string }) {
  if (probOver == null) return <span className="text-faint">—</span>;
  const pct = Math.max(0, Math.min(1, probOver)) * 100;
  const over = pct >= 50;
  const left = over ? 50 : pct;
  const width = Math.abs(pct - 50);
  const fill = lean === "UNDER" ? "bg-under" : lean === "OVER" ? "bg-over" : "bg-faint";
  return (
    <div className={`relative h-1.5 ${className} rounded-full bg-line`} aria-label={`probability over ${pct.toFixed(0)} percent`}>
      <div className="absolute left-1/2 -top-[3px] h-[13px] w-px bg-faint" />
      <div className={`absolute h-1.5 rounded-full ${fill}`} style={{ left: `${left}%`, width: `${width}%` }} />
    </div>
  );
}
