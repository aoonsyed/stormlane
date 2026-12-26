import { RISK } from "../lib/risk";
import type { RiskLevel } from "../lib/types";

export function RiskBadge({ level }: { level: RiskLevel }) {
  const { label, color, text } = RISK[level];
  return (
    <span className="badge" style={{ background: color, color: text }}>
      {label}
    </span>
  );
}
