// Robot health from DATA freshness, not the GitHub API: if the artifacts are fresh,
// the robots ran; if they're stale, something's wrong regardless of what CI says.
export type RobotStatus = "ok" | "late" | "stale" | "unknown";

export interface HealthInputs {
  now: string;
  boardAt: string | null;    // board.json generated_at
  evAt: string | null;       // ev_board.json generated_at
  clvAt: string | null;      // newest Closing Captured At
  gradedAt: string | null;   // newest non-Pending pick's Game Date
  settledAt: string | null;  // newest settled slip's Date
}

export interface Health {
  scan: RobotStatus; ev: RobotStatus;
  clv: RobotStatus; grade: RobotStatus; settle: RobotStatus;
  boardAt: string | null;
}

const HOUR = 3_600_000;

function status(at: string | null, now: string, okH: number, lateH: number): RobotStatus {
  if (!at) return "unknown";
  const age = new Date(now).getTime() - new Date(at).getTime();
  if (Number.isNaN(age)) return "unknown";
  if (age <= okH * HOUR) return "ok";
  if (age <= lateH * HOUR) return "late";
  return "stale";
}

export function deriveHealth(i: HealthInputs): Health {
  return {
    // Scan/ev run every 30-60 min in the window; the ~12h overnight gap is expected.
    scan: status(i.boardAt, i.now, 2, 14),
    ev: status(i.evAt, i.now, 2, 14),
    // Nightly robots anchor on dates that lag the run by up to a day — two nights
    // of slack before "stale" avoids false alarms on quiet slates.
    clv: status(i.clvAt, i.now, 48, 96),
    grade: status(i.gradedAt, i.now, 48, 96),
    settle: status(i.settledAt, i.now, 48, 96),
    boardAt: i.boardAt,
  };
}
