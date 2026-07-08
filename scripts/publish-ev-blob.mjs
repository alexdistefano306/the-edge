// Publish ev_board.json (Feed 2) to Vercel Blob: stable path for the dashboard +
// timestamped archive so the feed's calls are evaluable later, bet or not.
import { put } from "@vercel/blob";
import { readFileSync } from "node:fs";

const token = process.env.BLOB_READ_WRITE_TOKEN;
if (!token) {
  console.error("BLOB_READ_WRITE_TOKEN is not set");
  process.exit(1);
}

const raw = readFileSync("ev_board.json");

const blob = await put("ev/ev_board.json", raw, {
  access: "public", contentType: "application/json",
  allowOverwrite: true, addRandomSuffix: false, token,
});
console.log("published ->", blob.url);

const stamp = new Date().toISOString().replace(/[:.]/g, "-");
const arc = await put(`ev/archive/${stamp}.json`, raw, {
  access: "public", contentType: "application/json",
  allowOverwrite: false, addRandomSuffix: false, token,
});
console.log("archived ->", arc.url);
