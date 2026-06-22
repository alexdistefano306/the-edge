import type { Prop } from "@/lib/types";
import { PropRow } from "./PropRow";

export function PropTable({ props, selectedId, onSelect }:
  { props: Prop[]; selectedId: string | null; onSelect: (id: string) => void }) {
  if (props.length === 0) {
    return <div className="px-3 py-10 text-center text-sm text-faint">No props match these filters.</div>;
  }
  return (
    <div className="rounded-lg border border-line">
      {props.map((p) => (
        <PropRow key={p.id} prop={p} selected={p.id === selectedId} onSelect={onSelect} />
      ))}
    </div>
  );
}
