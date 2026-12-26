import type { CorridorForecast, Place, Plan, TripRequest } from "./types";

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  let response: Response;
  try {
    response = await fetch(`/api/${path}`, init);
  } catch (error) {
    if (error instanceof DOMException && error.name === "AbortError") throw error;
    throw new Error("Could not reach the server. Check your connection and try again.", { cause: error });
  }
  const body = await response.json().catch(() => null);
  if (!response.ok || body === null) {
    throw new Error(body?.error ?? "Something went wrong on the server. Please try again.");
  }
  return body as T;
}

function post<T>(path: string, body: unknown, signal: AbortSignal): Promise<T> {
  return request<T>(path, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
    signal,
  });
}

export async function searchPlaces(query: string, address: boolean, signal: AbortSignal): Promise<Place[]> {
  const params = new URLSearchParams({ q: query });
  if (address) params.set("address", "1");
  return (await request<{ places: Place[] }>(`places?${params}`, { signal })).places;
}

export function fetchPlan(trip: TripRequest, signal: AbortSignal): Promise<Plan> {
  const point = ({ lat, lon }: Place) => ({ lat, lon });
  return post<Plan>(
    "plan",
    {
      origin: point(trip.origin),
      destination: point(trip.destination),
      departure_local: trip.departureLocal,
      load_lb: trip.loadLb,
      interval_mi: trip.intervalMi,
      simulate_storm: trip.simulateStorm,
    },
    signal,
  );
}

export function fetchCorridor(plan: Plan, signal: AbortSignal): Promise<CorridorForecast> {
  return post<CorridorForecast>(
    "corridor",
    {
      cells: plan.corridor.cells,
      departure: plan.departure,
      load_lb: plan.load_lb,
      simulated_storm: plan.simulated_storm,
    },
    signal,
  );
}
