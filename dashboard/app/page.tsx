import { loadBoard, slimBoard } from "@/lib/board";
import { loadScorecard } from "@/lib/scorecard";
import { DashboardShell } from "@/components/DashboardShell";

export const dynamic = "force-dynamic"; // always read the latest board

export default async function Page() {
  const [{ board, live }, scorecard] = await Promise.all([loadBoard(), loadScorecard()]);
  return <DashboardShell board={slimBoard(board)} live={live} scorecard={scorecard} />;
}
