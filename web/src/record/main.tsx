import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import { TrackRecord } from "./TrackRecord.tsx";
import "../style.css";

const root = document.getElementById("root");
if (!root) throw new Error("The page has no root element.");
createRoot(root).render(
  <StrictMode>
    <TrackRecord query={window.location.search} />
  </StrictMode>,
);
