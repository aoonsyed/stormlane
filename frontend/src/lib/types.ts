/** Shapes returned by the Django API. */

export type RiskLevel = "LOW" | "MODERATE" | "HIGH" | "SEVERE" | "NO_TRAVEL";
export type Condition = "wind" | "rain" | "snow";
export type LonLat = [number, number];

export interface Place {
  label: string;
  lat: number;
  lon: number;
  timezone: string;
}

export interface Checkpoint {
  mile: number;
  lat: number;
  lon: number;
  near: string | null;
  /** ISO time with the checkpoint's own UTC offset. */
  arrival: string;
  timezone: string;
  covers: [number, number];
  level: RiskLevel;
  drivers: Condition[];
  load_adjusted: boolean;
  wind_mph: number;
  gust_mph: number | null;
  rain_in_hr: number;
  snow_in_hr: number;
}

export interface Route {
  id: string;
  rank: number;
  name: string;
  miles: number;
  seconds: number;
  arrival: string;
  summary: {
    miles_by_level: Record<RiskLevel, number>;
    average_risk: number;
    worst_level: RiskLevel;
    max_wind_mph: number;
    max_rain_in_hr: number;
    max_snow_in_hr: number;
  };
  geometry: LonLat[];
  geometry_miles: number[];
  risk_segments: { level: RiskLevel; geometry: LonLat[] }[];
  checkpoints: Checkpoint[];
}

export interface SimulatedStorm {
  lat: number;
  lon: number;
  peak: number;
  radius_mi: number;
}

export interface Plan {
  departure: string;
  load_lb: number;
  interval_mi: number;
  recommendation: { route_id: string; safe_to_travel: boolean; reason: string };
  routes: Route[];
  corridor: { cells: [lat: number, lon: number][]; spacing_mi: number; reach_mi: number };
  simulated_storm: SimulatedStorm | null;
  sources: { routing: string; weather: string };
  notices: string[];
}

export interface CorridorForecast {
  start: string;
  source: string;
  thresholds: Record<Condition, number[]>;
  /** For each layer: one series of 49 hourly values per corridor cell. */
  values: Record<Condition | "risk", number[][]>;
}

export interface TripRequest {
  origin: Place;
  destination: Place;
  departureLocal: string;
  loadLb: number;
  intervalMi: number;
  simulateStorm: boolean;
}
