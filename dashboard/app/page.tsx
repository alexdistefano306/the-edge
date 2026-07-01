import { loadBoard, slimBoard } from "@/lib/board";
import { DashboardShell } from "@/components/DashboardShell";

export const dynamic = "force-dynamic"; // always read the latest board

export default async function Page() {
  const { board, live } = await loadBoard();
  return <DashboardShell board={slimBoard(board)} live={live} />;
}
