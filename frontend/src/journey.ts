import type { Route } from "./types";

export interface JourneyPosition {
  phase: "before" | "traveling" | "arrived";
  mile: number;
  position: [number, number];
}

function distanceMeters(start: [number, number], end: [number, number]) {
  const radians = Math.PI / 180;
  const latDifference = (end[0] - start[0]) * radians;
  const lonDifference = (end[1] - start[1]) * radians;
  const arc =
    Math.sin(latDifference / 2) ** 2 +
    Math.cos(start[0] * radians) *
      Math.cos(end[0] * radians) *
      Math.sin(lonDifference / 2) ** 2;
  return 12742000 * Math.asin(Math.sqrt(arc));
}

function pointAlong(geometry: [number, number][], fraction: number) {
  if (geometry.length === 0) return null;
  if (geometry.length === 1) return geometry[0];
  const lengths = geometry
    .slice(1)
    .map((point, index) => distanceMeters(geometry[index], point));
  const total = lengths.reduce((sum, length) => sum + length, 0);
  let remaining = total * fraction;
  for (let index = 0; index < lengths.length; index += 1) {
    if (remaining <= lengths[index] || index === lengths.length - 1) {
      const ratio = lengths[index] ? remaining / lengths[index] : 0;
      return [
        geometry[index][0] +
          (geometry[index + 1][0] - geometry[index][0]) * ratio,
        geometry[index][1] +
          (geometry[index + 1][1] - geometry[index][1]) * ratio,
      ] as [number, number];
    }
    remaining -= lengths[index];
  }
  return geometry[geometry.length - 1];
}

export function journeyAt(
  route: Route,
  instant: string,
): JourneyPosition | null {
  const points = route.checkpoints;
  if (!points.length) return null;
  const time = new Date(instant).getTime();
  const first = points[0];
  const last = points[points.length - 1];
  if (time < new Date(first.eta).getTime()) {
    return { phase: "before", mile: 0, position: [first.lat, first.lon] };
  }
  if (time >= new Date(last.eta).getTime()) {
    return {
      phase: "arrived",
      mile: last.mile,
      position: [last.lat, last.lon],
    };
  }
  for (let index = 0; index < points.length - 1; index += 1) {
    const start = points[index];
    const end = points[index + 1];
    const startTime = new Date(start.eta).getTime();
    const endTime = new Date(end.eta).getTime();
    if (time <= endTime) {
      const fraction =
        endTime === startTime ? 0 : (time - startTime) / (endTime - startTime);
      return {
        phase: "traveling",
        mile: start.mile + (end.mile - start.mile) * fraction,
        position: pointAlong(
          route.segments[index]?.geometry ?? [],
          fraction,
        ) ?? [
          start.lat + (end.lat - start.lat) * fraction,
          start.lon + (end.lon - start.lon) * fraction,
        ],
      };
    }
  }
  return null;
}
