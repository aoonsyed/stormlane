import { useEffect, useMemo, useRef } from "react";
import { formatMiles } from "../lib/format";
import { RouteProgress } from "../lib/progress";
import { RISK } from "../lib/risk";
import type { Timeline } from "../lib/timeline";
import type { Route } from "../lib/types";

/** The whole drive as one bar, origin on the left, coloured by the risk met at each mile. */
export function RiskStrip({ route, timeline }: { route: Route; timeline: Timeline }) {
  const truck = useRef<HTMLSpanElement>(null);
  const progress = useMemo(() => new RouteProgress(route), [route]);

  useEffect(() => {
    const move = () => {
      if (truck.current) {
        truck.current.style.left = `${(100 * progress.mileAt(timeline.get())) / route.miles}%`;
      }
    };
    move();
    return timeline.subscribe(move);
  }, [progress, route, timeline]);

  const summary = Object.entries(route.summary.miles_by_level)
    .filter(([, miles]) => miles > 0)
    .map(([level, miles]) => `${formatMiles(miles)} ${RISK[level as keyof typeof RISK].label}`)
    .join(", ");

  return (
    <div className="strip" role="img" aria-label={`Risk along the route: ${summary}`}>
      {route.checkpoints.map((checkpoint) => (
        <span
          key={checkpoint.mile}
          style={{
            flexGrow: checkpoint.covers[1] - checkpoint.covers[0],
            background: RISK[checkpoint.level].color,
          }}
        />
      ))}
      <span ref={truck} className="strip-truck" />
    </div>
  );
}
