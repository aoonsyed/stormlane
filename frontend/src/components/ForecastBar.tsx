import { useEffect, useState } from "react";
import { addHours, formatDayTime } from "../lib/format";
import type { HeatmapLayer } from "../lib/heatmap";
import { RISK, RISK_LEVELS } from "../lib/risk";
import { Timeline, useTimelineHour } from "../lib/timeline";

const LAYERS: { id: HeatmapLayer; label: string }[] = [
  { id: "risk", label: "Risk" },
  { id: "wind", label: "Wind" },
  { id: "rain", label: "Rain" },
  { id: "snow", label: "Snow" },
];
const HOURS_PER_SECOND = 4;

interface Props {
  timeline: Timeline;
  departure: string;
  ready: boolean;
  error: string | null;
  onRetry: () => void;
  layer: HeatmapLayer | null;
  onLayer: (layer: HeatmapLayer | null) => void;
}

export function ForecastBar({ timeline, departure, ready, error, onRetry, layer, onLayer }: Props) {
  const hour = useTimelineHour(timeline);
  const [playing, setPlaying] = useState(false);

  useEffect(() => {
    if (!playing) return;
    let frame = 0;
    let last = performance.now();
    const step = (now: number) => {
      // A background tab pauses frames; do not jump ahead when it returns.
      const elapsed = Math.min(now - last, 100) / 1000;
      last = now;
      timeline.set(timeline.get() + elapsed * HOURS_PER_SECOND);
      if (timeline.get() >= Timeline.END) setPlaying(false);
      else frame = requestAnimationFrame(step);
    };
    frame = requestAnimationFrame(step);
    return () => cancelAnimationFrame(frame);
  }, [playing, timeline]);

  const whole = Math.round(hour);
  return (
    <section className="forecast" aria-label="Weather heatmap">
      <div className="forecast-top">
        <div className="segmented" role="group" aria-label="Heatmap layer">
          {LAYERS.map(({ id, label }) => (
            <button key={id} aria-pressed={layer === id} onClick={() => onLayer(id)}>
              {label}
            </button>
          ))}
          <button aria-pressed={layer === null} onClick={() => onLayer(null)}>
            Off
          </button>
        </div>
        <ul className="legend" aria-label="Risk colours">
          {RISK_LEVELS.map((level) => (
            <li key={level}>
              <i style={{ background: RISK[level].color }} />
              {RISK[level].label}
            </li>
          ))}
        </ul>
      </div>
      <div className="forecast-slider">
        <button
          className="play"
          aria-label={playing ? "Pause the forecast" : "Play the forecast"}
          onClick={() => {
            if (!playing && timeline.get() >= Timeline.END) timeline.set(0);
            setPlaying(!playing);
          }}
        >
          <svg viewBox="0 0 20 20" aria-hidden="true">
            {playing ? <path d="M5 3h4v14H5zM11 3h4v14h-4z" /> : <path d="M5 2.500v15l12-7.500z" />}
          </svg>
        </button>
        <div className="slider">
          <input
            type="range"
            min={0}
            max={Timeline.END}
            step={0.25}
            value={hour}
            aria-label="Hours after departure"
            aria-valuetext={`${whole} hours after departure, ${formatDayTime(addHours(departure, whole))}`}
            onChange={(event) => {
              setPlaying(false);
              timeline.set(Number(event.target.value));
            }}
          />
          <div className="ticks" aria-hidden="true">
            {[0, 12, 24, 36, 48].map((tick) => (
              <span key={tick}>{tick ? `+${tick} h` : "Depart"}</span>
            ))}
          </div>
        </div>
        <output>
          <strong>+{whole} h</strong>
          <span>{formatDayTime(addHours(departure, whole))}</span>
        </output>
      </div>
      {error ? (
        <p className="forecast-status" role="alert">
          The heatmap could not load. {error} <button onClick={onRetry}>Try again</button>
        </p>
      ) : (
        !ready && <p className="forecast-status">Loading the 48 hour forecast…</p>
      )}
    </section>
  );
}
