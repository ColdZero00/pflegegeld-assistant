import { useCallback, useEffect, useRef, useState } from "react";
import {
  AssessmentError, confirmAssessmentSection, deleteAssessment, downloadAssessmentReport,
  getAssessment, getAssessmentConfig, markAssessmentUnknown, readyAssessment,
  saveAssessmentAnswer, sendConversationTurn, startAssessment,
} from "./assessmentApi";
import type {
  Ability, AssessmentAnswer, AssessmentConfig, AssessmentQuestion, AssessmentSection,
  AssessmentSession, Facts, Frequency, Language, SessionAccess, Source,
} from "./assessmentTypes";
import { useLocalSpeech } from "./useLocalSpeech";
import { EstimateCard } from "./EstimateCard";
import "./assessment.css";

const words = {
  de: {
    name: "Pflegegeld Assistent", subtitle: "Gemeinsam gut vorbereitet", prototype: "Hackathon-Prototyp",
    eyebrow: "Pflege verständlich dokumentieren", title: "Ihre Unterstützung.\nEin klares Bild.",
    intro: "Erzählen Sie vom Pflegealltag. Wir helfen Ihnen, die benötigte Unterstützung Schritt für Schritt festzuhalten – als Vorbereitung auf eine Pflegegeldbegutachtung.",
    step1: "In Ruhe erzählen", step1Text: "Acht Fragen zu alltäglichen Tätigkeiten. Per Sprache oder Formular.",
    step2: "Gemeinsam prüfen", step2Text: "Nach jedem Abschnitt prüfen und korrigieren Sie Ihre Angaben.",
    step3: "Bericht mitnehmen", step3Text: "Laden Sie Ihre bestätigten Angaben als übersichtliches PDF herunter.",
    startTitle: "Beginnen wir mit dem Alltag.", startText: "Sie brauchen kein Konto. Eine Antwort darf auch unbekannt sein.",
    consent: "Ich stimme der vorübergehenden Verarbeitung meiner Angaben wie unten beschrieben zu.",
    voiceStart: "Mit Assistent beginnen", typedStart: "Nur Formular verwenden", starting: "Sitzung wird vorbereitet …",
    privacy: "Angaben bleiben vorübergehend im Arbeitsspeicher des Servers. Vor jeder KI-Anfrage prüft ein lokaler Datenschutzfilter den Text; nicht sicher bereinigbare Antworten werden abgelehnt. Diktat und Vorlesen in diesem Formular erfolgen lokal auf Ihrem Gerät.",
    disclaimer: "Vorbereitungshilfe, kein medizinisches oder pflegerisches Gutachten und kein verbindlicher Bescheid. Die amtliche Entscheidung trifft die zuständige Stelle.",
    legacy: "Bisherige Karten-Demo", preparation: "Ihre Vorbereitung", interview: "Den Pflegealltag verstehen", session: "Temporäre Sitzung",
    end: "Beenden & Daten löschen", progress: "Fragen erfasst", progressNote: "Nur von Ihnen geprüfte Angaben erscheinen im Abschlussbericht. Unbekannt bleibt unbekannt.",
    assistant: "Ihr Assistent", readyTitle: "Schön, dass Sie da sind.",
    readyText: "Wir halten gemeinsam fest, welche Unterstützung im Alltag benötigt wird. Wenn etwas unklar ist, können Sie nachfragen. Nach jedem Abschnitt prüfen Sie die Angaben. Sind Sie bereit?",
    ready: "Ja, ich bin bereit", readyNote: "Die Befragung beginnt erst, wenn Sie auf diese Schaltfläche drücken.",
    question: "Frage", of: "von", explain: "Was ist damit gemeint?", yourAnswer: "Ihre Aussage",
    answerPlaceholder: "Beschreiben Sie die tatsächliche Unterstützung. Bitte keine Namen oder anderen persönlichen Kennzeichen eingeben.",
    structured: "Unterstützung genau beschreiben", formHint: "Wählen Sie nur aus, was Sie wissen. Mit „Angaben speichern“ können Sie auch einen Zwischenstand festhalten.",
    choose: "Bitte auswählen", yes: "Ja", no: "Nein", ability: "Selbstständigkeit insgesamt", help_type: "Art der Hilfe", physical_help: "Körperliche Hilfe nötig?",
    guidance: "Erinnerungen oder Anleitung nötig?", supervision: "Beaufsichtigung nötig?", frequency: "Wie häufig ist Unterstützung nötig?", reason: "Warum wird Unterstützung benötigt?",
    source: "Wer berichtet?", notes: "Ergänzungen (optional)", aids: "Hilfsmittel (optional)", tasks: "Einzelne Schritte", unknown_reason: "Was ist unbekannt und warum?",
    independent: "Selbstständig", partial: "Teilweise Unterstützung", dependent: "Vollständige Unterstützung", unknown: "Unbekannt",
    daily: "Täglich", weekly: "Wöchentlich", occasional: "Gelegentlich", not_applicable: "Keine Unterstützung nötig",
    self: "Die betroffene Person", relative: "Eine angehörige Person", caregiver: "Eine Betreuungsperson",
    save: "Angaben speichern", saving: "Wird gespeichert …", missing: "Bitte ergänzen Sie noch:", savedPartial: "Der Zwischenstand wurde gespeichert. Bitte ergänzen Sie die offenen Angaben.",
    unknownTitle: "Ich kann diese Frage nicht beantworten", unknownHint: "Zum Beispiel: Ich bin nur tagsüber da und weiß nichts über die nächtliche Unterstützung.", unknownSave: "Als unbekannt festhalten",
    reviewTitle: "Prüfen Sie diesen Abschnitt.", reviewIntro: "Entsprechen die Angaben dem tatsächlichen Alltag? Sie können alles korrigieren. Das Gespräch wird erst mit Ihrer Bestätigung fortgesetzt.",
    pendingReview: "Noch zu bestätigen", confirmed: "Bestätigt", edit: "Korrigieren", applyEdit: "Korrektur übernehmen", cancel: "Abbrechen", unsavedEdit: "Bitte übernehmen oder verwerfen Sie die offene Korrektur.",
    edited: "Korrigiert", confirmNext: "Bestätigen & weiter", confirmFinish: "Bestätigen & Bericht erstellen", sourceQuote: "Berichtete Aussage",
    completedTitle: "Ihre Angaben sind zusammengestellt.", completedIntro: "Beide Abschnitte sind geprüft. Der Bericht enthält die bestätigten Beobachtungen und kennzeichnet offene Fragen.",
    reportNote: "Die Schätzung zählt nur bestätigte, regelmäßige Hilfe mit den Richtwerten der Einstufungsverordnung. Acht Fragen decken nicht jeden Sonderfall ab; die Einstufung trifft die Begutachtung.",
    dementia: "Ärztlich festgestellte Demenz oder schwere psychische Beeinträchtigung?",
    download: "Bericht als PDF herunterladen", downloaded: "Der PDF-Bericht wurde heruntergeladen.", reviewAll: "Bestätigte Angaben ansehen",
    deleted: "Die Sitzung wurde beendet und die Angaben aus der Anwendung entfernt. Bereits heruntergeladene PDFs bleiben auf Ihrem Gerät.",
    expired: "Die Sitzung ist abgelaufen oder nicht mehr verfügbar. Starten Sie bei Bedarf erneut.",
    stale: "Die Angaben wurden zwischenzeitlich aktualisiert. Der aktuelle Stand ist geladen. Prüfen Sie ihn und wiederholen Sie Ihre Änderung bei Bedarf.",
    loadError: "Der Server ist momentan nicht erreichbar. Bitte starten Sie das Backend und versuchen Sie es erneut.", retry: "Erneut versuchen",
    genericError: "Die Aktion konnte nicht abgeschlossen werden. Bitte versuchen Sie es erneut.",
    voice: "Sprache auf diesem Gerät", voiceChecking: "Lokale Sprachfunktionen werden geprüft …", voiceAvailable: "Lokales Diktat verfügbar", voicePaused: "Sprache pausiert zur Prüfung",
    voiceUnavailable: "Der Assistent benötigt einen eingerichteten lokalen Datenschutzfilter und einen API-Schlüssel. Das Formular funktioniert auch ohne KI.",
    dictate: "Antwort diktieren", stopDictation: "Diktat stoppen", listening: "Ich höre zu …", readAloud: "Fragen lokal vorlesen", localSpeechUnavailable: "Dieser Browser bietet derzeit kein geprüftes Diktat auf dem Gerät. Bitte tippen Sie Ihre Antwort. Es wird kein externer Spracherkennungsdienst verwendet.",
    localSpeechHint: "Diktat bleibt auf diesem Gerät. Prüfen Sie den erkannten Text und senden Sie ihn selbst ab.", speechError: "Das lokale Diktat konnte nicht gestartet werden. Prüfen Sie die Mikrofonfreigabe oder tippen Sie Ihre Antwort.",
    conversationalAnswer: "Antwort oder Rückfrage", send: "Antwort senden", sending: "Antwort wird geprüft …", clearText: "Text verwerfen", assistantReply: "Antwort des Assistenten",
    beforeReady: "Sie können zuerst Fragen zum Ablauf stellen. Pflegeangaben werden erst nach Ihrer Bereitschaft erfasst.",
    privacyBlocked: "Die Antwort konnte nicht sicher bereinigt werden. Sie wurde nicht an den KI-Dienst gesendet und nicht gespeichert. Bitte formulieren Sie die Antwort ohne persönliche Kennzeichen erneut.",
    privacyUnavailable: "Der lokale Datenschutzfilter ist derzeit nicht verfügbar. Ihre Antwort wurde nicht an den KI-Dienst gesendet. Bitte versuchen Sie es später erneut oder verwenden Sie das Formular.",
    turnError: "Die Antwort konnte nicht übernommen werden. Bitte formulieren Sie sie erneut oder verwenden Sie das Formular.", filteredNotice: "Persönliche Kennzeichen wurden vor der KI-Anfrage lokal entfernt.",
    transcript: "Gesprächsverlauf dieser Sitzung", you: "Sie", blank: "Noch nicht angegeben", section: "Abschnitt", reviewGate: "Gespräch pausiert · Ihre Prüfung ist erforderlich",
  },
  en: {
    name: "Pflegegeld Assistant", subtitle: "Prepare with a clearer picture", prototype: "Hackathon prototype",
    eyebrow: "Make everyday care visible", title: "Your support.\nA clearer picture.",
    intro: "Tell us about everyday care. We help you document the support needed, one step at a time, in preparation for an Austrian care allowance assessment.",
    step1: "Tell your story", step1Text: "Eight questions about everyday activities. Speak or use the form.",
    step2: "Review together", step2Text: "Check and correct your answers after each section.",
    step3: "Take a report with you", step3Text: "Download your confirmed observations as a clear PDF report.",
    startTitle: "Let’s start with everyday life.", startText: "No account needed. It’s okay if an answer is unknown.",
    consent: "I agree to temporary processing of my information as described below.",
    voiceStart: "Start with the assistant", typedStart: "Use the form only", starting: "Preparing your session …",
    privacy: "Answers are held temporarily in server memory. A local privacy filter checks text before each AI request; answers that cannot be safely redacted are rejected. Dictation and read-aloud in this form run locally on your device.",
    disclaimer: "A preparation aid, not a medical or nursing expert report or a binding decision. The responsible authority makes the official decision.",
    legacy: "Original card demo", preparation: "Your preparation", interview: "Understand everyday care", session: "Temporary session",
    end: "Finish & delete data", progress: "Questions recorded", progressNote: "Only observations you review appear in the final report. Unknown answers remain unknown.",
    assistant: "Your assistant", readyTitle: "It’s good to have you here.",
    readyText: "Together, we’ll document the support needed in everyday life. You can ask for an explanation if anything is unclear. You’ll review each section before we continue. Are you ready?",
    ready: "Yes, I’m ready", readyNote: "The interview starts only after you press this button.",
    question: "Question", of: "of", explain: "What does this mean?", yourAnswer: "Your statement",
    answerPlaceholder: "Describe the actual support needed. Please leave out names and other personal identifiers.",
    structured: "Describe the support precisely", formHint: "Choose only what you know. You can save an incomplete answer and add the missing details afterward.",
    choose: "Please choose", yes: "Yes", no: "No", ability: "Overall independence", help_type: "Kind of help", physical_help: "Physical help needed?",
    guidance: "Reminders or guidance needed?", supervision: "Supervision needed?", frequency: "How often is support needed?", reason: "Why is support needed?",
    source: "Who is reporting?", notes: "Additional observations (optional)", aids: "Aids used (optional)", tasks: "Individual steps", unknown_reason: "What is unknown, and why?",
    independent: "Independent", partial: "Some assistance", dependent: "Full assistance", unknown: "Unknown",
    daily: "Daily", weekly: "Weekly", occasional: "Occasionally", not_applicable: "No assistance needed",
    self: "The person receiving care", relative: "A relative", caregiver: "A caregiver",
    save: "Save observations", saving: "Saving …", missing: "Please add the following:", savedPartial: "Your progress was saved. Please add the missing details.",
    unknownTitle: "I cannot answer this question", unknownHint: "For example: I only visit during the day and do not know about nighttime assistance.", unknownSave: "Record as unknown",
    reviewTitle: "Check this section.", reviewIntro: "Do these observations reflect everyday life? You can correct anything. The conversation continues only after you confirm this section.",
    pendingReview: "Awaiting your confirmation", confirmed: "Confirmed", edit: "Correct", applyEdit: "Apply correction", cancel: "Cancel", unsavedEdit: "Please apply or cancel the open correction first.",
    edited: "Corrected", confirmNext: "Confirm & continue", confirmFinish: "Confirm & create report", sourceQuote: "Reported statement",
    completedTitle: "Your observations are ready.", completedIntro: "Both sections have been reviewed. Your report includes confirmed observations and clearly marks unanswered questions.",
    reportNote: "The estimate counts only confirmed, regular help using the reference values of the Einstufungsverordnung. Eight questions do not cover every special case; the assessment decides the level.",
    dementia: "Medically diagnosed dementia or severe psychological impairment?",
    download: "Download the PDF report", downloaded: "Your PDF report has been downloaded.", reviewAll: "View confirmed observations",
    deleted: "The session has ended and its information was removed from the application. PDFs you already downloaded remain on your device.",
    expired: "This session has expired or is no longer available. You can start a new session.",
    stale: "The observations changed while you were editing. The latest version is loaded. Please check it and repeat your change if needed.",
    loadError: "The server is unavailable. Please start the backend and try again.", retry: "Try again",
    genericError: "The action could not be completed. Please try again.",
    voice: "Speech on this device", voiceChecking: "Checking local speech support …", voiceAvailable: "On-device dictation available", voicePaused: "Speech paused for review",
    voiceUnavailable: "The assistant requires a configured local privacy filter and API key. The form also works without AI.",
    dictate: "Dictate an answer", stopDictation: "Stop dictation", listening: "Listening …", readAloud: "Read questions aloud locally", localSpeechUnavailable: "This browser does not currently offer verified on-device dictation. Please type your answer. No external speech recognition service is used.",
    localSpeechHint: "Dictation stays on this device. Check the transcribed text, then send it yourself.", speechError: "Local dictation could not start. Please check microphone permission or type your answer.",
    conversationalAnswer: "Your answer or question", send: "Send answer", sending: "Checking your answer …", clearText: "Discard text", assistantReply: "Assistant reply",
    beforeReady: "You can ask questions about the process first. Care observations are collected only after you confirm you are ready.",
    privacyBlocked: "This answer could not be safely redacted. It was not sent to the AI service or saved. Please rephrase without personal identifiers.",
    privacyUnavailable: "The local privacy filter is currently unavailable. Your answer was not sent to the AI service. Please try later or use the form.",
    turnError: "This answer could not be accepted. Please rephrase it or use the form.", filteredNotice: "Personal identifiers were removed locally before the AI request.",
    transcript: "This session’s conversation", you: "You", blank: "Not yet provided", section: "Section", reviewGate: "Conversation paused · your review is needed",
  },
};

const taskLabels: Record<string, { de: string; en: string }> = {
  select_clothes: { de: "Passende Kleidung auswählen", en: "Choose suitable clothes" },
  put_on_clothes: { de: "Kleidung anziehen", en: "Put clothes on" },
  remove_clothes: { de: "Kleidung ausziehen", en: "Take clothes off" },
  washing: { de: "Den Körper waschen", en: "Wash the body" },
  wash_body: { de: "Den Körper waschen", en: "Wash the body" },
  teeth: { de: "Zähne oder Prothese reinigen", en: "Clean teeth or dentures" },
  brush_teeth: { de: "Zähne oder Prothese reinigen", en: "Clean teeth or dentures" },
  teeth_or_dentures: { de: "Zähne oder Prothese reinigen", en: "Clean teeth or dentures" },
  showering: { de: "Duschen oder baden", en: "Shower or bathe" },
  shower: { de: "Duschen oder baden", en: "Shower or bathe" },
  shower_or_bath: { de: "Duschen oder baden", en: "Shower or bathe" },
  organize: { de: "Medikamente vorbereiten", en: "Organize medication" },
  prepare_medication: { de: "Medikamente vorbereiten", en: "Organize medication" },
  organise_medication: { de: "Medikamente vorbereiten", en: "Organize medication" },
  take: { de: "Medikamente einnehmen", en: "Take medication" },
  take_medication: { de: "Medikamente einnehmen", en: "Take medication" },
  plan_meals: { de: "Eine Mahlzeit planen", en: "Plan a meal" },
  prepare_food: { de: "Zutaten vorbereiten", en: "Prepare ingredients" },
  cook_meal: { de: "Eine Mahlzeit zubereiten", en: "Cook a meal" },
  cook: { de: "Eine Mahlzeit zubereiten", en: "Cook a meal" },
  prepare_meal: { de: "Eine Mahlzeit zubereiten", en: "Prepare a meal" },
  use_kitchen_safely: { de: "Küchengeräte sicher bedienen", en: "Use the kitchen safely" },
  transfers: { de: "Aufstehen und umsetzen", en: "Stand up and transfer" },
  get_up: { de: "Aufstehen", en: "Get up" },
  get_up_or_transfer: { de: "Aufstehen und umsetzen", en: "Get up or transfer" },
  walk_inside: { de: "In der Wohnung gehen", en: "Move around the home" },
  move_indoors: { de: "In der Wohnung gehen", en: "Move around the home" },
  move_around_home: { de: "In der Wohnung gehen", en: "Move around the home" },
  shopping: { de: "Besorgungen erledigen", en: "Obtain necessities" },
  plan_shopping: { de: "Benötigte Dinge planen", en: "Plan what to buy" },
  obtain_supplies: { de: "Notwendige Dinge besorgen", en: "Obtain necessities" },
  obtain_necessities: { de: "Notwendige Dinge besorgen", en: "Obtain necessities" },
  carry_groceries: { de: "Einkäufe nach Hause bringen", en: "Carry groceries home" },
  carry_purchases: { de: "Einkäufe nach Hause bringen", en: "Carry purchases home" },
  use_toilet: { de: "Toilette benutzen", en: "Use the toilet" },
  incontinence_care: { de: "Versorgung bei Inkontinenz", en: "Incontinence care" },
  eat_meal: { de: "Selbstständig essen", en: "Eat on their own" },
  clean_home: { de: "Wohnung reinigen", en: "Clean the home" },
  laundry: { de: "Wäsche waschen", en: "Do the laundry" },
  heating: { de: "Wohnung heizen", en: "Heat the home" },
  go_outside: { de: "Außer Haus gehen (z. B. Arzt)", en: "Go out (e.g. doctor)" },
  stay_safe_alone: { de: "Sicher allein bleiben", en: "Stay safely alone" },
};

function Icon({ name, size = 20 }: { name: "leaf" | "mic" | "arrow" | "check" | "shield" | "download" | "stop"; size?: number }) {
  const paths = {
    leaf: <><path d="M19 4c-8-1-14 3-14 8a6 6 0 0 0 6 6c5 0 9-6 8-14Z" /><path d="m5 20 9-10" /></>,
    mic: <><rect x="9" y="2" width="6" height="13" rx="3" /><path d="M5 10v2a7 7 0 0 0 14 0v-2M12 19v3M8 22h8" /></>,
    arrow: <><path d="M5 12h14m-5-5 5 5-5 5" /></>,
    check: <path d="m5 12 4 4L19 6" />,
    shield: <><path d="m12 2 8 3v7c0 5-8 10-8 10S4 17 4 12V5l8-3Z" /><path d="m8 12 3 3 5-6" /></>,
    download: <><path d="M12 3v12m-5-5 5 5 5-5M4 16v5h16v-5" /></>,
    stop: <rect x="6" y="6" width="12" height="12" rx="2" />,
  };
  return <svg width={size} height={size} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.6" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">{paths[name]}</svg>;
}

function humanField(key: string, lang: Language): string {
  const normalized = key.replace(/^facts\./, "");
  if (normalized === "source_quote") return words[lang].yourAnswer;
  if (normalized.startsWith("tasks.")) return taskLabels[normalized.slice(6)]?.[lang] ?? words[lang].tasks;
  return (words[lang] as Record<string, string>)[normalized] ?? taskLabels[normalized]?.[lang] ?? words[lang].structured;
}

function FactsForm({ question, initial, lang, busy, onSave, onCancel, review = false, revision }: {
  question: AssessmentQuestion; initial: Facts; lang: Language; busy: boolean;
  onSave: (facts: Facts, revision?: number) => Promise<boolean>; onCancel?: () => void; review?: boolean; revision?: number;
}) {
  const t = words[lang];
  const [facts, setFacts] = useState<Facts>(() => ({ ...initial, tasks: { ...initial.tasks } }));
  const [dirty, setDirty] = useState(false);
  const draftRevision = useRef<number | undefined>(undefined);
  const initialKey = JSON.stringify(initial);
  useEffect(() => {
    if (!dirty) setFacts({ ...initial, tasks: { ...initial.tasks } });
  }, [initialKey, dirty]);
  const update = (key: keyof Facts, value: Facts[keyof Facts]) => {
    if (!dirty) draftRevision.current = revision;
    setDirty(true);
    setFacts((previous) => ({ ...previous, [key]: value }));
  };
  const abilityOptions: Ability[] = ["independent", "partial", "dependent", "unknown"];
  const select = (key: "ability" | "frequency" | "source", options: string[]) => <label>
    <span className="field-label">{t[key]}</span>
    <select value={String(facts[key] ?? "")} onChange={(event) => update(key, event.target.value || null)} disabled={busy}>
      <option value="">{t.choose}</option>
      {options.map((option) => <option key={option} value={option}>{(t as Record<string, string>)[option]}</option>)}
    </select>
  </label>;
  return <form className="reply-form" onSubmit={async (event) => {
    event.preventDefault();
    if (await onSave(facts, draftRevision.current ?? revision)) setDirty(false);
    draftRevision.current = undefined;
  }}>
    <label><span className="field-label">{t.yourAnswer}</span>
      <textarea value={facts.source_quote ?? ""} maxLength={2000} onChange={(event) => update("source_quote", event.target.value)} placeholder={t.answerPlaceholder} disabled={busy} />
    </label>
    <p className="field-hint">{t.formHint}</p>
    <div className="field-grid">
      {select("ability", abilityOptions)}
      {select("frequency", ["daily", "weekly", "occasional", "not_applicable", "unknown"] satisfies Frequency[])}
      {(["physical_help", "guidance", "supervision"] as const).map((key) => <label key={key}>
        <span className="field-label">{t[key]}</span>
        <select disabled={busy} value={facts[key] == null ? "" : String(facts[key])} onChange={(event) => update(key, event.target.value === "" ? null : event.target.value === "true")}>
          <option value="">{t.choose}</option><option value="true">{t.yes}</option><option value="false">{t.no}</option>
        </select>
      </label>)}
      {question.id === "supervision" && <label>
        <span className="field-label">{t.dementia}</span>
        <select disabled={busy} value={facts.diagnosed_dementia == null ? "" : String(facts.diagnosed_dementia)} onChange={(event) => update("diagnosed_dementia", event.target.value === "" ? null : event.target.value === "true")}>
          <option value="">{t.choose}</option><option value="true">{t.yes}</option><option value="false">{t.no}</option>
        </select>
      </label>}
      {select("source", ["self", "relative", "caregiver", "unknown"] satisfies Source[])}
      <label className="wide"><span className="field-label">{t.reason}</span>
        <input type="text" disabled={busy} maxLength={1000} value={facts.reason ?? ""} onChange={(event) => update("reason", event.target.value)} />
      </label>
      {question.subtasks.map((task, index) => <label key={task}>
        <span className="field-label">{taskLabels[task]?.[lang] ?? `${t.tasks} ${index + 1}`}</span>
        <select disabled={busy} value={facts.tasks?.[task] ?? ""} onChange={(event) => {
          if (!dirty) draftRevision.current = revision;
          setDirty(true);
          setFacts((previous) => {
            const tasks = { ...previous.tasks };
            if (event.target.value) tasks[task] = event.target.value as Ability;
            else delete tasks[task];
            return { ...previous, tasks };
          });
        }}>
          <option value="">{t.choose}</option>
          {abilityOptions.map((option) => <option key={option} value={option}>{t[option]}</option>)}
        </select>
      </label>)}
      <label className="wide"><span className="field-label">{t.aids}</span>
        <input type="text" disabled={busy} maxLength={1000} value={facts.aids ?? ""} onChange={(event) => update("aids", event.target.value)} />
      </label>
      <label className="wide"><span className="field-label">{t.notes}</span>
        <textarea disabled={busy} maxLength={1000} value={facts.notes ?? ""} onChange={(event) => update("notes", event.target.value)} />
      </label>
      {(facts.ability === "unknown" || facts.unknown_reason) && <label className="wide"><span className="field-label">{t.unknown_reason}</span>
        <textarea disabled={busy} maxLength={1000} value={facts.unknown_reason ?? ""} onChange={(event) => update("unknown_reason", event.target.value)} />
      </label>}
    </div>
    <div className="form-actions">
      {onCancel ? <button type="button" className="btn secondary" onClick={onCancel} disabled={busy}>{t.cancel}</button> : <span />}
      <button type="submit" className="btn primary" disabled={busy}>{busy ? t.saving : review ? t.applyEdit : t.save}<Icon name="arrow" size={17} /></button>
    </div>
  </form>;
}

function AnswerDetails({ answer, facts = answer.facts, lang }: { answer: AssessmentAnswer; facts?: Facts; lang: Language }) {
  const t = words[lang];
  const display = (value: unknown): string => {
    if (value === true) return t.yes;
    if (value === false) return t.no;
    if (value == null || value === "") return t.blank;
    return (t as Record<string, string>)[String(value)] ?? String(value);
  };
  if (facts.ability === "unknown" || (!facts.ability && answer.status === "unknown")) return <>
    <p className="source-quote">{facts.unknown_reason || facts.reason || t.unknown}</p>
    <dl className="review-facts"><div><dt>{t.source}:</dt><dd>{display(facts.source)}</dd></div></dl>
  </>;
  return <>
    {facts.source_quote && <blockquote className="source-quote">“{facts.source_quote}”</blockquote>}
    <dl className="review-facts">
      {(["ability", "frequency", "physical_help", "guidance", "supervision", "source", "reason", "aids", "notes"] as const).map((key) =>
        facts[key] != null && facts[key] !== "" && <div key={key}><dt>{t[key]}:</dt><dd>{display(facts[key])}</dd></div>)}
      {Object.entries(facts.tasks ?? {}).map(([key, value]) => <div key={key}><dt>{taskLabels[key]?.[lang] ?? t.tasks}:</dt><dd>{display(value)}</dd></div>)}
    </dl>
  </>;
}

function SectionReview({ section, session, lang, busy, onConfirm }: {
  section: AssessmentSection; session: AssessmentSession; lang: Language; busy: boolean;
  onConfirm: (corrections: Record<string, Facts>) => Promise<boolean>;
}) {
  const t = words[lang];
  const [corrections, setCorrections] = useState<Record<string, Facts>>({});
  const [editing, setEditing] = useState<string | null>(null);
  const last = section.id === session.sections[session.sections.length - 1]?.id;
  return <>
    <span className="eyebrow">{section.title[lang]}</span>
    <h2 style={{ marginTop: 12 }}>{t.reviewTitle}</h2>
    <p className="review-intro">{t.reviewIntro}</p>
    {section.questions.map((question) => {
      const answer = session.answers[question.id];
      if (!answer) return null;
      const facts = corrections[question.id] ?? answer.facts;
      const unknown = facts.ability === "unknown";
      return <article className="review-answer" key={question.id}>
        <div className="review-answer-head"><h3>{question.label[lang]}</h3>
          <span className={`answer-badge ${unknown ? "unknown" : ""}`}>{unknown ? t.unknown : corrections[question.id] ? t.edited : t.pendingReview}</span>
        </div>
        {editing === question.id ? <FactsForm key={question.id} question={question} initial={facts} lang={lang} busy={busy} review onCancel={() => setEditing(null)} onSave={async (edited) => {
          setCorrections((current) => ({ ...current, [question.id]: edited }));
          setEditing(null);
          return true;
        }} /> : <><AnswerDetails answer={answer} facts={facts} lang={lang} /><button className="quiet-link" onClick={() => setEditing(question.id)} disabled={busy || editing !== null}>{t.edit}</button></>}
      </article>;
    })}
    {editing && <p className="field-hint">{t.unsavedEdit}</p>}
    <div className="review-actions"><button className="btn primary" disabled={busy || editing !== null} onClick={() => void onConfirm(corrections)}>
      {busy ? t.saving : last ? t.confirmFinish : t.confirmNext}<Icon name="arrow" size={18} />
    </button></div>
  </>;
}

function Progress({ session, lang }: { session: AssessmentSession; lang: Language }) {
  const t = words[lang];
  const all = session.sections.flatMap((section) => section.questions);
  const addressed = all.filter((question) => {
    const status = session.answers[question.id]?.status;
    return status && status !== "partial";
  }).length;
  return <aside className="progress-panel" aria-label={t.progress}>
    <div className="progress-label"><span>{t.progress}</span><strong>{addressed}/{all.length}</strong></div>
    <div className="progress-track" role="progressbar" aria-label={t.progress} aria-valuemin={0} aria-valuemax={all.length} aria-valuenow={addressed}><div className="progress-fill" style={{ width: `${addressed / all.length * 100}%` }} /></div>
    <ol className="section-progress">{session.sections.map((section, index) => <li key={section.id}>
      <div className="section-title"><span>0{index + 1}</span>{section.title[lang]}</div>
      <ul className="question-progress">{section.questions.map((question) => {
        const answer = session.answers[question.id];
        const done = answer && answer.status !== "partial";
        const active = session.question_id === question.id;
        return <li key={question.id} className={[active ? "active" : "", done ? "done" : "", answer?.status === "unknown" ? "unknown" : ""].join(" ")} aria-current={active ? "step" : undefined}>
          <span className="question-dot">{answer?.status === "unknown" ? "?" : done ? <Icon name="check" size={11} /> : ""}</span>{question.label[lang]}
        </li>;
      })}</ul>
    </li>)}</ol>
    <p className="progress-footnote">{t.progressNote}</p>
  </aside>;
}

export default function AssessmentApp() {
  const [lang, setLang] = useState<Language>(() => new URLSearchParams(window.location.search).get("lang") === "en" ? "en" : "de");
  const [config, setConfig] = useState<AssessmentConfig | null>(null);
  const [configError, setConfigError] = useState(false);
  const [consent, setConsent] = useState(false);
  const [session, setSession] = useState<AssessmentSession | null>(null);
  const [access, setAccess] = useState<SessionAccess | null>(null);
  const accessRef = useRef<SessionAccess | null>(null);
  const sessionRef = useRef<AssessmentSession | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [unknownReason, setUnknownReason] = useState("");
  const [unknownSource, setUnknownSource] = useState<Source | "">("");
  const [conversationEnabled, setConversationEnabled] = useState(false);
  const [speechEnabled, setSpeechEnabled] = useState(false);
  const [turnText, setTurnText] = useState("");
  const [reply, setReply] = useState("");
  const [history, setHistory] = useState<Array<{ role: "user" | "assistant"; text: string }>>([]);
  const turnRevision = useRef<number | null>(null);
  const spokenPrompt = useRef("");
  const speech = useLocalSpeech(lang);
  const t = words[lang];

  const loadConfig = useCallback(async () => {
    setConfigError(false);
    try { setConfig(await getAssessmentConfig()); }
    catch { setConfigError(true); }
  }, []);
  useEffect(() => { void loadConfig(); }, [loadConfig]);
  useEffect(() => { document.documentElement.lang = lang; }, [lang]);
  useEffect(() => { sessionRef.current = session; }, [session]);

  const accept = useCallback((next: AssessmentSession) => {
    if (accessRef.current?.id !== next.id) return;
    setSession((current) => current && current.id === next.id && current.revision > next.revision ? current : next);
  }, []);

  const clearSession = useCallback(() => {
    speech.stop();
    setConversationEnabled(false);
    setSpeechEnabled(false);
    setTurnText(""); setReply(""); setHistory([]);
    turnRevision.current = null;
    spokenPrompt.current = "";
    accessRef.current = null;
    sessionRef.current = null;
    setAccess(null);
    setSession(null);
    setConsent(false);
  }, [speech.stop]);

  useEffect(() => {
    const onPageHide = () => {
      const current = accessRef.current;
      clearSession();
      if (current) void deleteAssessment(current, true).catch(() => {});
    };
    window.addEventListener("pagehide", onPageHide);
    return () => window.removeEventListener("pagehide", onPageHide);
  }, [clearSession]);

  useEffect(() => {
    if (!access) return;
    let running = false;
    const timer = window.setInterval(async () => {
      if (running || document.hidden) return;
      running = true;
      try { accept(await getAssessment(access)); }
      catch (cause) {
        if (accessRef.current?.id !== access.id) return;
        if (cause instanceof AssessmentError && (cause.status === 404 || cause.status === 401 || cause.status === 410)) {
          clearSession();
          setNotice(words[lang].expired);
        }
      } finally { running = false; }
    }, 1500);
    return () => window.clearInterval(timer);
  }, [access, accept, clearSession, lang]);

  useEffect(() => {
    setUnknownReason(""); setUnknownSource(""); setTurnText(""); setReply("");
    turnRevision.current = null;
  }, [session?.question_id, session?.phase]);

  useEffect(() => {
    if (!session || !speechEnabled || !speech.canSpeak || (session.phase !== "awaiting_ready" && session.phase !== "interview")) {
      speech.stop();
      spokenPrompt.current = "";
      return;
    }
    const key = `${session.id}:${session.phase}:${session.question_id ?? ""}`;
    if (spokenPrompt.current === key) return;
    const prompt = session.phase === "awaiting_ready" ? words[lang].readyText
      : session.sections.flatMap((item) => item.questions).find((item) => item.id === session.question_id)?.prompt[lang];
    if (prompt) void speech.speak(prompt).then((spoken) => { if (spoken) spokenPrompt.current = key; });
  }, [session?.id, session?.phase, session?.question_id, speechEnabled, speech.canSpeak, speech.speak, speech.stop, lang]);

  async function run(action: () => Promise<AssessmentSession>, conversational = false): Promise<boolean> {
    if (!access || busy) return false;
    const currentAccess = access;
    setBusy(true);
    setError("");
    setNotice("");
    speech.stop();
    try {
      const next = await action();
      accept(next);
      if (next.phase === "interview" && next.question_id && next.answers[next.question_id]?.status === "partial") setNotice(t.savedPartial);
      return true;
    } catch (cause) {
      if (accessRef.current?.id !== currentAccess.id) return false;
      if (cause instanceof AssessmentError && cause.status === 409) {
        try { accept(await getAssessment(currentAccess)); } catch { /* Keep the last known snapshot if refresh fails. */ }
        setError(t.stale);
      } else if (cause instanceof AssessmentError && (cause.status === 404 || cause.status === 401 || cause.status === 410)) {
        clearSession();
        setNotice(t.expired);
      } else if (cause instanceof AssessmentError && cause.privacyStatus === "blocked") {
        setError(t.privacyBlocked);
      } else if (cause instanceof AssessmentError && cause.privacyStatus === "unavailable") {
        setError(t.privacyUnavailable);
      } else {
        setError(conversational ? t.turnError : cause instanceof AssessmentError && cause.status === 422 ? cause.message : t.genericError);
      }
      return false;
    } finally { setBusy(false); }
  }

  async function submitTurn() {
    if (!access || !session || busy || !turnText.trim() || !config?.assistant_available) return;
    const current = session;
    const currentAccess = access;
    const outcome: { result?: Awaited<ReturnType<typeof sendConversationTurn>> } = {};
    const success = await run(async () => {
      outcome.result = await sendConversationTurn(currentAccess, turnRevision.current ?? current.revision, turnText.trim());
      return outcome.result.session;
    }, true);
    turnRevision.current = null;
    const result = outcome.result;
    if (!success || !result || accessRef.current?.id !== currentAccess.id) return;
    // Retain only the server-filtered text. Raw dictation never enters history.
    setTurnText("");
    setReply(result.reply);
    const safe = result;
    setHistory((lines) => [...lines, { role: "user" as const, text: safe.redacted_text }, { role: "assistant" as const, text: safe.reply }].slice(-16));
    if (result.privacy_redacted) setNotice(t.filteredNotice);
    if (speechEnabled && result.session.phase === current.phase && result.session.question_id === current.question_id) speech.speak(result.reply);
  }

  async function start(withAssistant: boolean) {
    if (!consent || busy) return;
    setBusy(true); setError(""); setNotice("");
    try {
      const result = await startAssessment(lang);
      const nextAccess = { id: result.session.id, token: result.access_token };
      accessRef.current = nextAccess;
      sessionRef.current = result.session;
      setAccess(nextAccess); setSession(result.session); setConversationEnabled(withAssistant);
      setSpeechEnabled(withAssistant && speech.canSpeak);
    } catch { setError(t.loadError); }
    finally { setBusy(false); }
  }

  async function finish() {
    if (!access || busy) return;
    setBusy(true); setError("");
    speech.stop();
    setTurnText(""); setReply(""); setHistory([]); turnRevision.current = null;
    try {
      await deleteAssessment(access);
      clearSession();
      setNotice(t.deleted);
    } catch (cause) {
      if (cause instanceof AssessmentError && (cause.status === 404 || cause.status === 410)) {
        clearSession(); setNotice(t.deleted);
      } else setError(t.genericError);
    } finally { setBusy(false); }
  }

  const section = session?.sections.find((item) => item.id === session.section_id);
  const question = section?.questions.find((item) => item.id === session?.question_id);
  const questionNumber = session ? session.sections.flatMap((item) => item.questions).findIndex((item) => item.id === session.question_id) + 1 : 0;
  const totalQuestions = session?.sections.reduce((total, item) => total + item.questions.length, 0) ?? 6;
  const reviewPhase = session?.phase === "section_review";

  const conversationPanel = config?.assistant_available && <details className="conversation-panel" open={conversationEnabled} onToggle={(event) => setConversationEnabled(event.currentTarget.open)}>
    <summary>{t.conversationalAnswer}</summary>
    {session?.phase === "awaiting_ready" && <p className="field-hint">{t.beforeReady}</p>}
    {reply && <div className="message info assistant-reply" role="status"><strong>{t.assistantReply}</strong><p>{reply}</p></div>}
    <form onSubmit={(event) => { event.preventDefault(); void submitTurn(); }}>
      <label><span className="field-label">{t.conversationalAnswer}</span><textarea value={turnText} disabled={busy} maxLength={4000} placeholder={t.answerPlaceholder} onChange={(event) => {
        if (turnRevision.current === null) turnRevision.current = session?.revision ?? null;
        setTurnText(event.target.value);
      }} /></label>
      <div className="form-actions">
        <div className="dictation-actions">
          {speech.availability === "available" && <button className="btn secondary" type="button" disabled={busy} onClick={() => {
            if (speech.listening) speech.stop();
            else {
              const revision = session?.revision ?? null;
              void speech.listen((text) => { turnRevision.current = revision; setTurnText(text); });
            }
          }}><Icon name={speech.listening ? "stop" : "mic"} size={17} />{speech.listening ? t.stopDictation : t.dictate}</button>}
          {turnText && <button type="button" className="quiet-link" disabled={busy} onClick={() => { speech.stop(); setTurnText(""); turnRevision.current = null; }}>{t.clearText}</button>}
        </div>
        <button type="submit" className="btn primary" disabled={busy || !turnText.trim() || speech.listening}>{busy ? t.sending : t.send}<Icon name="arrow" size={17} /></button>
      </div>
      <p className="field-hint">{speech.listening ? t.listening : speech.availability === "checking" ? t.voiceChecking : speech.availability === "available" ? t.localSpeechHint : t.localSpeechUnavailable}</p>
    </form>
  </details>;

  return <div className="assessment-shell">
    <header className="app-header">
      <span className="brand-mark"><Icon name="leaf" size={25} /></span>
      <div className="brand-name">{t.name}<span className="brand-subtitle">{t.subtitle}</span></div>
      <div className="header-actions"><span className="prototype-badge">{t.prototype}</span>
        <div className="language-switch" aria-label={lang === "de" ? "Sprache" : "Language"}>
          {(["de", "en"] as const).map((value) => <button key={value} className={lang === value ? "selected" : ""} disabled={!!session || busy} onClick={() => setLang(value)} aria-pressed={lang === value}>{value.toUpperCase()}</button>)}
        </div>
      </div>
    </header>
    <main className="app-main">
      {error && <div className="message error" role="alert">{error}</div>}
      {notice && <div className="message info" role="status">{notice}</div>}
      {!session ? <div className="welcome-layout">
        <section className="welcome-copy"><span className="eyebrow">{t.eyebrow}</span>
          <h1>{t.title.split("\n").map((line, index) => <span key={line}>{index > 0 && <br />}{line}</span>)}</h1>
          <p>{t.intro}</p>
          <div className="welcome-steps">{[1, 2, 3].map((number) => <div className="welcome-step" key={number}>
            <span className="step-number">0{number}</span><div><strong>{(t as Record<string, string>)[`step${number}`]}</strong><p>{(t as Record<string, string>)[`step${number}Text`]}</p></div>
          </div>)}</div>
        </section>
        <section className="start-card"><div className="voice-illustration"><Icon name="mic" size={32} /></div>
          <h2>{t.startTitle}</h2><p>{t.startText}</p>
          {configError && <div className="message error" role="alert">{t.loadError}<br /><button className="quiet-link" onClick={() => void loadConfig()}>{t.retry}</button></div>}
          <label className="consent-row"><input type="checkbox" checked={consent} onChange={(event) => setConsent(event.target.checked)} disabled={busy} /><span>{t.consent}</span></label>
          <button className="btn primary full" disabled={!consent || busy || !config?.assistant_available} onClick={() => void start(true)}><Icon name="arrow" size={18} />{busy ? t.starting : t.voiceStart}</button>
          <button className="btn secondary full" disabled={!consent || busy || !config} onClick={() => void start(false)}>{busy ? t.starting : t.typedStart}<Icon name="arrow" size={18} /></button>
          {config && !config.assistant_available && <p className="field-hint" style={{ marginTop: 14 }}>{t.voiceUnavailable}</p>}
          <div className="privacy-note"><Icon name="shield" size={16} /><span>{t.privacy}</span></div>
        </section>
      </div> : <>
        <div className="interview-heading"><div><span className="eyebrow">{t.preparation}</span><h1>{t.interview}</h1></div>
          <span className="session-status"><span className="status-dot" />{t.session}</span>
        </div>
        <div className="interview-layout"><Progress session={session} lang={lang} />
          <div>
            <section className="interview-card" aria-busy={busy}>
              <div className="assistant-label"><span><span className="assistant-avatar"><Icon name="leaf" size={17} /></span>{t.assistant}</span>
                {session.phase === "interview" && <span>{t.question} {questionNumber} {t.of} {totalQuestions}</span>}
              </div>
              {session.phase === "awaiting_ready" && <><h2>{t.readyTitle}</h2><p className="review-intro">{t.readyText}</p>
                <button className="btn primary" disabled={busy} onClick={() => access && void run(() => readyAssessment(access, session.revision))}>{t.ready}<Icon name="arrow" size={18} /></button>
                <p className="field-hint" style={{ marginTop: 12 }}>{t.readyNote}</p>
                {conversationPanel}
              </>}
              {session.phase === "interview" && question && <>
                <p className="question-prompt">{question.prompt[lang]}</p>
                <details className="guidance"><summary>{t.explain}</summary><p style={{ marginTop: 10 }}>{question.guidance[lang]}</p></details>
                {session.missing_fields.length > 0 && <div className="message info" role="status">{t.missing} {session.missing_fields.map((field) => humanField(field, lang)).join(", ")}.</div>}
                {conversationPanel}
                {conversationEnabled && session.answers[question.id] && <AnswerDetails answer={session.answers[question.id]} lang={lang} />}
                <details className="structured-form" open={!conversationEnabled}>
                  <summary>{t.structured}</summary>
                  <FactsForm key={question.id} question={question} initial={session.answers[question.id]?.facts ?? {}} lang={lang} busy={busy} revision={session.revision} onSave={(facts, revision) => access ? run(() => saveAssessmentAnswer(access, revision ?? session.revision, question.id, facts)) : Promise.resolve(false)} />
                </details>
                <details className="unknown-form"><summary>{t.unknownTitle}</summary><div className="unknown-fields">
                  <label><span className="field-label">{t.unknown_reason}</span><textarea value={unknownReason} onChange={(event) => setUnknownReason(event.target.value)} maxLength={1000} placeholder={t.unknownHint} disabled={busy} /></label>
                  <label><span className="field-label">{t.source}</span><select value={unknownSource} onChange={(event) => setUnknownSource(event.target.value as Source | "")} disabled={busy}>
                    <option value="">{t.choose}</option>{(["self", "relative", "caregiver", "unknown"] as const).map((value) => <option key={value} value={value}>{t[value]}</option>)}
                  </select></label>
                  <button className="btn" disabled={busy || !unknownReason.trim() || !unknownSource} onClick={() => access && unknownSource && void run(() => markAssessmentUnknown(access, session.revision, question.id, unknownReason, unknownSource))}>{t.unknownSave}</button>
                </div></details>
              </>}
              {reviewPhase && section && <SectionReview key={section.id} section={section} session={session} lang={lang} busy={busy} onConfirm={(corrections) => access ? run(() => confirmAssessmentSection(access, session.revision, section.id, corrections)) : Promise.resolve(false)} />}
              {session.phase === "completed" && <>
                <div className="completed-mark"><Icon name="check" size={28} /></div><h2>{t.completedTitle}</h2><p className="review-intro">{t.completedIntro}</p>
                <EstimateCard access={access} lang={lang} revision={session.revision} />
                <div className="report-note">{t.reportNote}</div>
                <div className="completed-actions"><button className="btn primary" disabled={busy} onClick={async () => {
                  if (!access) return;
                  setBusy(true); setError("");
                  try { await downloadAssessmentReport(access); setNotice(t.downloaded); }
                  catch { setError(t.genericError); } finally { setBusy(false); }
                }}><Icon name="download" size={18} />{t.download}</button><button className="btn secondary" disabled={busy} onClick={() => void finish()}>{t.end}</button></div>
                <details className="section-review-summary"><summary>{t.reviewAll}</summary>
                  {session.sections.map((item) => <div key={item.id} style={{ marginTop: 24 }}><h3>{item.title[lang]}</h3>
                    {item.questions.map((q) => { const answer = session.answers[q.id]; return answer ? <article className="review-answer" key={q.id}><div className="review-answer-head"><h3>{q.label[lang]}</h3><span className={`answer-badge ${answer.status === "unknown" ? "unknown" : ""}`}>{answer.status === "unknown" ? t.unknown : t.confirmed}</span></div><AnswerDetails answer={answer} lang={lang} /></article> : null; })}
                  </div>)}
                </details>
              </>}
            </section>
            {session.phase !== "completed" && <div className="voice-controls"><span className="voice-caption"><span className={`voice-meter ${speech.listening ? "live" : ""}`} aria-hidden="true"><i /><i /><i /><i /><i /></span>
              {reviewPhase ? t.voicePaused : speech.listening ? t.listening : speech.availability === "checking" ? t.voiceChecking : speech.availability === "available" ? t.voiceAvailable : t.voice}
            </span>
              {speech.canSpeak && !reviewPhase && <label className="read-aloud-toggle"><input type="checkbox" checked={speechEnabled} onChange={(event) => setSpeechEnabled(event.target.checked)} />{t.readAloud}</label>}
              {reviewPhase && <span className="field-hint">{t.reviewGate}</span>}
            </div>}
            {speech.error && session.phase !== "completed" && <p className="message error" role="alert" style={{ marginTop: 12 }}>{t.speechError}</p>}
            {history.length > 0 && <details style={{ marginTop: 16 }}><summary className="quiet-link">{t.transcript}</summary><div className="transcript" aria-live="polite">{history.map((line, index) => <p key={index}><strong>{line.role === "user" ? t.you : t.assistant}: </strong>{line.text}</p>)}</div></details>}
            {session.phase !== "completed" && <button className="quiet-link" style={{ marginTop: 22 }} disabled={busy} onClick={() => void finish()}>{t.end}</button>}
          </div>
        </div>
      </>}
      <footer className="app-footer"><p>{t.disclaimer}</p>{!session && <a className="quiet-link" href="?demo=legacy">{t.legacy}</a>}</footer>
    </main>
  </div>;
}
