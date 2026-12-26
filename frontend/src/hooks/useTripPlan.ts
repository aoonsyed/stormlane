import { useCallback, useEffect, useRef, useState } from "react";
import { fetchCorridor, fetchPlan } from "../lib/api";
import type { CorridorForecast, Plan, TripRequest } from "../lib/types";

const isAbort = (error: unknown) => error instanceof DOMException && error.name === "AbortError";
const messageOf = (error: unknown) => (error instanceof Error ? error.message : "Something went wrong.");

/** Loads routes first, then the heatmap, so the driver sees the answer without waiting for both. */
export function useTripPlan() {
  const [plan, setPlan] = useState<Plan | null>(null);
  const [forecast, setForecast] = useState<CorridorForecast | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [heatmapError, setHeatmapError] = useState<string | null>(null);
  const running = useRef<AbortController | null>(null);

  const loadCorridor = useCallback(async (target: Plan, signal: AbortSignal) => {
    setHeatmapError(null);
    try {
      setForecast(await fetchCorridor(target, signal));
    } catch (reason) {
      if (!isAbort(reason)) setHeatmapError(messageOf(reason));
    }
  }, []);

  const submit = useCallback(
    async (trip: TripRequest): Promise<Plan | null> => {
      running.current?.abort();
      const controller = new AbortController();
      running.current = controller;
      setLoading(true);
      setError(null);
      try {
        const result = await fetchPlan(trip, controller.signal);
        setForecast(null);
        setPlan(result);
        void loadCorridor(result, controller.signal);
        return result;
      } catch (reason) {
        if (!isAbort(reason)) setError(messageOf(reason));
        return null;
      } finally {
        if (running.current === controller) setLoading(false);
      }
    },
    [loadCorridor],
  );

  const retryHeatmap = useCallback(() => {
    if (plan && running.current) void loadCorridor(plan, running.current.signal);
  }, [plan, loadCorridor]);

  useEffect(() => () => running.current?.abort(), []);

  return { plan, forecast, loading, error, heatmapError, submit, retryHeatmap };
}
