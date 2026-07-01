/** Pure Basic-Auth check, edge-runtime safe (atob, no Buffer). The password may
 * contain colons — split on the first only. */
export function checkBasicAuth(header: string | null, user: string, pass: string): boolean {
  if (!header || !header.startsWith("Basic ")) return false;
  let decoded: string;
  try { decoded = atob(header.slice(6)); } catch { return false; }
  const i = decoded.indexOf(":");
  if (i < 0) return false;
  return decoded.slice(0, i) === user && decoded.slice(i + 1) === pass;
}
