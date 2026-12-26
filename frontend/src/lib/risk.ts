import type { Checkpoint, Condition, RiskLevel } from "./types";

export const RISK_LEVELS: RiskLevel[] = ["LOW", "MODERATE", "HIGH", "SEVERE", "NO_TRAVEL"];

export const RISK: Record<RiskLevel, { label: string; color: string; text: string }> = {
  LOW: { label: "Low", color: "#2c9a68", text: "#ffffff" },
  MODERATE: { label: "Moderate", color: "#e9b90c", text: "#1b2421" },
  HIGH: { label: "High", color: "#ee7a1a", text: "#1b2421" },
  SEVERE: { label: "Severe", color: "#cf2434", text: "#ffffff" },
  NO_TRAVEL: { label: "No travel", color: "#54196b", text: "#ffffff" },
};

const UNITS: Record<Condition, (checkpoint: Checkpoint) => string> = {
  wind: (c) => `${Math.round(c.wind_mph)} mph wind`,
  rain: (c) => `${c.rain_in_hr.toFixed(2)} in/hr rain`,
  snow: (c) => `${c.snow_in_hr.toFixed(1)} in/hr snow`,
};

/** What the driver should know about a checkpoint, most important condition first. */
export function describeWeather(checkpoint: Checkpoint): string {
  const shown = new Set<Condition>(checkpoint.drivers);
  if (checkpoint.snow_in_hr >= 0.05) shown.add("snow");
  if (checkpoint.rain_in_hr >= 0.01) shown.add("rain");
  shown.add("wind");
  return [...shown].map((condition) => UNITS[condition](checkpoint)).join(", ");
}

/** Why the level is higher than the wind alone would make it. */
export function loadRuleNote(checkpoint: Checkpoint): string | null {
  if (!checkpoint.load_adjusted) return null;
  return checkpoint.level === "NO_TRAVEL"
    ? "Raised from Severe because the load is over 30,000 lb"
    : "Raised from High because the load is over 40,000 lb";
}
