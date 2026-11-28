import React from "react";
import ReactDOM from "react-dom/client";
import App from "./App";
import AssessmentApp from "./AssessmentApp";
import "./styles.css";

const legacyDemo = new URLSearchParams(window.location.search).get("demo") === "legacy";

ReactDOM.createRoot(document.getElementById("root")!).render(
  <React.StrictMode>
    {legacyDemo ? <App /> : <AssessmentApp />}
  </React.StrictMode>
);
