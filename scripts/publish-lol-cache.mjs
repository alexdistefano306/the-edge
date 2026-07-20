// Publish the local LoL match cache (cache/lol/matches_*.json) to Vercel Blob so
// the cloud scan can restore it. The historical pull is residential-only — a
// datacenter IP is rate-limited by Leaguepedia Cargo and quota-blocked by Oracle's
// Elixir — so the user runs `python -m edge.lol_pull_cli` locally, then this
// script, and the cloud scan restores via `python -m edge.lol_cache_cli restore`.
//
// Mirrors scripts/publish-blob.mjs: rw-token only (no Vercel login), public,
// stable path, overwrite. If cache/lol/ is empty/absent, prints a message and
// exits 0 (nothing to publish — the cloud scan just stays LoL projectable=0,
// exactly as today).
import { put } from "@vercel/blob";
import { readFileSync, readdirSync, existsSync } from "node:fs";
import { join } from "node:path";

// This script is run LOCALLY by hand (unlike publish-blob.mjs, which runs in
// CI where the token is already an env var). A fresh local shell won't have
// BLOB_READ_WRITE_TOKEN set, so fall back to reading it out of the same .env
// files the dashboard already uses, checked in priority order. Minimal inline
// parse (no new dependency): first `BLOB_READ_WRITE_TOKEN=...` line wins, with
// surrounding quotes/CR trimmed off the value.
function loadTokenFromEnvFile(path) {
  if (!existsSync(path)) return undefined;
  const match = readFileSync(path, "utf8")
    .split("\n")
    .find((line) => /^BLOB_READ_WRITE_TOKEN=/.test(line));
  if (!match) return undefined;
  return match
    .slice(match.indexOf("=") + 1)
    .trim()
    .replace(/\r$/, "")
    .replace(/^['"]|['"]$/g, "");
}

let token = process.env.BLOB_READ_WRITE_TOKEN;
if (!token) {
  token = loadTokenFromEnvFile(join("dashboard", ".env.local"))
    || loadTokenFromEnvFile(".env");
}
if (!token) {
  console.error("BLOB_READ_WRITE_TOKEN is not set");
  process.exit(1);
}

const CACHE_DIR = "cache/lol";
if (!existsSync(CACHE_DIR)) {
  console.log(`no ${CACHE_DIR}/ directory — nothing to publish `
    + `(run 'python -m edge.lol_pull_cli' first)`);
  process.exit(0);
}

const files = readdirSync(CACHE_DIR).filter(
  (f) => f.startsWith("matches_") && f.endsWith(".json"));
if (files.length === 0) {
  console.log(`no matches_*.json in ${CACHE_DIR}/ — nothing to publish`);
  process.exit(0);
}

for (const name of files) {
  const blob = await put(`lol/${name}`, readFileSync(join(CACHE_DIR, name)), {
    access: "public",
    contentType: "application/json",
    allowOverwrite: true,
    addRandomSuffix: false,
    token,
  });
  console.log("published ->", blob.url);
}
