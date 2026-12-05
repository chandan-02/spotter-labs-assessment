export type Risk = 0 | 1 | 2 | 3 | 4;

export interface Checkpoint {
  lat: number;
  lon: number;
  mile: number;
  eta: string;
  risk: Risk;
  causes: string[];
  weather: { windMph: number; rainInHr: number; snowInHr: number };
}

export interface Route {
  id: string;
  name: string;
  distanceMiles: number;
  durationSeconds: number;
  arrival: string;
  checkpoints: Checkpoint[];
  segments: { miles: number; risk: Risk; geometry: [number, number][] }[];
  summary: {
    milesByRisk: Record<string, number>;
    averageRisk: number;
    eligible: boolean;
    worstRisk: Risk;
  };
  recommended: boolean;
}

export interface Assessment {
  mode: "demo" | "live";
  generatedAt: string;
  origin: { label: string; lat: number; lon: number };
  destination: { label: string; lat: number; lon: number };
  departure: string;
  loadLb: number;
  spacingMiles: number;
  routes: Route[];
  recommendedRouteId: string | null;
  recommendation: string;
  heatmap: {
    hours: string[];
    cells: {
      lat: number;
      lon: number;
      risks: (Risk | null)[];
      causes: string[][];
      conditions: ([number, number, number] | null)[];
    }[];
  };
  note: string;
}
