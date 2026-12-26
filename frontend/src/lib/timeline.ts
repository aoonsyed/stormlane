import { useSyncExternalStore } from "react";

/**
 * The forecast hour, kept outside React state on purpose. It changes up to 60 times a second
 * during playback; the map, truck and slider subscribe directly, so the rest of the page
 * does not re-render on every frame.
 */
export class Timeline {
  static readonly END = 48;
  private hour = 0;
  private readonly listeners = new Set<() => void>();

  get = () => this.hour;

  set = (hour: number) => {
    this.hour = Math.min(Math.max(hour, 0), Timeline.END);
    this.listeners.forEach((listener) => listener());
  };

  subscribe = (listener: () => void) => {
    this.listeners.add(listener);
    return () => void this.listeners.delete(listener);
  };
}

export const useTimelineHour = (timeline: Timeline) => useSyncExternalStore(timeline.subscribe, timeline.get);
