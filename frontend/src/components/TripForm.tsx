import { useState } from "react";
import { nextHourIn, zoneName } from "../lib/format";
import type { Place, TripRequest } from "../lib/types";
import { PlaceInput } from "./PlaceInput";

const CHICAGO: Place = { label: "Chicago, IL", lat: 41.85, lon: -87.6501, timezone: "America/Chicago" };
const DENVER: Place = { label: "Denver, CO", lat: 39.7392, lon: -104.9847, timezone: "America/Denver" };
const INTERVALS = [10, 25, 50];
const MAX_LOAD_LB = 80_000;

interface Props {
  loading: boolean;
  error: string | null;
  onSubmit: (trip: TripRequest) => void;
}

export function TripForm({ loading, error, onSubmit }: Props) {
  const [origin, setOrigin] = useState<Place | null>(CHICAGO);
  const [destination, setDestination] = useState<Place | null>(DENVER);
  const [departure, setDeparture] = useState(() => nextHourIn(CHICAGO.timezone));
  const [departureEdited, setDepartureEdited] = useState(false);
  const [load, setLoad] = useState("42000");
  const [intervalMi, setIntervalMi] = useState(25);
  const [simulateStorm, setSimulateStorm] = useState(false);
  const [problem, setProblem] = useState<string | null>(null);

  function changeOrigin(place: Place | null) {
    setOrigin(place);
    // Until the driver picks a time, keep "leave in the next hour" true for the new time zone.
    if (place && !departureEdited) setDeparture(nextHourIn(place.timezone));
  }

  function submit(event: React.FormEvent) {
    event.preventDefault();
    const loadLb = Number(load);
    const found =
      (!origin && "Choose a starting place from the list.") ||
      (!destination && "Choose a destination from the list.") ||
      (!departure && "Choose a departure date and time.") ||
      ((load.trim() === "" || !Number.isFinite(loadLb) || loadLb < 0) && "Enter the load weight in pounds.") ||
      (loadLb > MAX_LOAD_LB && "Load weight must be 80,000 lb or less.") ||
      null;
    setProblem(found);
    if (found || !origin || !destination) return;
    onSubmit({ origin, destination, departureLocal: departure, loadLb, intervalMi, simulateStorm });
  }

  const zone = origin ? zoneName(origin.timezone, departure ? new Date(departure) : undefined) : null;
  const message = problem ?? error;
  return (
    <form className="trip-form" onSubmit={submit} noValidate>
      <div className="places">
        <PlaceInput label="From" value={origin} onChange={changeOrigin} />
        <PlaceInput label="To" value={destination} onChange={setDestination} />
        <button
          type="button"
          className="swap"
          aria-label="Swap start and destination"
          title="Swap start and destination"
          onClick={() => {
            changeOrigin(destination);
            setDestination(origin);
          }}
        >
          <svg viewBox="0 0 20 20" aria-hidden="true">
            <path d="M6 3v13m0 0-3-3m3 3 3-3M14 17V4m0 0-3 3m3-3 3 3" />
          </svg>
        </button>
      </div>

      <div className="row">
        <div className="field">
          <label htmlFor="departure">Departure{zone && ` (${zone})`}</label>
          <input
            id="departure"
            type="datetime-local"
            value={departure}
            onChange={(event) => {
              setDeparture(event.target.value);
              setDepartureEdited(true);
            }}
          />
        </div>
        <div className="field load">
          <label htmlFor="load">Load (lb)</label>
          <input
            id="load"
            type="number"
            inputMode="numeric"
            min={0}
            max={MAX_LOAD_LB}
            step={500}
            value={load}
            onChange={(event) => setLoad(event.target.value)}
          />
        </div>
      </div>

      <div className="row options">
        <fieldset className="segmented">
          <legend>Check weather every</legend>
          {INTERVALS.map((miles) => (
            <label key={miles}>
              <input
                type="radio"
                name="interval"
                checked={intervalMi === miles}
                onChange={() => setIntervalMi(miles)}
              />
              <span>{miles} mi</span>
            </label>
          ))}
        </fieldset>
        <label className="check">
          <input
            type="checkbox"
            checked={simulateStorm}
            onChange={(event) => setSimulateStorm(event.target.checked)}
          />
          <span>Simulate a storm</span>
        </label>
      </div>

      {message && (
        <p className="error" role="alert">
          {message}
        </p>
      )}
      <button className="primary" disabled={loading}>
        {loading ? "Checking routes and weather…" : "Compare routes"}
      </button>
    </form>
  );
}
