import {
  type CanvasSource,
  type GeoJSONSource,
  LngLatBounds,
  Map as MapLibre,
  type MapLayerMouseEvent,
  Marker,
  NavigationControl,
  Popup,
  setWorkerUrl,
} from "maplibre-gl";
import workerUrl from "maplibre-gl/dist/maplibre-gl-worker.mjs?url";
import "maplibre-gl/dist/maplibre-gl.css";
import { useEffect, useMemo, useRef, useState } from "react";
import { formatDayTime, formatDuration, formatTime } from "../lib/format";
import { CorridorHeatmap, type HeatmapLayer } from "../lib/heatmap";
import { RouteProgress } from "../lib/progress";
import { describeWeather, loadRuleNote, RISK, RISK_LEVELS } from "../lib/risk";
import type { Timeline } from "../lib/timeline";
import type { Checkpoint, CorridorForecast, Plan, Route } from "../lib/types";

// MapLibre cannot find its worker file on its own once the app is bundled.
setWorkerUrl(workerUrl);

const BASEMAP = "https://tiles.openfreemap.org/styles/positron";
const HEATMAP = "heatmap";
const LEVEL_COLOR = [
  "match",
  ["get", "level"],
  ...RISK_LEVELS.flatMap((level) => [level, RISK[level].color]),
  "#888888",
] as unknown as string;

interface Props {
  plan: Plan | null;
  forecast: CorridorForecast | null;
  layer: HeatmapLayer | null;
  selectedId: string | null;
  focus: Checkpoint | null;
  timeline: Timeline;
  onSelect: (id: string) => void;
}

type Features = GeoJSON.FeatureCollection;
const EMPTY: Features = { type: "FeatureCollection", features: [] };

function segmentFeatures(plan: Plan): Features {
  return {
    type: "FeatureCollection",
    features: plan.routes.flatMap((route) =>
      route.risk_segments.map((segment) => ({
        type: "Feature" as const,
        properties: { route: route.id, level: segment.level },
        geometry: { type: "LineString" as const, coordinates: segment.geometry },
      })),
    ),
  };
}

function checkpointFeatures(plan: Plan): Features {
  return {
    type: "FeatureCollection",
    features: plan.routes.flatMap((route) =>
      route.checkpoints.map((checkpoint, index) => ({
        type: "Feature" as const,
        properties: { route: route.id, level: checkpoint.level, index },
        geometry: { type: "Point" as const, coordinates: [checkpoint.lon, checkpoint.lat] },
      })),
    ),
  };
}

function element(className: string, ...children: (Node | string)[]): HTMLElement {
  const node = document.createElement("div");
  node.className = className;
  node.append(...children);
  return node;
}

function popupContent(route: Route, checkpoint: Checkpoint): HTMLElement {
  const badge = element("badge", RISK[checkpoint.level].label);
  badge.style.background = RISK[checkpoint.level].color;
  badge.style.color = RISK[checkpoint.level].text;
  const title = checkpoint.near ? `Near ${checkpoint.near}` : `Mile ${Math.round(checkpoint.mile)}`;
  const gust = checkpoint.gust_mph === null ? "" : `, gusts to ${Math.round(checkpoint.gust_mph)} mph`;
  const note = loadRuleNote(checkpoint);
  return element(
    "checkpoint-popup",
    element("popup-title", title),
    element("", `Route ${route.id}, mile ${Math.round(checkpoint.mile)}`),
    element("", `ETA ${formatDayTime(checkpoint.arrival)} ${checkpoint.timezone}`),
    element("", describeWeather(checkpoint) + gust),
    ...(note ? [element("", note)] : []),
    badge,
  );
}

export function MapView({ plan, forecast, layer, selectedId, focus, timeline, onSelect }: Props) {
  const container = useRef<HTMLDivElement>(null);
  const [map, setMap] = useState<MapLibre | null>(null);
  const popup = useRef<Popup | null>(null);
  const latest = useRef({ plan, onSelect });
  useEffect(() => {
    latest.current = { plan, onSelect };
  });

  const selected = plan?.routes.find((route) => route.id === selectedId) ?? null;
  const heatmap = useMemo(
    () => (plan && forecast ? new CorridorHeatmap(plan, forecast) : null),
    [plan, forecast],
  );

  // Create the map once, with every layer in place and empty.
  useEffect(() => {
    const instance = new MapLibre({
      container: container.current!,
      style: BASEMAP,
      center: [-96, 39.5],
      zoom: 3.6,
      attributionControl: { compact: true },
      dragRotate: false,
      pitchWithRotate: false,
    });
    instance.touchZoomRotate.disableRotation();
    instance.addControl(new NavigationControl({ showCompass: false }), "top-right");
    popup.current = new Popup({ closeButton: true, maxWidth: "300px", offset: 12 });

    instance.on("load", () => {
      // Routes go under the place names so the map stays readable.
      const firstLabel = instance.getStyle().layers.find((item) => item.type === "symbol")?.id;
      instance.addSource("segments", { type: "geojson", data: EMPTY });
      instance.addSource("checkpoints", { type: "geojson", data: EMPTY });
      const line = { "line-cap": "round", "line-join": "round" } as const;
      for (const kind of ["other", "selected"] as const) {
        const wide = kind === "selected";
        const filter = ["==", ["get", "route"], ""] as never;
        instance.addLayer(
          {
            id: `${kind}-casing`, type: "line", source: "segments", filter, layout: line,
            paint: { "line-color": wide ? "#14201c" : "#ffffff", "line-width": wide ? 9 : 6 },
          },
          firstLabel,
        ); // prettier-ignore
        instance.addLayer(
          {
            id: `${kind}-line`, type: "line", source: "segments", filter, layout: line,
            paint: { "line-color": LEVEL_COLOR, "line-width": wide ? 5.5 : 3.5 },
          },
          firstLabel,
        ); // prettier-ignore
        instance.addLayer({
          id: `${kind}-checkpoints`, type: "circle", source: "checkpoints", filter,
          paint: {
            "circle-color": LEVEL_COLOR,
            "circle-radius": ["interpolate", ["linear"], ["zoom"], 4, wide ? 2.2 : 1.5, 6, wide ? 5 : 3.5, 9, wide ? 8 : 6],
            "circle-stroke-color": wide ? "#14201c" : "#ffffff",
            "circle-stroke-width": ["interpolate", ["linear"], ["zoom"], 4, 0.6, 6, wide ? 1.8 : 1.2],
          },
        }); // prettier-ignore
      }

      const openCheckpoint = (event: MapLayerMouseEvent) => {
        const properties = event.features?.[0]?.properties;
        const route = latest.current.plan?.routes.find((item) => item.id === properties?.route);
        const checkpoint = route?.checkpoints[properties?.index as number];
        if (!route || !checkpoint) return;
        latest.current.onSelect(route.id);
        popup.current!
          .setLngLat([checkpoint.lon, checkpoint.lat])
          .setDOMContent(popupContent(route, checkpoint))
          .addTo(instance);
      };
      for (const id of ["other-checkpoints", "selected-checkpoints"]) instance.on("click", id, openCheckpoint);
      instance.on("click", "other-line", (event) => {
        const id = event.features?.[0]?.properties.route as string | undefined;
        if (id) latest.current.onSelect(id);
      });
      for (const id of ["other-line", "other-checkpoints", "selected-checkpoints"]) {
        instance.on("mouseenter", id, () => (instance.getCanvas().style.cursor = "pointer"));
        instance.on("mouseleave", id, () => (instance.getCanvas().style.cursor = ""));
      }
      setMap(instance);
    });
    return () => {
      setMap(null);
      instance.remove();
    };
  }, []);

  // New plan: show its lines and checkpoints and fit them on screen.
  useEffect(() => {
    if (!map) return;
    popup.current?.remove();
    map.getSource<GeoJSONSource>("segments")?.setData(plan ? segmentFeatures(plan) : EMPTY);
    map.getSource<GeoJSONSource>("checkpoints")?.setData(plan ? checkpointFeatures(plan) : EMPTY);
    if (!plan) return;
    const bounds = new LngLatBounds();
    plan.routes.forEach((route) => route.geometry.forEach((point) => bounds.extend(point)));
    const small = map.getContainer().clientWidth < 700;
    map.fitBounds(bounds, {
      padding: small ? 40 : { top: 70, bottom: 190, left: 70, right: 70 },
      duration: 700,
    });
  }, [map, plan]);

  // Start and finish pins, and a tag on every route.
  useEffect(() => {
    if (!map || !plan) return;
    const [first] = plan.routes;
    const pins = [first.geometry[0], first.geometry.at(-1)!].map((point, i) =>
      new Marker({ element: element("pin", i ? "Finish" : "Start") }).setLngLat(point).addTo(map),
    );
    return () => pins.forEach((pin) => pin.remove());
  }, [map, plan]);

  // Selection: bold line, truck, route tags and arrival times.
  useEffect(() => {
    if (!map || !plan || !selected) return;
    for (const part of ["casing", "line", "checkpoints"]) {
      map.setFilter(`selected-${part}`, ["==", ["get", "route"], selected.id]);
      map.setFilter(`other-${part}`, ["!=", ["get", "route"], selected.id]);
    }

    const tags = plan.routes.map((route, i) => {
      const button = document.createElement("button");
      button.className = `route-tag${route.id === selected.id ? " selected" : ""}`;
      button.textContent = `${route.id}  ${formatDuration(route.seconds)}`;
      button.style.setProperty("--level", RISK[route.summary.worst_level].color);
      button.addEventListener("click", () => latest.current.onSelect(route.id));
      // Different places along each route, so tags on nearby roads do not pile up.
      const position = new RouteProgress(route).positionAtMile(route.miles * (0.36 + 0.14 * i));
      return new Marker({ element: button, anchor: "bottom", offset: [0, -8] }).setLngLat(position).addTo(map);
    });

    const times = selected.checkpoints.slice(1, -1).map((checkpoint) =>
      new Marker({ element: element("eta", formatTime(checkpoint.arrival)), anchor: "top", offset: [0, 9] })
        .setLngLat([checkpoint.lon, checkpoint.lat])
        .addTo(map),
    );
    // Show as many arrival times as fit without touching each other or the route tags.
    const declutter = () => {
      const width = 74;
      const height = 26;
      const ends = [selected.geometry[0], selected.geometry.at(-1)!].map((point) => map.project(point));
      const above = tags.map((tag) => {
        const { x, y } = map.project(tag.getLngLat());
        return { x, y: y - 34 };
      });
      const taken = [...ends, ...above];
      for (const time of times) {
        const spot = map.project(time.getLngLat());
        const free = taken.every((o) => Math.abs(o.x - spot.x) > width || Math.abs(o.y - spot.y) > height);
        time.getElement().style.visibility = free ? "visible" : "hidden";
        if (free) taken.push(spot);
      }
    };
    declutter();
    map.on("zoom", declutter);

    const progress = new RouteProgress(selected);
    const truck = new Marker({ element: element("truck") }).setLngLat(progress.positionAt(timeline.get()));
    truck.getElement().innerHTML =
      '<svg viewBox="0 0 28 20" aria-hidden="true"><path d="M1 3h15v11H1zM17.500 7h5l4 4v3h-9z"/><circle cx="6" cy="15.500" r="2.500"/><circle cx="21" cy="15.500" r="2.500"/></svg>';
    truck.addTo(map);
    const stopMoving = timeline.subscribe(() => truck.setLngLat(progress.positionAt(timeline.get())));

    return () => {
      map.off("zoom", declutter);
      stopMoving();
      [...tags, ...times, truck].forEach((marker) => marker.remove());
    };
  }, [map, plan, selected, timeline]);

  // The heatmap picture. Redrawn only when the hour or layer changes, at most once per frame.
  useEffect(() => {
    if (!map || !heatmap || !layer) return;
    heatmap.draw(layer, timeline.get());
    map.addSource(HEATMAP, {
      type: "canvas",
      canvas: heatmap.canvas,
      coordinates: heatmap.corners,
      animate: false,
    });
    map.addLayer(
      { id: HEATMAP, type: "raster", source: HEATMAP, paint: { "raster-fade-duration": 0 } },
      "other-casing",
    );
    let frame = 0;
    const redraw = () => {
      if (frame) return;
      frame = requestAnimationFrame(() => {
        frame = 0;
        heatmap.draw(layer, timeline.get());
        // Playing for an instant is how MapLibre uploads a changed canvas exactly once.
        const source = map.getSource<CanvasSource>(HEATMAP);
        source?.play();
        source?.pause();
        map.triggerRepaint();
      });
    };
    const stop = timeline.subscribe(redraw);
    return () => {
      stop();
      cancelAnimationFrame(frame);
      if (map.getLayer(HEATMAP)) map.removeLayer(HEATMAP);
      if (map.getSource(HEATMAP)) map.removeSource(HEATMAP);
    };
  }, [map, heatmap, layer, timeline]);

  // A checkpoint picked in the list: go there and open its details.
  useEffect(() => {
    if (!map || !focus || !selected) return;
    const position: [number, number] = [focus.lon, focus.lat];
    map.easeTo({ center: position, zoom: Math.max(map.getZoom(), 7), duration: 600 });
    popup.current!.setLngLat(position).setDOMContent(popupContent(selected, focus)).addTo(map);
  }, [map, focus, selected]);

  return <div ref={container} className="map" role="region" aria-label="Route map" />;
}
