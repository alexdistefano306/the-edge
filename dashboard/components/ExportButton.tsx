"use client";
import { useState } from "react";
import type { Prop } from "@/lib/types";
import { buildExport } from "@/lib/exportList";

export function ExportButton({ props, scorecard = null }:
  { props: Prop[]; scorecard?: Record<string, unknown> | null }) {
  const [includeLines, setIncludeLines] = useState(false);
  const [msg, setMsg] = useState("");
  const rated = props.filter((p) => p.projectable);

  async function onExport() {
    const data = JSON.stringify(buildExport(props, includeLines, scorecard), null, 2);
    try {
      await navigator.clipboard.writeText(data);
      setMsg(`Copied ${rated.length} props${includeLines ? "" : " · lines withheld"}`);
    } catch {
      const blob = new Blob([data], { type: "application/json" });
      const a = document.createElement("a");
      a.href = URL.createObjectURL(blob);
      a.download = "edge-export.json";
      a.click();
      setMsg("Downloaded edge-export.json");
    }
    setTimeout(() => setMsg(""), 2500);
  }

  return (
    <div className="flex items-center gap-3">
      <label className="flex items-center gap-1 text-xs text-faint">
        <input type="checkbox" checked={includeLines} onChange={(e) => setIncludeLines(e.target.checked)} />
        include lines
      </label>
      <button onClick={onExport} className="rounded-md bg-zinc-100 px-3 py-1.5 text-sm font-medium text-zinc-900 hover:bg-white">
        Export focus ({rated.length})
      </button>
      {msg && <span className="text-xs text-over">{msg}</span>}
    </div>
  );
}
