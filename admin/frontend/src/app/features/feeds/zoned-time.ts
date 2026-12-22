/** Converts between a wall-clock time in an IANA zone and UTC (no external libraries). */

function offsetMinutes(utc: Date, timeZone: string): number {
  const parts = new Intl.DateTimeFormat('en-US', {
    timeZone, hourCycle: 'h23', year: 'numeric', month: '2-digit', day: '2-digit', hour: '2-digit', minute: '2-digit', second: '2-digit',
  }).formatToParts(utc);
  const get = (t: string) => Number(parts.find((p) => p.type === t)?.value);
  const asUtc = Date.UTC(get('year'), get('month') - 1, get('day'), get('hour'), get('minute'), get('second'));
  return Math.round((asUtc - utc.getTime()) / 60000);
}

/** `date` (its calendar day) + "HH:mm" in `timeZone` → UTC ISO string. */
export function zonedToUtcIso(date: Date, time: string, timeZone: string): string {
  const [h, m] = (time || '00:00').split(':').map(Number);
  const wall = Date.UTC(date.getFullYear(), date.getMonth(), date.getDate(), h ?? 0, m ?? 0);
  let guess = wall;
  for (let i = 0; i < 2; i++) guess = wall - offsetMinutes(new Date(guess), timeZone) * 60000;
  return new Date(guess).toISOString();
}

/** UTC ISO → { date (local calendar date object for the picker), time "HH:mm" } in `timeZone`. */
export function utcToZoned(iso: string, timeZone: string): { date: Date; time: string } {
  const d = new Date(iso);
  const parts = new Intl.DateTimeFormat('en-CA', { timeZone, hourCycle: 'h23', year: 'numeric', month: '2-digit', day: '2-digit', hour: '2-digit', minute: '2-digit' }).formatToParts(d);
  const get = (t: string) => parts.find((p) => p.type === t)?.value ?? '00';
  return { date: new Date(Number(get('year')), Number(get('month')) - 1, Number(get('day'))), time: `${get('hour')}:${get('minute')}` };
}

export function browserTimeZone(): string {
  return Intl.DateTimeFormat().resolvedOptions().timeZone || 'UTC';
}

export function timeZones(): string[] {
  const fn = (Intl as unknown as { supportedValuesOf?: (k: string) => string[] }).supportedValuesOf;
  return fn ? fn('timeZone') : ['UTC', 'Asia/Kolkata', 'Europe/London', 'America/New_York'];
}
