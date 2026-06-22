"use client";
import { useRouter } from "next/navigation";
import type { Board } from "@/lib/types";
import { ExportButton } from "./ExportButton";

export function Header({ board, exportProps }: { board: Board; exportProps: Board["props"] }) {
  const router = useRouter();
  const when = new Date(board.generated_at).toLocaleString();
  return (
    <header className="mb-6 flex flex-wrap items-start justify-between gap-3">
      <div>
        <div className="text-xl font-medium text-zinc-100">The Edge</div>
        <div className="text-xs text-faint">MLB prop board · scanned {when}</div>
      </div>
      <div className="flex items-center gap-3">
        <button onClick={() => router.refresh()} className="rounded-md border border-line px-3 py-1.5 text-sm text-zinc-200 hover:bg-panel">
          Refresh
        </button>
        <ExportButton props={exportProps} />
      </div>
    </header>
  );
}
