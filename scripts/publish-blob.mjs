// Publish board.json to Vercel Blob using the official SDK (rw-token only — no
// Vercel account login needed, which is why this works in CI where the CLI fails).
import { put } from "@vercel/blob";
import { readFileSync } from "node:fs";

const token = process.env.BLOB_READ_WRITE_TOKEN;
if (!token) {
  console.error("BLOB_READ_WRITE_TOKEN is not set");
  process.exit(1);
}

const data = readFileSync("board.json");
const blob = await put("board.json", data, {
  access: "public",
  contentType: "application/json",
  allowOverwrite: true,
  addRandomSuffix: false,
  token,
});
console.log("published ->", blob.url);
