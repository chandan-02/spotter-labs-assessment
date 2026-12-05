import { useEffect, useRef } from "react";
import L from "leaflet";
import { journeyAt } from "./journey";
import type { Assessment } from "./types";

export const riskColors = [
  "#2b8b70",
  "#d6a34d",
  "#e9803d",
  "#c84c42",
  "#642936",
] as const;

interface Props {
  assessment: Assessment | null;
  selectedRouteId: string | null;
  selectedCheckpoint: number | null;
  heatHour: number;
  showHeatmap: boolean;
  onSelectRoute: (id: string) => void;
  onSelectCheckpoint: (index: number) => void;
}

export default function MapView({
  assessment,
  selectedRouteId,
  selectedCheckpoint,
  heatHour,
  showHeatmap,
  onSelectRoute,
  onSelectCheckpoint,
}: Props) {
  const node = useRef<HTMLDivElement>(null);
  const map = useRef<L.Map | null>(null);
  const layers = useRef<L.LayerGroup | null>(null);
  const lastAssessment = useRef<Assessment | null>(null);
  const boundsRef = useRef<L.LatLngBounds | null>(null);

  useEffect(() => {
    if (!node.current || map.current) return;
    const instance = L.map(node.current, {
      zoomControl: false,
      preferCanvas: true,
    }).setView([31.6, -97.4], 7);
    L.control.zoom({ position: "bottomright" }).addTo(instance);
    L.tileLayer("https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png", {
      maxZoom: 18,
      attribution: "&copy; OpenStreetMap contributors",
    }).addTo(instance);
    map.current = instance;
    layers.current = L.layerGroup().addTo(instance);
    const observer = new ResizeObserver(() => {
      instance.invalidateSize({ pan: false });
      if (boundsRef.current)
        instance.fitBounds(boundsRef.current.pad(0.14), { animate: false });
    });
    observer.observe(node.current);
    setTimeout(() => instance.invalidateSize(), 150);
    return () => {
      observer.disconnect();
      instance.remove();
      map.current = null;
      layers.current = null;
    };
  }, []);

  useEffect(() => {
    const group = layers.current;
    const instance = map.current;
    if (!group || !instance || !assessment) return;
    group.clearLayers();

    if (showHeatmap) {
      assessment.heatmap.cells.forEach((cell) => {
        const risk = cell.risks[heatHour];
        if (risk === null || risk === 0) return;
        L.circle([cell.lat, cell.lon], {
          radius: 23000,
          stroke: false,
          fillColor: riskColors[risk],
          fillOpacity: risk === 4 ? 0.2 : 0.13,
          interactive: false,
        }).addTo(group);
      });
    }

    assessment.routes.forEach((route) => {
      route.segments.forEach((segment) => {
        L.polyline(segment.geometry, {
          color: "#ffffff",
          weight: 9,
          opacity: 0.85,
          interactive: false,
        }).addTo(group);
        L.polyline(segment.geometry, {
          color: "#71848c",
          weight: 5,
          opacity: 0.7,
          lineCap: "round",
        })
          .on("click", () => onSelectRoute(route.id))
          .bindTooltip(route.name, { sticky: true })
          .addTo(group);
      });
    });

    const selected = assessment.routes.find(
      (route) => route.id === selectedRouteId,
    );
    if (selected) {
      selected.segments.forEach((segment) => {
        L.polyline(segment.geometry, {
          color: "#ffffff",
          weight: 11,
          opacity: 1,
          interactive: false,
        }).addTo(group);
        L.polyline(segment.geometry, {
          color: riskColors[segment.risk],
          weight: 7,
          opacity: 0.95,
          lineCap: "round",
        })
          .bindTooltip(
            `${selected.name} · ${["Low", "Moderate", "High", "Severe", "No Travel"][segment.risk]}`,
            { sticky: true },
          )
          .addTo(group);
      });
    }

    assessment.routes.forEach((route) => {
      route.checkpoints.forEach((point, index) => {
        const active = route.id === selectedRouteId;
        L.circleMarker([point.lat, point.lon], {
          radius: active && selectedCheckpoint === index ? 8 : active ? 5 : 3,
          weight: active ? 2 : 1,
          color: "#ffffff",
          fillColor: riskColors[point.risk],
          fillOpacity: active ? 1 : 0.85,
        })
          .on("click", () => {
            onSelectRoute(route.id);
            onSelectCheckpoint(index);
          })
          .bindTooltip(
            `${route.name} · mile ${point.mile} · ${["Low", "Moderate", "High", "Severe", "No Travel"][point.risk]}`,
            { sticky: true },
          )
          .addTo(group);
      });
    });

    const endpoint = (
      lat: number,
      lon: number,
      letter: string,
      name: string,
    ) => {
      const icon = document.createElement("div");
      const badge = document.createElement("span");
      badge.className = "endpoint-badge";
      badge.textContent = letter;
      const label = document.createElement("span");
      label.className = "endpoint-name";
      label.textContent = name;
      icon.append(badge, label);
      L.marker([lat, lon], {
        icon: L.divIcon({
          className: `endpoint-icon endpoint-${letter === "A" ? "origin" : "destination"}`,
          html: icon,
          iconSize: [30, 30],
          iconAnchor: [15, 15],
        }),
      }).addTo(group);
    };
    endpoint(
      assessment.origin.lat,
      assessment.origin.lon,
      "A",
      `Origin: ${assessment.origin.label}`,
    );
    endpoint(
      assessment.destination.lat,
      assessment.destination.lon,
      "B",
      `Destination: ${assessment.destination.label}`,
    );

    if (selected) {
      const journey = journeyAt(selected, assessment.heatmap.hours[heatHour]);
      if (journey?.phase === "traveling") {
        L.marker(journey.position, {
          icon: L.divIcon({
            className: "journey-icon",
            html: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M2 6h12v10H2zM14 9h4l4 4v3h-8z"/><circle cx="6" cy="17" r="2"/><circle cx="18" cy="17" r="2"/></svg>',
            iconSize: [38, 30],
            iconAnchor: [19, 15],
          }),
          title: `${selected.name} journey position`,
          zIndexOffset: 1000,
        })
          .bindTooltip(`${selected.name} · mile ${Math.round(journey.mile)}`)
          .addTo(group);
      }
    }

    if (lastAssessment.current !== assessment) {
      const bounds = L.latLngBounds(
        assessment.routes.flatMap((route) =>
          route.segments.flatMap((segment) =>
            segment.geometry.map((point) => L.latLng(point[0], point[1])),
          ),
        ),
      );
      boundsRef.current = bounds;
      instance.invalidateSize({ pan: false });
      instance.fitBounds(bounds.pad(0.14), { animate: false });
      lastAssessment.current = assessment;
    }
  }, [
    assessment,
    selectedRouteId,
    selectedCheckpoint,
    heatHour,
    showHeatmap,
    onSelectRoute,
    onSelectCheckpoint,
  ]);

  return (
    <div
      className="map-canvas"
      ref={node}
      role="img"
      aria-label={
        assessment
          ? `Map showing routes from ${assessment.origin.label} to ${assessment.destination.label}, weather risk checkpoints, and the selected route's ETA journey`
          : "Map showing route options and weather risk checkpoints"
      }
    />
  );
}
