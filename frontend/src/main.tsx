import React from "react";
import ReactDOM from "react-dom/client";
import AssessmentApp from "./AssessmentApp";
import { DevShell } from "./DevShell";
import { initializeTiming, logEvent, timingEnabled, timingNow } from "./debugLog";

void initializeTiming().then(() => {
  if (timingEnabled()) window.requestAnimationFrame(() => {
    logEvent({ type: "lifecycle", name: "page_ready", durations: { app_ready_ms: timingNow() } });
  });
});

// "/dev": the same app in a phone frame, with the developer panels next to it.
const developer = window.location.pathname.replace(/\/+$/, "") === "/dev";

ReactDOM.createRoot(document.getElementById("root")!).render(
  <React.StrictMode>
    {developer ? <DevShell /> : <AssessmentApp />}
  </React.StrictMode>
);
