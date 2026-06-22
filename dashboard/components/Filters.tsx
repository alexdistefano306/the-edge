import type { Prop } from "@/lib/types";
import type { FilterState } from "@/lib/filters";

const uniq = (xs: (string | null)[]) => Array.from(new Set(xs.filter(Boolean) as string[])).sort();

export function Filters({ all, value, onChange }:
  { all: Prop[]; value: FilterState; onChange: (f: FilterState) => void }) {
  const books = uniq(all.map((p) => p.book));
  const types = uniq(all.map((p) => p.prop_type));
  const sel = "rounded-md border border-line bg-panel px-2 py-1 text-xs text-zinc-200";
  return (
    <div className="flex flex-wrap items-center gap-2 py-3">
      <input
        className={sel} placeholder="Search player…" value={value.query}
        onChange={(e) => onChange({ ...value, query: e.target.value })}
      />
      <select className={sel} value={value.book ?? ""} onChange={(e) => onChange({ ...value, book: e.target.value || null })}>
        <option value="">All books</option>
        {books.map((b) => <option key={b} value={b}>{b}</option>)}
      </select>
      <select className={sel} value={value.propType ?? ""} onChange={(e) => onChange({ ...value, propType: e.target.value || null })}>
        <option value="">All props</option>
        {types.map((t) => <option key={t} value={t}>{t}</option>)}
      </select>
      <label className="flex items-center gap-1 text-xs text-faint">
        <input type="checkbox" checked={value.ratedOnly} onChange={(e) => onChange({ ...value, ratedOnly: e.target.checked })} />
        rated only
      </label>
    </div>
  );
}
