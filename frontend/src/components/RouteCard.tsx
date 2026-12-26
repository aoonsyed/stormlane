import { formatDateTime, formatDayTime, formatDuration, formatMiles } from "../lib/format";
import { describeWeather, loadRuleNote, RISK, RISK_LEVELS } from "../lib/risk";
import type { Timeline } from "../lib/timeline";
import type { Checkpoint, Route } from "../lib/types";
import { RiskBadge } from "./RiskBadge";
import { RiskStrip } from "./RiskStrip";
import { RoadShields } from "./RoadShields";

interface Props {
  route: Route;
  recommended: boolean;
  selected: boolean;
  fastestSeconds: number;
  timeline: Timeline;
  onSelect: () => void;
  onCheckpoint: (checkpoint: Checkpoint) => void;
}

export function RouteCard({
  route,
  recommended,
  selected,
  fastestSeconds,
  timeline,
  onSelect,
  onCheckpoint,
}: Props) {
  const { summary } = route;
  const slower = route.seconds - fastestSeconds;
  const levels = RISK_LEVELS.filter((level) => summary.miles_by_level[level] > 0).reverse();
  return (
    <article className={`route${selected ? " selected" : ""}`}>
      <button className="route-head" onClick={onSelect} aria-pressed={selected}>
        <span className="route-title">
          <span className="route-letter">{route.id}</span>
          <RoadShields name={route.name} />
          {recommended && <span className="tag">Recommended</span>}
        </span>
        <span className="route-numbers">
          <strong>{formatDuration(route.seconds)}</strong>
          <span>{formatMiles(route.miles)}</span>
          <span>{slower >= 60 ? `+${formatDuration(slower)}` : "Fastest"}</span>
        </span>
        <span className="route-arrival">Arrives {formatDateTime(route.arrival)}</span>
      </button>

      <RiskStrip route={route} timeline={timeline} />

      <dl className="levels">
        {levels.map((level) => (
          <div key={level}>
            <dt>
              <i style={{ background: RISK[level].color }} />
              {RISK[level].label}
            </dt>
            <dd>{formatMiles(summary.miles_by_level[level])}</dd>
          </div>
        ))}
        <div>
          <dt>Average risk</dt>
          <dd>{summary.average_risk.toFixed(2)} of 4</dd>
        </div>
      </dl>

      {selected && (
        <>
          <p className="worst">
            Worst on the way: wind {summary.max_wind_mph} mph, rain {summary.max_rain_in_hr.toFixed(2)} in/hr,
            snow {summary.max_snow_in_hr.toFixed(1)} in/hr
          </p>
          <ol className="checkpoints" aria-label={`Checkpoints on route ${route.id}`}>
            {route.checkpoints.map((checkpoint) => (
              <li key={checkpoint.mile}>
                <button onClick={() => onCheckpoint(checkpoint)}>
                  <span className="cp-mile">{Math.round(checkpoint.mile)} mi</span>
                  <span className="cp-main">
                    <strong>{checkpoint.near ?? "Open road"}</strong>
                    <span>
                      {formatDayTime(checkpoint.arrival)} {checkpoint.timezone}
                    </span>
                    <span>{describeWeather(checkpoint)}</span>
                    {checkpoint.load_adjusted && <span>{loadRuleNote(checkpoint)}</span>}
                  </span>
                  <RiskBadge level={checkpoint.level} />
                </button>
              </li>
            ))}
          </ol>
        </>
      )}
    </article>
  );
}
