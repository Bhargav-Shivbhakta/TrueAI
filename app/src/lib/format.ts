export const hours = (h: number): string => (Math.round(h * 10) / 10).toFixed(1).replace(/\.0$/, ".0");
export const money = (n: number): string => `$${n.toFixed(2).replace(/\.00$/, "")}`;
export function clockMs(sec: number): string {
  const s = Math.max(0, Math.floor(sec));
  return `${Math.floor(s / 60)}:${String(s % 60).padStart(2, "0")}`;
}
export function plural(n: number, one: string, many = one + "s"): string {
  return `${n} ${n === 1 ? one : many}`;
}
const num = (n: number): string => String(Math.round(n * 10) / 10);
/** "1 minute left": the minutes still to go, rounded up (59.9 s is "1 minute left"); "" once time is up. */
export function minutesLeftLabel(sec: number): string {
  if (sec <= 0) return "";
  return `${plural(Math.ceil(sec / 60), "minute")} left`;
}
export const secondsLabel = (s: number): string => `${num(s)} ${num(s) === "1" ? "second" : "seconds"}`;
export const hoursLeftLabel = (h: number): string => `${num(h)} ${num(h) === "1" ? "hour" : "hours"} left`;
const MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
/** "2027-01-07" -> "Jan 7, 2027" (no time zone shift: the date is read as written). */
export function dateLabel(iso: string): string {
  const m = /^(\d{4})-(\d{2})-(\d{2})/.exec(iso);
  return m ? `${MONTHS[Number(m[2]) - 1]} ${Number(m[3])}, ${m[1]}` : iso;
}
