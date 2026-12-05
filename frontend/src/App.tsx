import {
  useCallback,
  useEffect,
  useId,
  useMemo,
  useRef,
  useState,
  type FormEvent,
  type ReactNode,
} from "react";
import MapView, { riskColors } from "./MapView";
import { journeyAt } from "./journey";
import type { Assessment, Risk, Route } from "./types";

const API = (import.meta.env.VITE_API_BASE_URL as string | undefined) ?? "";
const riskNames = ["Low", "Moderate", "High", "Severe", "No Travel"] as const;
const zone = Intl.DateTimeFormat().resolvedOptions().timeZone;

function initialDeparture() {
  const date = new Date(Date.now() + 2 * 3600_000);
  const local = new Date(date.getTime() - date.getTimezoneOffset() * 60_000);
  return local.toISOString().slice(0, 16);
}

function formatTime(value: string) {
  return new Intl.DateTimeFormat("en-US", {
    weekday: "short",
    hour: "numeric",
    minute: "2-digit",
    timeZone: zone,
  }).format(new Date(value));
}

function formatHour(value: string) {
  return new Intl.DateTimeFormat("en-US", {
    weekday: "short",
    hour: "numeric",
    minute: "2-digit",
    timeZone: zone,
  }).format(new Date(value));
}

function formatCauses(causes: string[]) {
  return causes.length ? causes.join(" + ") : "—";
}

function formatCondition(
  value: number | undefined,
  unit: string,
  decimals: number,
) {
  return value === undefined ? "—" : `${value.toFixed(decimals)} ${unit}`;
}

function duration(value: number) {
  const hours = Math.floor(value / 3600);
  const minutes = Math.round((value % 3600) / 60);
  return `${hours}h ${minutes.toString().padStart(2, "0")}m`;
}

function extendsBeyondForecast(route: Route, forecastEnd: string) {
  return new Date(route.arrival).getTime() > new Date(forecastEnd).getTime();
}

function Icon({
  name,
  size = 18,
}: {
  name:
    | "route"
    | "clock"
    | "weight"
    | "weather"
    | "chevron"
    | "refresh"
    | "info"
    | "location"
    | "close";
  size?: number;
}) {
  const paths: Record<typeof name, ReactNode> = {
    route: (
      <>
        <circle cx="5" cy="5" r="2" />
        <circle cx="19" cy="19" r="2" />
        <path d="M7 5h7a5 5 0 0 1 0 10h-4a4 4 0 0 0-4 4" />
      </>
    ),
    clock: (
      <>
        <circle cx="12" cy="12" r="9" />
        <path d="M12 7v5l3 2" />
      </>
    ),
    weight: (
      <>
        <path d="M5 9h14l2 11H3L5 9Z" />
        <path d="M9 9a3 3 0 0 1 6 0" />
      </>
    ),
    weather: (
      <>
        <path d="M4 14a4 4 0 0 1 4-4 5 5 0 0 1 9-1 4 4 0 0 1 3 7H6" />
        <path d="m9 19-1 2m5-2-1 2m5-2-1 2" />
      </>
    ),
    chevron: <path d="m9 6 6 6-6 6" />,
    refresh: (
      <>
        <path d="M20 7v5h-5" />
        <path d="M4 17v-5h5" />
        <path d="M5.5 9a7 7 0 0 1 12-2L20 12M4 12l2.5 5a7 7 0 0 0 12-2" />
      </>
    ),
    info: (
      <>
        <circle cx="12" cy="12" r="9" />
        <path d="M12 11v5m0-8h.01" />
      </>
    ),
    location: (
      <>
        <path d="M20 10c0 5-8 11-8 11S4 15 4 10a8 8 0 1 1 16 0Z" />
        <circle cx="12" cy="10" r="2.5" />
      </>
    ),
    close: <path d="M6 6l12 12M18 6 6 18" />,
  };
  return (
    <svg
      width={size}
      height={size}
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth="1.8"
      strokeLinecap="round"
      strokeLinejoin="round"
      aria-hidden="true"
    >
      {paths[name]}
    </svg>
  );
}

function RiskPill({ risk }: { risk: Risk }) {
  return (
    <span className={`risk-pill risk-${risk}`}>
      <span className="risk-dot" />
      {riskNames[risk]}
    </span>
  );
}

function RouteCard({
  route,
  active,
  beyondForecast,
  onClick,
}: {
  route: Route;
  active: boolean;
  beyondForecast: boolean;
  onClick: () => void;
}) {
  const miles = route.summary.milesByRisk;
  return (
    <button
      className={`route-card ${active ? "active" : ""}`}
      onClick={onClick}
      aria-pressed={active}
      type="button"
    >
      <div className="route-card-top">
        <div className="route-title-line">
          <strong>{route.name}</strong>
          {route.recommended && (
            <span className="recommended-tag">Recommended</span>
          )}
        </div>
        <Icon name="chevron" size={17} />
      </div>
      <div className="route-card-metrics">
        <span>
          <Icon name="clock" size={15} />
          {duration(route.durationSeconds)}
        </span>
        <span>{Math.round(route.distanceMiles)} mi</span>
      </div>
      <div className="risk-track" aria-label="Route miles by risk level">
        {riskNames.map(
          (name, index) =>
            miles[name] > 0 && (
              <span
                key={name}
                style={{
                  width: `${(miles[name] / route.distanceMiles) * 100}%`,
                  backgroundColor: riskColors[index],
                }}
              />
            ),
        )}
      </div>
      <div className="route-card-bottom">
        <RiskPill risk={route.summary.worstRisk} />
        <span>
          {miles["No Travel"] > 0
            ? `${miles["No Travel"]} no-travel mi`
            : `${miles["Severe"]} severe mi · ${miles["High"]} high mi`}
        </span>
      </div>
      {beyondForecast && (
        <span className="route-forecast-warning">
          <Icon name="info" size={14} /> Past verified 48h forecast
        </span>
      )}
    </button>
  );
}

function LocationField({
  label,
  marker,
  value,
  onChange,
  suggestionsEnabled,
}: {
  label: string;
  marker: "start" | "end";
  value: string;
  onChange: (value: string) => void;
  suggestionsEnabled: boolean;
}) {
  const listId = useId();
  const [editing, setEditing] = useState(false);
  const [suggestions, setSuggestions] = useState<string[]>([]);
  const [highlighted, setHighlighted] = useState(0);
  const [searching, setSearching] = useState(false);
  const [suggestionError, setSuggestionError] = useState(false);
  const [noResults, setNoResults] = useState(false);
  const query = value.trim();

  useEffect(() => {
    if (!editing || !suggestionsEnabled || query.length < 2) {
      setSearching(false);
      setNoResults(false);
      return;
    }

    const controller = new AbortController();
    const timer = window.setTimeout(async () => {
      setSearching(true);
      setSuggestionError(false);
      try {
        const response = await fetch(
          `${API}/api/locations/suggest?q=${encodeURIComponent(query)}`,
          { signal: controller.signal },
        );
        if (!response.ok) throw new Error("Suggestions unavailable");
        const body = (await response.json()) as { items?: unknown };
        if (!controller.signal.aborted) {
          const items = Array.isArray(body.items)
            ? body.items.filter(
                (item): item is string => typeof item === "string",
              )
            : [];
          setSuggestions(items);
          setNoResults(items.length === 0);
          setHighlighted(0);
        }
      } catch {
        if (!controller.signal.aborted) {
          setSuggestions([]);
          setSuggestionError(true);
          setNoResults(false);
        }
      } finally {
        if (!controller.signal.aborted) setSearching(false);
      }
    }, 250);

    return () => {
      window.clearTimeout(timer);
      controller.abort();
    };
  }, [editing, query, suggestionsEnabled]);

  const showMenu = editing && suggestionsEnabled && query.length >= 2;

  function selectSuggestion(suggestion: string) {
    onChange(suggestion);
    setSuggestions([]);
    setEditing(false);
  }

  return (
    <div
      className="location-field"
      onBlur={(event) => {
        if (!event.currentTarget.contains(event.relatedTarget))
          setEditing(false);
      }}
    >
      <label>
        <span>{label}</span>
        <div className="input-shell">
          <span className={`input-marker ${marker}`}>
            {marker === "start" ? "A" : "B"}
          </span>
          <input
            value={value}
            onChange={(event) => {
              onChange(event.target.value);
              setSuggestions([]);
              setSuggestionError(false);
              setNoResults(false);
              setEditing(true);
            }}
            onKeyDown={(event) => {
              if (!showMenu || !suggestions.length) return;
              if (event.key === "ArrowDown") {
                event.preventDefault();
                setHighlighted((index) => (index + 1) % suggestions.length);
              } else if (event.key === "ArrowUp") {
                event.preventDefault();
                setHighlighted(
                  (index) =>
                    (index - 1 + suggestions.length) % suggestions.length,
                );
              } else if (event.key === "Enter") {
                event.preventDefault();
                selectSuggestion(suggestions[highlighted]);
              } else if (event.key === "Escape") {
                setEditing(false);
              }
            }}
            onFocus={() => setEditing(true)}
            autoComplete="off"
            role="combobox"
            aria-autocomplete="list"
            aria-expanded={showMenu && suggestions.length > 0}
            aria-controls={
              showMenu && suggestions.length > 0 ? listId : undefined
            }
            aria-activedescendant={
              showMenu && suggestions.length > 0
                ? `${listId}-${highlighted}`
                : undefined
            }
            required
            placeholder="City, state or address"
          />
        </div>
      </label>
      {showMenu &&
        (suggestions.length > 0 ||
          searching ||
          suggestionError ||
          noResults) && (
          <div className="location-suggestions">
            {suggestions.length > 0 && (
              <div
                id={listId}
                role="listbox"
                aria-label={`${label} suggestions`}
              >
                {suggestions.map((suggestion, index) => (
                  <button
                    key={`${suggestion}-${index}`}
                    id={`${listId}-${index}`}
                    type="button"
                    role="option"
                    aria-selected={index === highlighted}
                    className={index === highlighted ? "highlighted" : ""}
                    onMouseEnter={() => setHighlighted(index)}
                    onClick={() => selectSuggestion(suggestion)}
                  >
                    <Icon name="location" size={15} />
                    <span>{suggestion}</span>
                  </button>
                ))}
              </div>
            )}
            {searching && <p role="status">Searching locations…</p>}
            {noResults && (
              <p role="status">No matching locations. Try a city or address.</p>
            )}
            {suggestionError && (
              <p role="status">
                Suggestions unavailable. You can still type a location.
              </p>
            )}
          </div>
        )}
    </div>
  );
}

export default function App() {
  const checkpointDialog = useRef<HTMLDialogElement>(null);
  const dataDialog = useRef<HTMLDialogElement>(null);
  const [assessment, setAssessment] = useState<Assessment | null>(null);
  const [routingReady, setRoutingReady] = useState(false);
  const [origin, setOrigin] = useState("Dallas, TX");
  const [destination, setDestination] = useState("Austin, TX");
  const [departure, setDeparture] = useState(initialDeparture);
  const [loadLb, setLoadLb] = useState("32000");
  const [spacing, setSpacing] = useState(25);
  const [selectedRouteId, setSelectedRouteId] = useState<string | null>(null);
  const [selectedCheckpoint, setSelectedCheckpoint] = useState<number | null>(
    null,
  );
  const [checkpointsOpen, setCheckpointsOpen] = useState(false);
  const [dataRouteId, setDataRouteId] = useState<string | null>(null);
  const [dataHour, setDataHour] = useState(0);
  const [heatHour, setHeatHour] = useState(0);
  const [showHeatmap, setShowHeatmap] = useState(true);
  const [busy, setBusy] = useState(false);
  const [assessing, setAssessing] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const selectRoute = useCallback((id: string) => {
    setSelectedRouteId(id);
    setSelectedCheckpoint(null);
  }, []);
  const selectCheckpoint = useCallback(
    (index: number) => setSelectedCheckpoint(index),
    [],
  );

  useEffect(() => {
    const dialog = checkpointDialog.current;
    if (!dialog) return;
    if (checkpointsOpen && !dialog.open) dialog.showModal();
    if (!checkpointsOpen && dialog.open) dialog.close();
  }, [checkpointsOpen]);

  const useAssessment = useCallback((value: Assessment) => {
    setAssessment(value);
    setOrigin(value.origin.label);
    setDestination(value.destination.label);
    setLoadLb(String(value.loadLb));
    setSpacing(value.spacingMiles);
    const resultDeparture = new Date(value.departure);
    const localDeparture = new Date(
      resultDeparture.getTime() - resultDeparture.getTimezoneOffset() * 60_000,
    );
    setDeparture(localDeparture.toISOString().slice(0, 16));
    setSelectedRouteId(value.recommendedRouteId ?? value.routes[0]?.id ?? null);
    setSelectedCheckpoint(null);
    setCheckpointsOpen(false);
    dataDialog.current?.close();
    setDataRouteId(value.recommendedRouteId ?? value.routes[0]?.id ?? null);
    setDataHour(0);
    setHeatHour(0);
    setError(null);
  }, []);

  useEffect(() => {
    let active = true;
    Promise.all([
      fetch(`${API}/api/health`).then((response) => {
        if (!response.ok) throw new Error("The API health check failed.");
        return response.json();
      }),
      fetch(`${API}/api/assessments/demo`).then((response) => {
        if (!response.ok) throw new Error("The sample trip could not load.");
        return response.json() as Promise<Assessment>;
      }),
    ])
      .then(([health, sample]) => {
        if (!active) return;
        setRoutingReady(Boolean(health.liveRoutingConfigured));
        useAssessment(sample);
      })
      .catch(() => {
        if (active)
          setError(
            "Trip data is unavailable. Please refresh and try again.",
          );
      });
    return () => {
      active = false;
    };
  }, [useAssessment]);

  const selectedRoute = useMemo(
    () =>
      assessment?.routes.find((route) => route.id === selectedRouteId) ?? null,
    [assessment, selectedRouteId],
  );
  const forecastHours = assessment?.heatmap.hours;
  const forecastEnd = forecastHours?.[forecastHours.length - 1];
  const selectedRouteBeyondForecast = Boolean(
    forecastEnd &&
    selectedRoute &&
    extendsBeyondForecast(selectedRoute, forecastEnd),
  );
  const journey =
    assessment && selectedRoute
      ? journeyAt(selectedRoute, assessment.heatmap.hours[heatHour])
      : null;
  const selectedPoint =
    selectedRoute && selectedCheckpoint !== null
      ? selectedRoute.checkpoints[selectedCheckpoint]
      : null;
  const dataRoute =
    assessment?.routes.find((route) => route.id === dataRouteId) ??
    assessment?.routes[0] ??
    null;

  async function loadDemo() {
    setBusy(true);
    try {
      const response = await fetch(`${API}/api/assessments/demo`);
      if (!response.ok) throw new Error("The sample trip could not load.");
      useAssessment((await response.json()) as Assessment);
    } catch (cause) {
      setError(
        cause instanceof Error
          ? cause.message
          : "The sample trip could not load.",
      );
    } finally {
      setBusy(false);
    }
  }

  async function submit(event: FormEvent) {
    event.preventDefault();
    setBusy(true);
    setAssessing(true);
    setError(null);
    try {
      const when = new Date(departure);
      if (Number.isNaN(when.getTime()))
        throw new Error("Choose a valid departure time.");
      const response = await fetch(`${API}/api/assessments`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          origin,
          destination,
          departure: when.toISOString(),
          loadLb: Number(loadLb),
          spacingMiles: spacing,
        }),
      });
      const body = await response.json();
      if (!response.ok)
        throw new Error(
          typeof body.detail === "string"
            ? body.detail
            : Object.values(body).flat().join(" "),
        );
      useAssessment(body as Assessment);
    } catch (cause) {
      setError(
        cause instanceof Error
          ? cause.message
          : "The trip could not be assessed.",
      );
    } finally {
      setBusy(false);
      setAssessing(false);
    }
  }

  return (
    <div className="app-shell">
      <header className="topbar">
        <div className="brand">
          <span className="brand-mark">
            <i />
            <i />
            <i />
          </span>
          <span className="brand-copy">
            <span className="brand-name">spotter</span>
            <span className="brand-subtitle">Weather-aware truck routing</span>
          </span>
        </div>
        <div className="topbar-status">
          <span className="status-light" />
          {assessment?.mode === "live" ? "Live forecast" : "Sample workspace"}
        </div>
      </header>

      <div className="workspace">
        <aside className="planner panel">
          <div className="panel-heading">
            <h1>Plan a safer trip</h1>
            <p>
              Compare truck routes against the weather you will meet on the
              road.
            </p>
          </div>
          <form onSubmit={submit} className="trip-form">
            <div className="field-pair route-fields">
              <LocationField
                label="Origin"
                marker="start"
                value={origin}
                onChange={setOrigin}
                suggestionsEnabled={routingReady}
              />
              <LocationField
                label="Destination"
                marker="end"
                value={destination}
                onChange={setDestination}
                suggestionsEnabled={routingReady}
              />
            </div>
            <label>
              <span>Departure</span>
              <div className="input-shell field-icon">
                <Icon name="clock" />
                <input
                  type="datetime-local"
                  value={departure}
                  onChange={(event) => setDeparture(event.target.value)}
                  required
                />
              </div>
              <small>Times shown in {zone.replace(/_/g, " ")}</small>
            </label>
            <label>
              <span>Load weight</span>
              <div className="input-shell field-icon">
                <Icon name="weight" />
                <input
                  type="number"
                  min="0"
                  max="100000"
                  step="100"
                  value={loadLb}
                  onChange={(event) => setLoadLb(event.target.value)}
                  required
                />
                <span className="unit">lb</span>
              </div>
              <small>Cargo weight used for weather risk rules</small>
            </label>
            <fieldset className="spacing-picker">
              <legend>Weather checkpoints</legend>
              <div className="segmented">
                {[10, 25, 50].map((value) => (
                  <button
                    type="button"
                    key={value}
                    onClick={() => setSpacing(value)}
                    className={spacing === value ? "selected" : ""}
                    aria-pressed={spacing === value}
                  >
                    {value} mi
                  </button>
                ))}
              </div>
              <small>Sample the forecast at each route interval</small>
            </fieldset>
            <button
              className="primary-button"
              type="submit"
              disabled={busy || !routingReady}
            >
              <Icon name="route" size={19} />
              {busy ? "Assessing trip…" : "Assess live trip"}
              <Icon name="chevron" size={17} />
            </button>
            {!routingReady && (
              <p className="config-note">
                <Icon name="info" size={16} /> Add a HERE API key to enable live
                trips. The sample below is ready to explore.
              </p>
            )}
            <button
              className="text-button"
              type="button"
              onClick={loadDemo}
              disabled={busy}
            >
              <Icon name="refresh" size={15} /> Load sample trip
            </button>
          </form>
          {error && (
            <div className="error-message" role="alert">
              {error}
            </div>
          )}
          <button
            className="simulation-data-button"
            type="button"
            disabled={!assessment}
            onClick={() => {
              setDataRouteId(selectedRouteId);
              dataDialog.current?.showModal();
            }}
          >
            <Icon name="info" size={18} />
            <span>View simulation data</span>
            <Icon name="chevron" size={16} />
          </button>
          <div className="planner-footer">
            <Icon name="info" size={17} />
            <p>
              Forecasts support route planning. Cargo weight alone does not
              confirm road weight limits.
            </p>
          </div>
        </aside>

        <main className="map-panel">
          <div className="map-topline">
            <div>
              <span className="map-label">Route overview</span>
              <h2>
                {assessment
                  ? `${assessment.origin.label} → ${assessment.destination.label}`
                  : "Loading trip…"}
              </h2>
            </div>
            <span className="map-departure">
              {assessment && <>Depart {formatTime(assessment.departure)}</>}
            </span>
          </div>
          <div className="map-wrap" aria-busy={assessing}>
            <MapView
              assessment={assessment}
              selectedRouteId={selectedRouteId}
              selectedCheckpoint={selectedCheckpoint}
              heatHour={heatHour}
              showHeatmap={showHeatmap}
              onSelectRoute={selectRoute}
              onSelectCheckpoint={selectCheckpoint}
            />
            {assessment?.mode === "demo" && (
              <div className="demo-ribbon">
                Sample routes and weather · illustrative data
              </div>
            )}
            {selectedPoint && (
              <div className="map-point-detail">
                <div>
                  <strong>Mile {selectedPoint.mile}</strong>
                  <button
                    type="button"
                    onClick={() => setSelectedCheckpoint(null)}
                    aria-label="Close checkpoint detail"
                  >
                    <Icon name="close" size={16} />
                  </button>
                </div>
                <span>
                  {formatTime(selectedPoint.eta)} ·{" "}
                  {riskNames[selectedPoint.risk]}
                </span>
                <small>
                  {selectedPoint.weather.windMph} mph wind ·{" "}
                  {selectedPoint.weather.rainInHr.toFixed(2)} in/hr rain ·{" "}
                  {selectedPoint.weather.snowInHr.toFixed(2)} in/hr snow
                </small>
              </div>
            )}
            {assessment && (
              <div className="map-legend">
                {riskNames.map((name, index) => (
                  <span key={name}>
                    <i style={{ background: riskColors[index] }} />
                    {name}
                  </span>
                ))}
              </div>
            )}
            {assessing && (
              <div className="map-loading" role="status" aria-live="polite">
                <div className="map-loading-message">
                  <span className="map-spinner" aria-hidden="true" />
                  <strong>Assessing trip…</strong>
                  <span>Checking routes and weather</span>
                </div>
              </div>
            )}
          </div>
          {assessment && (
            <section
              className="forecast-control"
              aria-label="Weather corridor forecast"
            >
              <div className="forecast-title">
                <div>
                  <Icon name="weather" size={20} />
                  <div>
                    <h3>Weather along the corridor</h3>
                    <p>
                      Zones and the ETA journey follow the selected hour. Route
                      miles use weather at the truck’s expected arrival.
                    </p>
                  </div>
                </div>
                <label className="switch">
                  <input
                    type="checkbox"
                    checked={showHeatmap}
                    onChange={(event) => setShowHeatmap(event.target.checked)}
                  />
                  <span className="switch-track" />
                  <span className="sr-only">Show weather layer</span>
                </label>
              </div>
              <div className="slider-row">
                <span>Current hour</span>
                <input
                  type="range"
                  min="0"
                  max="48"
                  step="1"
                  value={heatHour}
                  onChange={(event) => setHeatHour(Number(event.target.value))}
                  aria-label="Forecast hour"
                />
                <span>+48h</span>
              </div>
              <div className="slider-caption">
                <strong>
                  {formatHour(assessment.heatmap.hours[heatHour])}
                </strong>
                <span>Forecast +{heatHour}h</span>
              </div>
              {selectedRoute && journey && (
                <div className="journey-summary" aria-live="polite">
                  <div className="journey-summary-line">
                    <span>
                      {journey.phase === "before"
                        ? `Departs ${formatTime(assessment.departure)}`
                        : journey.phase === "arrived"
                          ? `Arrived ${formatTime(selectedRoute.arrival)}`
                          : `Mile ${Math.round(journey.mile)} of ${Math.round(selectedRoute.distanceMiles)}`}
                    </span>
                  </div>
                  <div
                    className="journey-progress"
                    role="progressbar"
                    aria-label={`${selectedRoute.name} journey progress`}
                    aria-valuemin={0}
                    aria-valuemax={100}
                    aria-valuenow={Math.round(
                      (journey.mile / selectedRoute.distanceMiles) * 100,
                    )}
                  >
                    <span
                      style={{
                        width: `${Math.min(100, (journey.mile / selectedRoute.distanceMiles) * 100)}%`,
                      }}
                    />
                  </div>
                  <small>
                    Expected arrival {formatTime(selectedRoute.arrival)}
                  </small>
                  {selectedRouteBeyondForecast && forecastEnd && (
                    <div className="forecast-warning" role="alert">
                      <Icon name="info" size={16} />
                      <span>
                        <strong>
                          Journey exceeds the verified 48h forecast.
                        </strong>{" "}
                        Weather risk after {formatTime(forecastEnd)} is
                        unverified.
                      </span>
                    </div>
                  )}
                </div>
              )}
            </section>
          )}
        </main>

        <aside className="results panel">
          <div className="results-heading">
            <div>
              <h2>Compare routes</h2>
              <p>
                {assessment
                  ? `${assessment.routes.length} truck route${assessment.routes.length === 1 ? "" : "s"} available`
                  : "Waiting for routes"}
              </p>
            </div>
            <span className="route-count">
              {assessment?.routes.length ?? "—"}
            </span>
          </div>
          {assessment && (
            <>
              <div
                className={`recommendation ${assessment.recommendedRouteId ? "" : "no-route"}`}
              >
                <div className="recommendation-title">
                  <span className="recommendation-icon">
                    <Icon
                      name={assessment.recommendedRouteId ? "route" : "info"}
                      size={17}
                    />
                  </span>
                  <strong>
                    {assessment.recommendedRouteId
                      ? `${assessment.routes.find((route) => route.id === assessment.recommendedRouteId)?.name} is recommended`
                      : "No safe route to recommend"}
                  </strong>
                </div>
                <p>{assessment.recommendation}</p>
              </div>
              <div className="routes-list">
                {assessment.routes.map((route) => (
                  <RouteCard
                    key={route.id}
                    route={route}
                    active={route.id === selectedRouteId}
                    beyondForecast={Boolean(
                      forecastEnd && extendsBeyondForecast(route, forecastEnd),
                    )}
                    onClick={() => {
                      selectRoute(route.id);
                      setCheckpointsOpen(true);
                    }}
                  />
                ))}
              </div>
              <p className="route-time-note">
                Weather zones show{" "}
                {formatHour(assessment.heatmap.hours[heatHour])}. Route risk
                miles reflect each checkpoint’s expected arrival, so a severe
                zone may contribute zero severe miles.
              </p>
              <div className="data-note">
                <Icon name="info" size={15} />
                <span>{assessment.note}</span>
              </div>
            </>
          )}
        </aside>
      </div>
      <dialog
        ref={checkpointDialog}
        className="checkpoint-dialog"
        aria-labelledby="checkpoint-dialog-title"
        onClose={() => setCheckpointsOpen(false)}
        onClick={(event) => {
          if (event.target === event.currentTarget) event.currentTarget.close();
        }}
      >
        {selectedRoute && assessment && (
          <>
            <div className="checkpoint-dialog-header">
              <div>
                <h2 id="checkpoint-dialog-title">
                  {selectedRoute.name} checkpoints
                </h2>
                <p>
                  Weather at the truck’s expected arrival, every{" "}
                  {assessment.spacingMiles} miles ·{" "}
                  {selectedRoute.checkpoints.length} points
                </p>
              </div>
              <button
                type="button"
                className="checkpoint-dialog-close"
                onClick={() => checkpointDialog.current?.close()}
                aria-label="Close checkpoints"
              >
                <Icon name="close" size={19} />
              </button>
            </div>
            <div className="checkpoint-table-wrap">
              <table className="checkpoint-table">
                <thead>
                  <tr>
                    <th scope="col">Mile</th>
                    <th scope="col">Expected arrival</th>
                    <th scope="col">Risk</th>
                    <th scope="col">Cause</th>
                    <th scope="col">
                      Wind <span>mph</span>
                    </th>
                    <th scope="col">
                      Rain <span>in/hr</span>
                    </th>
                    <th scope="col">
                      Snow <span>in/hr</span>
                    </th>
                  </tr>
                </thead>
                <tbody>
                  {selectedRoute.checkpoints.map((point, index) => (
                    <tr
                      key={index}
                      className={index === selectedCheckpoint ? "selected" : ""}
                    >
                      <th scope="row">
                        <button
                          type="button"
                          className="checkpoint-table-select"
                          onClick={() => setSelectedCheckpoint(index)}
                          aria-pressed={index === selectedCheckpoint}
                          aria-label={`Select checkpoint at mile ${point.mile} on map`}
                        >
                          <i style={{ background: riskColors[point.risk] }} />
                          {point.mile}
                        </button>
                      </th>
                      <td>{formatTime(point.eta)}</td>
                      <td>
                        <RiskPill risk={point.risk} />
                      </td>
                      <td>{formatCauses(point.causes)}</td>
                      <td>{point.weather.windMph}</td>
                      <td>{point.weather.rainInHr.toFixed(2)}</td>
                      <td>{point.weather.snowInHr.toFixed(2)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </>
        )}
      </dialog>
      <dialog
        ref={dataDialog}
        className="simulation-data-dialog"
        aria-labelledby="simulation-data-title"
        onClick={(event) => {
          if (event.target === event.currentTarget) event.currentTarget.close();
        }}
      >
        {assessment && (
          <>
            <div className="simulation-data-header">
              <div>
                <h2 id="simulation-data-title">Simulation data</h2>
                <p>
                  {assessment.mode === "demo"
                    ? "Illustrative sample"
                    : "Live assessment"}
                  {" · "}
                  {assessment.origin.label} to {assessment.destination.label}
                </p>
              </div>
              <button
                type="button"
                className="checkpoint-dialog-close"
                onClick={() => dataDialog.current?.close()}
                aria-label="Close simulation data"
              >
                <Icon name="close" size={19} />
              </button>
            </div>
            <div className="simulation-data-content">
              <div className="simulation-data-facts">
                <span>
                  Departure <strong>{formatTime(assessment.departure)}</strong>
                </span>
                <span>
                  Load <strong>{assessment.loadLb.toLocaleString()} lb</strong>
                </span>
                <span>
                  Checkpoint spacing{" "}
                  <strong>{assessment.spacingMiles} mi</strong>
                </span>
              </div>

              <section
                className="simulation-data-section"
                aria-labelledby="routing-data-title"
              >
                <div className="simulation-data-section-head">
                  <h3 id="routing-data-title">Routing data</h3>
                  <span>{assessment.routes.length} routes</span>
                </div>
                <p>Distance, travel time, and weather risk for each route.</p>
                <div className="simulation-data-table-wrap">
                  <table className="simulation-data-table">
                    <thead>
                      <tr>
                        <th scope="col">Route</th>
                        <th scope="col">Distance</th>
                        <th scope="col">Travel time</th>
                        <th scope="col">Arrival</th>
                        <th scope="col">Highest risk</th>
                      </tr>
                    </thead>
                    <tbody>
                      {assessment.routes.map((route) => (
                        <tr key={route.id}>
                          <th scope="row">
                            {route.name}
                            {route.recommended ? " · Recommended" : ""}
                          </th>
                          <td>{route.distanceMiles.toFixed(1)} mi</td>
                          <td>{duration(route.durationSeconds)}</td>
                          <td>{formatTime(route.arrival)}</td>
                          <td>
                            <RiskPill risk={route.summary.worstRisk} />
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              </section>

              <section
                className="simulation-data-section"
                aria-labelledby="weather-data-title"
              >
                <div className="simulation-data-section-head">
                  <h3 id="weather-data-title">Weather at route checkpoints</h3>
                  <label className="simulation-data-select">
                    <span className="sr-only">Route for weather data</span>
                    <select
                      value={dataRoute?.id ?? ""}
                      onChange={(event) => setDataRouteId(event.target.value)}
                    >
                      {assessment.routes.map((route) => (
                        <option key={route.id} value={route.id}>
                          {route.name}
                        </option>
                      ))}
                    </select>
                  </label>
                </div>
                <p>
                  Forecast at the truck’s expected arrival at each location.
                </p>
                <div className="simulation-data-table-wrap">
                  <table className="simulation-data-table">
                    <thead>
                      <tr>
                        <th scope="col">Mile</th>
                        <th scope="col">Location</th>
                        <th scope="col">Arrival</th>
                        <th scope="col">Risk</th>
                        <th scope="col">Cause</th>
                        <th scope="col">Wind</th>
                        <th scope="col">Rain</th>
                        <th scope="col">Snow</th>
                      </tr>
                    </thead>
                    <tbody>
                      {dataRoute?.checkpoints.map((point, index) => (
                        <tr key={index}>
                          <th scope="row">{point.mile}</th>
                          <td>
                            {point.lat.toFixed(4)}, {point.lon.toFixed(4)}
                          </td>
                          <td>{formatTime(point.eta)}</td>
                          <td>
                            <RiskPill risk={point.risk} />
                          </td>
                          <td>{formatCauses(point.causes)}</td>
                          <td>{point.weather.windMph} mph</td>
                          <td>{point.weather.rainInHr.toFixed(2)} in/hr</td>
                          <td>{point.weather.snowInHr.toFixed(2)} in/hr</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              </section>

              <section
                className="simulation-data-section"
                aria-labelledby="corridor-data-title"
              >
                <div className="simulation-data-section-head">
                  <h3 id="corridor-data-title">Weather layer risk cells</h3>
                  <label className="simulation-data-select">
                    <span className="sr-only">
                      Forecast hour for weather layer data
                    </span>
                    <select
                      value={dataHour}
                      onChange={(event) =>
                        setDataHour(Number(event.target.value))
                      }
                    >
                      {assessment.heatmap.hours.map((hour, index) => (
                        <option key={hour} value={index}>
                          {formatHour(hour)} (+{index}h)
                        </option>
                      ))}
                    </select>
                  </label>
                </div>
                <p>
                  Conditions at the selected hour across the corridor. These
                  cells provide map context; route miles use forecasts at each
                  checkpoint’s expected arrival.
                </p>
                <div className="simulation-data-table-wrap simulation-data-cells">
                  <table className="simulation-data-table">
                    <thead>
                      <tr>
                        <th scope="col">Latitude</th>
                        <th scope="col">Longitude</th>
                        <th scope="col">Risk</th>
                        <th scope="col">Cause</th>
                        <th scope="col">Wind</th>
                        <th scope="col">Rain</th>
                        <th scope="col">Snow</th>
                      </tr>
                    </thead>
                    <tbody>
                      {assessment.heatmap.cells.map((cell, index) => (
                        <tr key={index}>
                          <td>{cell.lat.toFixed(4)}</td>
                          <td>{cell.lon.toFixed(4)}</td>
                          <td>
                            {cell.risks[dataHour] === null ? (
                              "Unavailable"
                            ) : (
                              <RiskPill risk={cell.risks[dataHour] as Risk} />
                            )}
                          </td>
                          <td>{formatCauses(cell.causes[dataHour])}</td>
                          <td>
                            {formatCondition(
                              cell.conditions[dataHour]?.[0],
                              "mph",
                              1,
                            )}
                          </td>
                          <td>
                            {formatCondition(
                              cell.conditions[dataHour]?.[1],
                              "in/hr",
                              2,
                            )}
                          </td>
                          <td>
                            {formatCondition(
                              cell.conditions[dataHour]?.[2],
                              "in/hr",
                              2,
                            )}
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              </section>
            </div>
          </>
        )}
      </dialog>
    </div>
  );
}
