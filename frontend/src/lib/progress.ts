import type { LonLat, Route } from "./types";

function interpolate(x: number, xs: number[], ys: number[]): number {
  if (x <= xs[0]) return ys[0];
  const last = xs.length - 1;
  if (x >= xs[last]) return ys[last];
  let low = 0;
  let high = last;
  while (high - low > 1) {
    const middle = (low + high) >> 1;
    if (xs[middle] <= x) low = middle;
    else high = middle;
  }
  const span = xs[high] - xs[low];
  return ys[low] + (span ? (x - xs[low]) / span : 0) * (ys[high] - ys[low]);
}

/** Where the truck is `hours` after departure. */
export class RouteProgress {
  private readonly hours: number[];
  private readonly miles: number[];
  private readonly lons: number[];
  private readonly lats: number[];

  constructor(private readonly route: Route) {
    const start = Date.parse(route.checkpoints[0].arrival);
    this.hours = route.checkpoints.map((c) => (Date.parse(c.arrival) - start) / 3_600_000);
    this.miles = route.checkpoints.map((c) => c.mile);
    this.lons = route.geometry.map(([lon]) => lon);
    this.lats = route.geometry.map(([, lat]) => lat);
  }

  mileAt(hours: number): number {
    return interpolate(hours, this.hours, this.miles);
  }

  positionAt(hours: number): LonLat {
    return this.positionAtMile(this.mileAt(hours));
  }

  positionAtMile(mile: number): LonLat {
    const marks = this.route.geometry_miles;
    return [interpolate(mile, marks, this.lons), interpolate(mile, marks, this.lats)];
  }
}
