/** The API sends times with the UTC offset of the place they belong to. These helpers show that
 *  place's wall clock time, never the time zone of the browser. */
function wallClock(iso: string): Date {
  return new Date(`${iso.slice(0, 16)}:00Z`);
}

const timeFormat = new Intl.DateTimeFormat("en-US", { hour: "numeric", minute: "2-digit", timeZone: "UTC" });
const dayFormat = new Intl.DateTimeFormat("en-US", { weekday: "short", timeZone: "UTC" });
const dateFormat = new Intl.DateTimeFormat("en-US", {
  weekday: "short",
  month: "short",
  day: "numeric",
  timeZone: "UTC",
});

export const formatTime = (iso: string) => timeFormat.format(wallClock(iso));
export const formatDayTime = (iso: string) => `${dayFormat.format(wallClock(iso))} ${formatTime(iso)}`;
export const formatDateTime = (iso: string) => `${dateFormat.format(wallClock(iso))}, ${formatTime(iso)}`;

/** The same offset as `iso`, moved forward by some hours. */
export function addHours(iso: string, hours: number): string {
  const moved = new Date(wallClock(iso).getTime() + hours * 3_600_000);
  return moved.toISOString().slice(0, 19) + iso.slice(19);
}

export function formatDuration(seconds: number): string {
  const minutes = Math.round(seconds / 60);
  const hours = Math.floor(minutes / 60);
  return hours ? `${hours} h ${minutes % 60} min` : `${minutes} min`;
}

export const formatMiles = (miles: number) =>
  `${miles < 10 ? miles.toFixed(1) : Math.round(miles).toLocaleString("en-US")} mi`;

/** Value for a datetime-local input: the next full hour on the clock in `timeZone`. */
export function nextHourIn(timeZone: string, now = new Date()): string {
  const parts = Object.fromEntries(
    new Intl.DateTimeFormat("en-CA", {
      timeZone,
      year: "numeric",
      month: "2-digit",
      day: "2-digit",
      hour: "2-digit",
      hourCycle: "h23",
    })
      .formatToParts(new Date(now.getTime() + 3_600_000))
      .map((part) => [part.type, part.value]),
  );
  return `${parts.year}-${parts.month}-${parts.day}T${parts.hour}:00`;
}

/** Short zone name such as "CST" for a wall clock value typed at that place. */
export function zoneName(timeZone: string, at = new Date()): string {
  const parts = new Intl.DateTimeFormat("en-US", { timeZone, timeZoneName: "short" }).formatToParts(at);
  return parts.find((part) => part.type === "timeZoneName")?.value ?? timeZone;
}
