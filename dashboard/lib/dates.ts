/** A given instant's calendar date in America/New_York, as `YYYY-MM-DD`.
 * The scan, the skill's Game Date logging, and the slate are all ET; computing "today"
 * in UTC rolls over to tomorrow during ET evenings, filtering tonight's picks to the
 * wrong day. `en-CA` formats as YYYY-MM-DD. */
export function etDateString(d: Date = new Date()): string {
  return new Intl.DateTimeFormat("en-CA", { timeZone: "America/New_York" }).format(d);
}
