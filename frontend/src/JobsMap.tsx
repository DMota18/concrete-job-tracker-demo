import type { LatLngBoundsExpression } from "leaflet";
import { useEffect, useMemo, useState } from "react";
import { CircleMarker, MapContainer, Popup, TileLayer, useMap } from "react-leaflet";

/** One pin = one job, positioned by its lead's geocoded address. */
export interface JobPin {
  job_id: number;
  customer: string | null;
  address: string | null;
  job_type: string | null;
  status: string | null;
  lat: number;
  lng: number;
  final_revenue: number | null;
  pour_date: string | null;
  phase: string | null;
}

// Colour + label per build phase. Order here is the legend order.
const PHASES: { key: string; color: string; label: string }[] = [
  { key: "ready_to_form", color: "#dc2626", label: "Accepted — to form" },
  { key: "ready_to_pour", color: "#2563eb", label: "Formed — to pour" },
  { key: "poured", color: "#059669", label: "Poured — to complete" },
  { key: "reseal", color: "#92400e", label: "Reseal" },
];
const PHASE_COLOR: Record<string, string> = Object.fromEntries(
  PHASES.map((p) => [p.key, p.color]),
);
const PHASE_LABEL: Record<string, string> = Object.fromEntries(
  PHASES.map((p) => [p.key, p.label]),
);

const DEFAULT_CENTER: [number, number] = [42.2626, -71.8023]; // Worcester, MA (New England)

function money(n: number | null): string {
  return n == null ? "" : `$${n.toLocaleString("en-US", { maximumFractionDigits: 0 })}`;
}

/** Fit the map to all pins whenever they change. */
function FitToPins({ pins }: { pins: JobPin[] }) {
  const map = useMap();
  useEffect(() => {
    if (pins.length === 0) return;
    const bounds: LatLngBoundsExpression = pins.map((p) => [p.lat, p.lng]);
    map.fitBounds(bounds, { padding: [40, 40], maxZoom: 13 });
  }, [pins, map]);
  return null;
}

export function JobsMap({ endpoint }: { endpoint: string }) {
  const [pins, setPins] = useState<JobPin[]>([]);
  const [state, setState] = useState<"loading" | "ready" | "error">("loading");

  useEffect(() => {
    fetch(endpoint, { headers: { Accept: "application/json" } })
      .then((r) => (r.ok ? r.json() : Promise.reject(new Error(String(r.status)))))
      .then((data: JobPin[]) => {
        setPins(data);
        setState("ready");
      })
      .catch(() => setState("error"));
  }, [endpoint]);

  const legend = useMemo(
    () => PHASES.filter((ph) => pins.some((p) => p.phase === ph.key)),
    [pins],
  );

  if (state === "error") {
    return <div style={overlay}>Could not load job locations.</div>;
  }
  if (state === "ready" && pins.length === 0) {
    return (
      <div style={overlay}>
        No mapped jobs yet. Add a lead with an address, and it will be pinned here.
      </div>
    );
  }

  return (
    <div style={{ position: "relative", height: "100%", width: "100%" }}>
      <MapContainer center={DEFAULT_CENTER} zoom={9} style={{ height: "100%", width: "100%" }}>
        <TileLayer
          attribution='&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a>'
          url="https://tile.openstreetmap.org/{z}/{x}/{y}.png"
        />
        <FitToPins pins={pins} />
        {pins.map((p) => (
          <CircleMarker
            key={p.job_id}
            center={[p.lat, p.lng]}
            radius={9}
            pathOptions={{
              color: "#ffffff",
              weight: 2,
              fillColor: PHASE_COLOR[p.phase ?? ""] ?? "#dc2626",
              fillOpacity: 0.9,
            }}
          >
            <Popup>
              <strong>{p.customer ?? "—"}</strong>
              <br />
              {[PHASE_LABEL[p.phase ?? ""], money(p.final_revenue)].filter(Boolean).join(" · ")}
              <br />
              {p.job_type ?? ""}
              {p.address ? (
                <>
                  <br />
                  <span style={{ color: "#666" }}>{p.address}</span>
                </>
              ) : null}
              {p.pour_date ? (
                <>
                  <br />
                  <span style={{ color: "#666" }}>Pour: {p.pour_date}</span>
                </>
              ) : null}
            </Popup>
          </CircleMarker>
        ))}
      </MapContainer>

      {legend.length > 0 && (
        <div style={legendBox}>
          {legend.map((ph) => (
            <span key={ph.key} style={{ display: "flex", alignItems: "center", gap: 6 }}>
              <span style={{ ...dot, background: ph.color }} />
              {ph.label}
            </span>
          ))}
        </div>
      )}
    </div>
  );
}

const overlay: React.CSSProperties = {
  display: "grid",
  placeItems: "center",
  height: "100%",
  color: "#78716c",
  padding: 24,
  textAlign: "center",
};

const legendBox: React.CSSProperties = {
  position: "absolute",
  bottom: 12,
  right: 12,
  zIndex: 1000,
  background: "rgba(255,255,255,0.95)",
  border: "1px solid #e7e5e4",
  borderRadius: 8,
  padding: "8px 12px",
  fontSize: 12,
  display: "flex",
  flexDirection: "column",
  gap: 4,
};

const dot: React.CSSProperties = {
  width: 10,
  height: 10,
  borderRadius: "50%",
  display: "inline-block",
};
