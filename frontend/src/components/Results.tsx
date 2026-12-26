import type { Timeline } from "../lib/timeline";
import type { Checkpoint, Plan } from "../lib/types";
import { RoadShields } from "./RoadShields";
import { RouteCard } from "./RouteCard";

interface Props {
  plan: Plan;
  selectedId: string;
  timeline: Timeline;
  onSelect: (id: string) => void;
  onCheckpoint: (checkpoint: Checkpoint) => void;
}

export function Results({ plan, selectedId, timeline, onSelect, onCheckpoint }: Props) {
  const { recommendation } = plan;
  const best = plan.routes.find((route) => route.id === recommendation.route_id)!;
  const ranked = plan.routes.toSorted((a, b) => a.rank - b.rank);
  const fastest = Math.min(...plan.routes.map((route) => route.seconds));
  return (
    <section className="results" aria-label="Route comparison">
      <div className={`sign${recommendation.safe_to_travel ? "" : " unsafe"}`} role="status">
        <h2>
          {recommendation.safe_to_travel ? (
            <>
              Take route {best.id} <RoadShields name={best.name} />
            </>
          ) : (
            "Do not travel"
          )}
        </h2>
        <p>{recommendation.reason}</p>
      </div>
      {plan.simulated_storm && (
        <p className="notice">This plan uses a simulated storm, not the real forecast.</p>
      )}
      {plan.notices.map((notice) => (
        <p key={notice} className="notice">
          {notice}
        </p>
      ))}
      {ranked.map((route) => (
        <RouteCard
          key={route.id}
          route={route}
          recommended={recommendation.safe_to_travel && route.id === best.id}
          selected={route.id === selectedId}
          fastestSeconds={fastest}
          timeline={timeline}
          onSelect={() => onSelect(route.id)}
          onCheckpoint={onCheckpoint}
        />
      ))}
      <p className="sources">
        Weather: {plan.sources.weather}. Routes: {plan.sources.routing}, © OpenStreetMap contributors. Arrival
        times are driving time only, without rest stops.
      </p>
    </section>
  );
}
