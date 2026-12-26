/**
 * Turns hourly forecasts at scattered corridor points into a smooth picture.
 *
 * MapLibre's own heatmap layer shows density: more points means hotter. Weather needs the value
 * at each place instead, so this draws its own raster. All geometry work happens once, in the
 * constructor. Moving the slider only blends numbers and looks up colours, well under a
 * millisecond per frame, which is what keeps the animation smooth.
 */
import { RISK, RISK_LEVELS } from "./risk";
import type { Condition, CorridorForecast, LonLat, Plan } from "./types";

export type HeatmapLayer = "risk" | Condition;

const LONGEST_SIDE_PX = 260;
const NEIGHBOURS = 6;
const MILES_PER_DEGREE = 69;
const LUT_STEPS = 64; // colour steps per risk level
const KERNEL = 0.42; // smoothing width, as a share of the distance between cells
/** Drawn value for No Travel. Sitting mid level, not on its edge, keeps smoothing with calmer
 *  neighbours from painting a No Travel area as merely Severe. */
const NO_TRAVEL_INDEX = 4.5;

const toRadians = (degrees: number) => (degrees * Math.PI) / 180;
const mercatorY = (lat: number) => Math.log(Math.tan(Math.PI / 4 + toRadians(lat) / 2));
const inverseMercatorY = (y: number) => ((2 * Math.atan(Math.exp(y)) - Math.PI / 2) * 180) / Math.PI;

/** Risk level plus the fraction of the way to the next level, matching the API's risk index. */
export function toIndex(value: number, thresholds: number[]): number {
  let low = 0;
  for (let level = 0; level < thresholds.length; level++) {
    if (value < thresholds[level]) return level + (value - low) / (thresholds[level] - low);
    low = thresholds[level];
  }
  return thresholds.length;
}

/** RGBA for every risk index: flat colour within a level, a short blend into the next one. */
function buildColors(): Uint8ClampedArray {
  const rgb = RISK_LEVELS.map((level) => {
    const hex = Number.parseInt(RISK[level].color.slice(1), 16);
    return [hex >> 16, (hex >> 8) & 255, hex & 255];
  });
  const count = RISK_LEVELS.length * LUT_STEPS;
  const colors = new Uint8ClampedArray(count * 4);
  for (let i = 0; i < count; i++) {
    const index = i / LUT_STEPS;
    const level = Math.min(Math.floor(index), RISK_LEVELS.length - 1);
    const next = Math.min(level + 1, RISK_LEVELS.length - 1);
    const blend = Math.max(0, (index - level - 0.8) / 0.2);
    for (let channel = 0; channel < 3; channel++) {
      colors[i * 4 + channel] = rgb[level][channel] * (1 - blend) + rgb[next][channel] * blend;
    }
    colors[i * 4 + 3] = 255 * (index < 1 ? 0.2 + 0.42 * Math.max(0, index - 0.35) : 0.62 + 0.03 * level);
  }
  return colors;
}

const COLORS = buildColors();

export class CorridorHeatmap {
  readonly canvas: HTMLCanvasElement;
  /** Corner coordinates in the order MapLibre expects: top left, then clockwise. */
  readonly corners: [LonLat, LonLat, LonLat, LonLat];

  private readonly context: CanvasRenderingContext2D;
  private readonly image: ImageData;
  /** Pixels inside the corridor, and for each: opacity and its nearest cells with weights. */
  private readonly pixels: Uint32Array;
  private readonly opacity: Float32Array;
  private readonly neighbours: Uint16Array;
  private readonly weights: Float32Array;
  private readonly layers: Record<HeatmapLayer, Float32Array>;
  private readonly cellCount: number;
  private readonly hours: number;
  private readonly blended: Float32Array;

  constructor(plan: Plan, forecast: CorridorForecast) {
    const { cells, spacing_mi: spacing, reach_mi: reach } = plan.corridor;
    this.cellCount = cells.length;
    this.hours = forecast.values.risk[0].length - 1;
    this.blended = new Float32Array(cells.length);
    this.layers = {
      risk: this.pack(forecast.values.risk, (value) => value),
      wind: this.pack(forecast.values.wind, (value) => toIndex(value, forecast.thresholds.wind)),
      rain: this.pack(forecast.values.rain, (value) => toIndex(value, forecast.thresholds.rain)),
      snow: this.pack(forecast.values.snow, (value) => toIndex(value, forecast.thresholds.snow)),
    };

    const road = plan.routes.flatMap((route) => pointsAlong(route.geometry, route.geometry_miles, reach / 5));
    const lats = road.map(([, lat]) => lat);
    const lons = road.map(([lon]) => lon);
    const padLat = reach / MILES_PER_DEGREE;
    const south = Math.min(...lats) - padLat;
    const north = Math.max(...lats) + padLat;
    const padLon = padLat / Math.cos(toRadians(Math.max(Math.abs(south), Math.abs(north))));
    const west = Math.min(...lons) - padLon;
    const east = Math.max(...lons) + padLon;
    this.corners = [
      [west, north],
      [east, north],
      [east, south],
      [west, south],
    ];

    // Rows are evenly spaced in Mercator, the map's projection, so the picture lines up exactly.
    const top = mercatorY(north);
    const bottom = mercatorY(south);
    const aspect = toRadians(east - west) / (top - bottom);
    const width = Math.max(2, Math.round(aspect >= 1 ? LONGEST_SIDE_PX : LONGEST_SIDE_PX * aspect));
    const height = Math.max(2, Math.round(aspect >= 1 ? LONGEST_SIDE_PX / aspect : LONGEST_SIDE_PX));
    this.canvas = document.createElement("canvas");
    this.canvas.width = width;
    this.canvas.height = height;
    this.context = this.canvas.getContext("2d")!;
    this.image = this.context.createImageData(width, height);

    const pixels: number[] = [];
    const opacity: number[] = [];
    const neighbours: number[] = [];
    const weights: number[] = [];
    const nearest = new Int32Array(NEIGHBOURS);
    const nearestSquared = new Float64Array(NEIGHBOURS);
    const scale = 2 * (KERNEL * spacing) ** 2;
    for (let y = 0; y < height; y++) {
      const lat = inverseMercatorY(top - ((y + 0.5) / height) * (top - bottom));
      const milesPerLon = MILES_PER_DEGREE * Math.cos(toRadians(lat));
      for (let x = 0; x < width; x++) {
        const lon = west + ((x + 0.5) / width) * (east - west);
        let toRoad = Infinity;
        for (const [roadLon, roadLat] of road) {
          const dx = (lon - roadLon) * milesPerLon;
          const dy = (lat - roadLat) * MILES_PER_DEGREE;
          const squared = dx * dx + dy * dy;
          if (squared < toRoad) toRoad = squared;
        }
        toRoad = Math.sqrt(toRoad);
        if (toRoad >= reach) continue;

        // Keep the closest few cells, in order, with one pass over all of them.
        nearest.fill(0);
        nearestSquared.fill(Infinity);
        for (let i = 0; i < cells.length; i++) {
          const dx = (lon - cells[i][1]) * milesPerLon;
          const dy = (lat - cells[i][0]) * MILES_PER_DEGREE;
          const squared = dx * dx + dy * dy;
          let slot = NEIGHBOURS;
          while (slot > 0 && squared < nearestSquared[slot - 1]) slot--;
          if (slot === NEIGHBOURS) continue;
          nearest.copyWithin(slot + 1, slot, NEIGHBOURS - 1);
          nearestSquared.copyWithin(slot + 1, slot, NEIGHBOURS - 1);
          nearest[slot] = i;
          nearestSquared[slot] = squared;
        }
        // Gaussian weights, relative to the nearest cell so they never all round to zero.
        let sum = 0;
        for (let k = 0; k < NEIGHBOURS; k++) {
          const weight = Math.exp(-(nearestSquared[k] - nearestSquared[0]) / scale);
          sum += weight;
          neighbours.push(nearest[k]);
          weights.push(weight);
        }
        for (let k = weights.length - NEIGHBOURS; k < weights.length; k++) weights[k] /= sum;
        pixels.push(y * width + x);
        const edge = Math.min(1, (reach - toRoad) / (reach * 0.4));
        opacity.push(edge * edge * (3 - 2 * edge));
      }
    }
    this.pixels = Uint32Array.from(pixels);
    this.opacity = Float32Array.from(opacity);
    this.neighbours = Uint16Array.from(neighbours);
    this.weights = Float32Array.from(weights);
  }

  /** Store as [hour][cell], so one hour is one contiguous run. */
  private pack(series: number[][], convert: (value: number) => number): Float32Array {
    const packed = new Float32Array(series.length * (this.hours + 1));
    series.forEach((values, cell) =>
      values.forEach((value, hour) => {
        const index = convert(value);
        packed[hour * series.length + cell] = index >= 4 ? NO_TRAVEL_INDEX : index;
      }),
    );
    return packed;
  }

  /** Blend the two hours either side of `hour`, for every cell. */
  cellValues(layer: HeatmapLayer, hour: number): Float32Array {
    const clamped = Math.min(Math.max(hour, 0), this.hours);
    const before = Math.min(Math.floor(clamped), this.hours - 1);
    const fraction = clamped - before;
    const values = this.layers[layer];
    const a = before * this.cellCount;
    const b = a + this.cellCount;
    for (let i = 0; i < this.cellCount; i++) {
      this.blended[i] = values[a + i] * (1 - fraction) + values[b + i] * fraction;
    }
    return this.blended;
  }

  draw(layer: HeatmapLayer, hour: number): void {
    const cells = this.cellValues(layer, hour);
    const { data } = this.image;
    const { pixels, opacity, neighbours, weights } = this;
    const maxColor = COLORS.length / 4 - 1;
    for (let i = 0, n = 0; i < pixels.length; i++) {
      let index = 0;
      for (let k = 0; k < NEIGHBOURS; k++, n++) index += cells[neighbours[n]] * weights[n];
      const color = Math.min(maxColor, (index * LUT_STEPS) | 0) * 4;
      const target = pixels[i] * 4;
      data[target] = COLORS[color];
      data[target + 1] = COLORS[color + 1];
      data[target + 2] = COLORS[color + 2];
      data[target + 3] = COLORS[color + 3] * opacity[i];
    }
    this.context.putImageData(this.image, 0, 0);
  }
}

/** Points no more than `spacing` miles apart along a line, using the known mile of each vertex. */
export function pointsAlong(line: LonLat[], miles: number[], spacing: number): LonLat[] {
  const points: LonLat[] = [line[0]];
  for (let i = 1; i < line.length; i++) {
    const steps = Math.max(1, Math.ceil((miles[i] - miles[i - 1]) / spacing));
    for (let step = 1; step <= steps; step++) {
      const t = step / steps;
      points.push([
        line[i - 1][0] + (line[i][0] - line[i - 1][0]) * t,
        line[i - 1][1] + (line[i][1] - line[i - 1][1]) * t,
      ]);
    }
  }
  return points;
}
