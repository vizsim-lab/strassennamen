// Number and date formatting for the German interface (pure).

export const fmtInt = (n: number): string => n.toLocaleString("de-DE");

export function fmtLength(m: number): string {
  if (m < 1000) return `${Math.round(m)} m`;
  return `${(m / 1000).toLocaleString("de-DE", { minimumFractionDigits: 1, maximumFractionDigits: 1 })} km`;
}

export function fmtPercent(share: number): string {
  return `${(share * 100).toLocaleString("de-DE", { minimumFractionDigits: 1, maximumFractionDigits: 1 })} %`;
}

/** "2026-12-18T21:21:02Z" or "2026-12-18" -> "18.12.2026"; anything else unchanged. */
export function fmtDate(iso: string): string {
  const m = /^(\d{4})-(\d{2})-(\d{2})/.exec(iso);
  return m ? `${m[3]}.${m[2]}.${m[1]}` : iso;
}

export function fmtYears(born?: number, died?: number): string {
  const y = (v?: number) => (v === undefined ? "" : v < 0 ? `${-v} v. Chr.` : String(v));
  if (born === undefined && died === undefined) return "";
  return `${y(born)}–${y(died)}`;
}
