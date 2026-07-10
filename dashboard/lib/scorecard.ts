// The skill's own track record, published nightly to Blob by the CLV job as
// skill/scorecard.json. Loaded server-side (SCORECARD_BLOB_URL) and prepended to
// the focus export so every packet the skill ingests opens with its scorecard.
// null = honest absence (missing env / fetch failure / bad JSON) — never a fixture.
// Shape is passed through verbatim; the skill owns its schema, not the dashboard.

export async function loadScorecard(): Promise<Record<string, unknown> | null> {
  const url = process.env.SCORECARD_BLOB_URL;
  if (!url) return null;
  try {
    const res = await fetch(url, { cache: "no-store" });
    if (!res.ok) return null;
    return (await res.json()) as Record<string, unknown>;
  } catch {
    return null;
  }
}
