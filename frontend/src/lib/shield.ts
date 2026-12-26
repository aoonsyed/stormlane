export interface RoadSign {
  system: "I" | "US";
  number: string;
}

/** Split a route name such as "via I 80 and US 30" into the signs a driver looks for. */
export function roadSigns(name: string): RoadSign[] {
  return [...name.matchAll(/\b(I|US) (\d+)\b/g)].map(([, system, number]) => ({
    system: system as RoadSign["system"],
    number,
  }));
}
