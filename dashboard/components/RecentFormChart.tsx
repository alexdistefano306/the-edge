import type { RecentForm } from "@/lib/types";

export function RecentFormChart({ form, line }: { form: RecentForm | null; line: number }) {
  if (!form || form.games.length === 0) {
    return <div className="text-faint text-sm">No recent games.</div>;
  }
  const games = [...form.games].reverse(); // oldest -> newest, left -> right
  const w = 520, h = 140, pad = 18;
  const maxV = Math.max(line, ...games.map((g) => g.value)) * 1.15 || 1;
  const bw = (w - pad * 2) / games.length;
  const y = (v: number) => h - pad - (v / maxV) * (h - pad * 2);
  const lineY = y(line);
  return (
    <svg viewBox={`0 0 ${w} ${h}`} className="w-full" role="img"
         aria-label={`Last ${games.length} games vs line ${line}, over rate ${Math.round((form.over_rate_vs_current_line ?? 0) * 100)} percent`}>
      <line x1={pad} y1={lineY} x2={w - pad} y2={lineY} stroke="#8b909a" strokeDasharray="4 4" strokeWidth="1" />
      <text x={w - pad} y={lineY - 4} textAnchor="end" fontSize="11" fill="#8b909a">line {line}</text>
      {games.map((g, i) => {
        const x = pad + i * bw + bw * 0.2;
        const top = y(g.value);
        const color = g.over ? "#34d399" : "#fbbf24";
        return (
          <g key={i}>
            <rect x={x} y={top} width={bw * 0.6} height={h - pad - top} rx="2" fill={color} opacity="0.85" />
            <text x={x + bw * 0.3} y={top - 4} textAnchor="middle" fontSize="10" fill="#e5e7eb">{g.value}</text>
          </g>
        );
      })}
    </svg>
  );
}
