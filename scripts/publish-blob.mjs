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
    // Focus props carry their numeric factors — the raw material for future
    // predictor analysis (learning loop). Non-focus entries stay slim.
    ...(p.in_focus ? { mu: p.projection ? p.projection.mu : null, inputs: p.inputs } : {}),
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
