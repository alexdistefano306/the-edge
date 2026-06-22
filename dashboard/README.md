# The Edge — Dashboard

Next.js dashboard for `board.json`. Reads the published board from Vercel Blob in
production, falls back to `fixtures/sample_board.json` in dev.

## Local
    npm install
    npm run dev          # http://localhost:3000 (uses the fixture)
    npm run test         # vitest (pure logic)
    npm run build

## Deploy (Vercel)
- Project root directory = `dashboard`.
- Set env var `BOARD_BLOB_URL` = `<blob-store-base-url>/board.json` to read the live
  board. Until that var exists, the dashboard renders the committed fixture.
- Refresh `board.json` with `python -m edge.scan --publish` (needs `BLOB_READ_WRITE_TOKEN`).

The **Scan** (cloud-trigger) button is added in Phase C; in Phase B the Refresh
button re-reads the published board.
