// Publish board.json to Vercel Blob using the official SDK (rw-token only — no
// Vercel account login needed, which is why this works in CI where the CLI fails).
// Also archives a slim, timestamped snapshot of every prop's line so we can track
// line movement over time (cheap: ~50KB/run vs MBs for the full board).
import { put } from "@vercel/blob";
import { readFileSync } from "node:fs";

const token = process.env.BLOB_READ_WRITE_TOKEN;
if (!token) {
  console.error("BLOB_READ_WRITE_TOKEN is not set");
  process.exit(1);
}

const raw = readFileSync("board.json");

// 1) Current board, stable path — what the dashboard reads.
const blob = await put("board.json", raw, {
  access: "public",
  contentType: "application/json",
  allowOverwrite: true,
  addRandomSuffix: false,
  token,
});
console.log("published ->", blob.url);

// 2) Slim, timestamped line snapshot — history for line-movement tracking.
const board = JSON.parse(raw.toString());
const stamp = new Date().toISOString().replace(/[:.]/g, "-");
const snapshot = {
  captured_at: new Date().toISOString(),
  source_counts: board.source_counts,
  props: board.props.map((p) => ({
    id: p.id,
    player: p.player,
    prop_type: p.prop_type,
    line: p.line,
    book: p.book,
    lean: p.projection ? p.projection.lean : null,
    prob_over: p.projection ? p.projection.prob_over : null,
    // learning-layer feature capture: nullable model inputs for every rated prop,
    // so the training dataset isn't limited to focus props going forward.
    mu: p.projection ? (p.projection.mu ?? null) : null,
    features: p.projectable && p.inputs ? {
      platoon_mult: p.inputs.platoon_mult ?? null,
      expected_pa: p.inputs.expected_pa ?? null,
      park_factor: p.inputs.park_factor ?? null,
      opp_pitcher_factor: p.inputs.opp_pitcher_factor ?? null,
      opp_k_factor: p.inputs.opp_k_factor ?? null,
    } : null,
  })),
};
const arc = await put(`lines/${stamp}.json`, JSON.stringify(snapshot), {
  access: "public",
  contentType: "application/json",
  allowOverwrite: false,
  addRandomSuffix: false,
  token,
});
console.log("archived ->", arc.url);
