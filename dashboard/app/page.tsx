import { loadBoard } from "@/lib/board";
import { DashboardShell } from "@/components/DashboardShell";

export const dynamic = "force-dynamic"; // always read the latest board

export default async function Page() {
  const board = await loadBoard();
  return <DashboardShell board={board} />;
}
