import { lazy, Suspense, useState } from "react";
import { ForecastBar } from "./components/ForecastBar";
import { MapBoundary } from "./components/MapBoundary";
import { Results } from "./components/Results";
import { TripForm } from "./components/TripForm";
import { useTripPlan } from "./hooks/useTripPlan";
import type { HeatmapLayer } from "./lib/heatmap";
import { Timeline } from "./lib/timeline";
import type { Checkpoint, TripRequest } from "./lib/types";

// The map library is most of the download. Loading it separately lets the form appear at once.
const MapView = lazy(() => import("./components/MapView").then((module) => ({ default: module.MapView })));

export function App() {
  const { plan, forecast, loading, error, heatmapError, submit, retryHeatmap } = useTripPlan();
  const [timeline] = useState(() => new Timeline());
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [focus, setFocus] = useState<Checkpoint | null>(null);
  const [layer, setLayer] = useState<HeatmapLayer | null>("risk");

  function select(id: string) {
    setSelectedId(id);
    setFocus(null);
  }

  async function planTrip(trip: TripRequest) {
    const result = await submit(trip);
    if (!result) return;
    timeline.set(0);
    select(result.recommendation.route_id);
  }

  return (
    <div className="app">
      <aside className="panel">
        <header className="brand">
          <img src="/favicon.svg" alt="" width="36" height="36" />
          <div>
            <h1>Stormlane</h1>
            <p>Truck routes ranked by the weather you will meet</p>
          </div>
        </header>
        <TripForm loading={loading} error={error} onSubmit={planTrip} />
        {plan && selectedId && (
          <Results
            plan={plan}
            selectedId={selectedId}
            timeline={timeline}
            onSelect={select}
            onCheckpoint={setFocus}
          />
        )}
      </aside>
      <main className="stage" aria-busy={loading}>
        <MapBoundary>
          <Suspense fallback={null}>
            <MapView
              plan={plan}
              forecast={forecast}
              layer={layer}
              selectedId={selectedId}
              focus={focus}
              timeline={timeline}
              onSelect={select}
            />
          </Suspense>
        </MapBoundary>
        {plan && (
          <ForecastBar
            timeline={timeline}
            departure={plan.departure}
            ready={forecast !== null}
            error={heatmapError}
            onRetry={retryHeatmap}
            layer={layer}
            onLayer={setLayer}
          />
        )}
      </main>
    </div>
  );
}
