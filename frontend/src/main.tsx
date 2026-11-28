import React from "react";
import ReactDOM from "react-dom/client";
import App from "./App";
import AssessmentApp from "./AssessmentApp";
import FormAssessmentApp from "./FormAssessmentApp";
import "./styles.css";

const legacyDemo = new URLSearchParams(window.location.search).get("demo") === "legacy";
const formDemo = new URLSearchParams(window.location.search).get("demo") === "forms";

ReactDOM.createRoot(document.getElementById("root")!).render(
  <React.StrictMode>
    {legacyDemo ? <App /> : formDemo ? <FormAssessmentApp /> : <AssessmentApp />}
  </React.StrictMode>
);
