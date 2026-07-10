// Publish scorecard.json (skill feedback loop) to Vercel Blob at a stable path.
import { put } from "@vercel/blob";
import { readFileSync } from "node:fs";

const token = process.env.BLOB_READ_WRITE_TOKEN;
if (!token) { console.error("BLOB_READ_WRITE_TOKEN is not set"); process.exit(1); }

const blob = await put("skill/scorecard.json", readFileSync("scorecard.json"), {
  access: "public", contentType: "application/json",
  allowOverwrite: true, addRandomSuffix: false, token,
});
console.log("published ->", blob.url);
