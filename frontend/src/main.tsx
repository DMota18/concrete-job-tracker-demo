import { createRoot } from "react-dom/client";
import "leaflet/dist/leaflet.css";
import { JobsMap } from "./JobsMap";

const el = document.getElementById("map-root");
if (el) {
  const endpoint = el.getAttribute("data-endpoint") ?? "/api/job-locations";
  el.innerHTML = ""; // clear the "Loading map…" fallback
  createRoot(el).render(<JobsMap endpoint={endpoint} />);
}
