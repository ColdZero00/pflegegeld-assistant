import React from "react";
import ReactDOM from "react-dom/client";
import AssessmentApp from "./AssessmentApp";
import "./styles.css";

// "/dev" is the same interview with the developer panels (model switch, progress, timings).
const developer = window.location.pathname.replace(/\/+$/, "") === "/dev";

ReactDOM.createRoot(document.getElementById("root")!).render(
  <React.StrictMode>
    <AssessmentApp developer={developer} />
  </React.StrictMode>
);
