import type { AssessmentAnswer, Language } from "./assessmentTypes";

export const voiceCopy = {
  de: {
    name: "Pflegegeld Assistent", start: "Gespräch beginnen", hint: "In Ihrem Tempo. Eine Frage nach der anderen.",
    privacy: "Mit dem Start stimmen Sie der vorübergehenden Verarbeitung zu. Texte werden vor KI- und Sprachanfragen auf dem Server gefiltert.",
    greeting: "Hallo, darf ich Ihnen ein paar Fragen stellen?",
    placeholder: "Oder schreiben Sie Ihre Antwort …", send: "Senden", mic: "Antwort aufnehmen", stop: "Aufnahme beenden und senden",
    listening: "Ich höre zu. Tippen Sie zum Beenden, oder machen Sie eine Sprechpause.", thinking: "Einen Moment …", speaking: "Der Assistent spricht",
    localUnavailable: "Lokale Spracherkennung nicht verfügbar. Bitte schreiben Sie Ihre Antwort.", voiceUnavailable: "Sprachausgabe nicht verfügbar. Die Buchstaben erscheinen als Text.",
    localVoiceFallback: "Lokale Ersatzstimme. Die Texteinblendung ist näherungsweise abgestimmt.",
    voicePlanRequired: "Diese ElevenLabs-Bibliotheksstimme benötigt für die API-Nutzung ein kostenpflichtiges Abo.",
    voiceBillingRequired: "ElevenLabs verlangt für diese Stimme eine Zahlung oder API-Guthaben.",
    voiceAccessDenied: "ElevenLabs hat den Zugriff auf die Sprachausgabe abgelehnt.",
    remoteVoiceUnavailable: "Die ElevenLabs-Sprachausgabe ist derzeit nicht verfügbar.",
    recordingStarting: "Mikrofon wird gestartet …", serverSpeechUnavailable: "Spracherkennung auf dem Server ist noch nicht eingerichtet. Bitte schreiben Sie Ihre Antwort.",
    recordingSecure: "Bitte öffnen Sie den HTTPS-Link, um das Mikrofon zu verwenden.", recordingUnsupported: "Dieser Browser unterstützt keine Mikrofonaufnahme. Bitte schreiben Sie Ihre Antwort.",
    recordingHint: "Tippen Sie zum Sprechen. Nach einer Sprechpause wird die Aufnahme gesendet.", recordingPermission: "Bitte erlauben Sie den Mikrofonzugriff im Browser.",
    recordingTooLarge: "Bitte nehmen Sie eine kürzere Antwort auf.", recordingEmpty: "Die Aufnahme war leer. Bitte versuchen Sie es erneut.", recordingFailed: "Die Aufnahme ist fehlgeschlagen. Bitte versuchen Sie es erneut oder schreiben Sie Ihre Antwort.",
    reviewIntro: "Nehmen Sie sich einen Moment, um Ihre Angaben zu prüfen. Markieren Sie die Antworten, die wir wiederholen sollen, oder fahren Sie fort.",
    review: "Stimmt das so?", reviewHint: "Markieren Sie, was wir noch einmal besprechen sollen.", continue: "Weiter", repeat: "Diese Schritte wiederholen",
    complete: "Vielen Dank. Beide Abschnitte sind bestätigt. Ihr Bericht steht jetzt zum Herunterladen bereit.",
    done: "Ihr Bericht ist bereit.", download: "PDF herunterladen", finish: "Beenden", close: "Gespräch beenden",
    expired: "Die Sitzung ist abgelaufen. Bitte beginnen Sie erneut.", unavailable: "Der Assistent ist noch nicht eingerichtet. Bis dahin können Sie das Formular nutzen.",
    generic: "Das hat nicht geklappt. Bitte versuchen Sie es noch einmal.",
    apiLimit: "Das Nutzungslimit des KI-Dienstes wurde erreicht. Bitte prüfen Sie API-Guthaben und Nutzungslimits im OpenAI-Konto des Servers oder versuchen Sie es später erneut.",
    aiUnavailable: "Der KI-Dienst ist derzeit nicht verfügbar. Bitte prüfen Sie die API-Einstellungen des Servers oder versuchen Sie es später erneut.",
    blocked: "Bitte antworten Sie erneut, ohne persönliche Kennzeichen. Die Antwort wurde nicht an den KI-Dienst gesendet.",
    filterUnavailable: "Der lokale Datenschutzfilter ist nicht verfügbar. Ihre Antwort wurde nicht an den KI-Dienst gesendet. Bitte versuchen Sie es später erneut.",
    stale: "Die Angaben haben sich geändert. Wir setzen bei der aktuellen Frage fort.", form: "Formular verwenden", unknown: "Unbekannt", source: "Quelle",
    ability: { independent: "Selbstständig", partial: "Teilweise Unterstützung", dependent: "Vollständige Unterstützung", unknown: "Unbekannt" },
    frequency: { daily: "Täglich", weekly: "Wöchentlich", occasional: "Gelegentlich", not_applicable: "Keine Unterstützung nötig", unknown: "Häufigkeit unbekannt" },
    physical: "Körperliche Hilfe", guidance: "Erinnerung / Anleitung", supervision: "Aufsicht", yes: "ja", no: "nein",
    sources: { self: "betroffene Person", relative: "Angehörige", caregiver: "Betreuungsperson", unknown: "unbekannt" },
  },
  en: {
    name: "Pflegegeld Assistant", start: "Start a conversation", hint: "At your pace. One question at a time.",
    privacy: "Starting agrees to temporary processing. Text is filtered on the server before AI and speech requests.",
    greeting: "Hello, would you mind answering a couple of questions for me?",
    placeholder: "Or type your answer …", send: "Send", mic: "Record your answer", stop: "Finish recording and send",
    listening: "I'm listening. Tap to finish, or pause when you're done.", thinking: "One moment …", speaking: "The assistant is speaking",
    localUnavailable: "On-device speech recognition is unavailable. Please type your answer.", voiceUnavailable: "Speech playback is unavailable. The letters will appear as text.",
    localVoiceFallback: "Using a local backup voice. Caption timing is approximate.",
    voicePlanRequired: "This ElevenLabs library voice requires a paid plan for API use.",
    voiceBillingRequired: "ElevenLabs requires payment or API credits for this voice.",
    voiceAccessDenied: "ElevenLabs denied access to speech generation.",
    remoteVoiceUnavailable: "ElevenLabs speech is currently unavailable.",
    recordingStarting: "Starting the microphone …", serverSpeechUnavailable: "Server speech recognition isn't configured yet. Please type your answer.",
    recordingSecure: "Please open the HTTPS link to use the microphone.", recordingUnsupported: "This browser doesn't support microphone recording. Please type your answer.",
    recordingHint: "Tap to speak. A pause finishes and sends your recording.", recordingPermission: "Please allow microphone access in your browser.",
    recordingTooLarge: "Please record a shorter answer.", recordingEmpty: "The recording was empty. Please try again.", recordingFailed: "Recording failed. Please try again or type your answer.",
    reviewIntro: "Let's take a moment to check what we recorded. Select any answers you'd like to repeat, or continue when everything looks right.",
    review: "Does this look right?", reviewHint: "Select anything we should talk through again.", continue: "Continue", repeat: "Repeat these steps",
    complete: "Thank you. Both sections are confirmed. Your report is ready to download.",
    done: "Your report is ready.", download: "Download PDF", finish: "Finish", close: "End conversation",
    expired: "This session has expired. Please start again.", unavailable: "The assistant isn't configured yet. You can use the form in the meantime.",
    generic: "That didn't work. Please try again.",
    apiLimit: "The AI service's usage limit has been reached. Please check API credits and limits in the server's OpenAI account, or try again later.",
    aiUnavailable: "The AI service is currently unavailable. Please check the server's API settings or try again later.",
    blocked: "Please answer again without personal identifiers. This answer was not sent to the AI service.",
    filterUnavailable: "The local privacy filter is unavailable. Your answer was not sent to the AI service. Please try again later.",
    stale: "The observations have changed. We'll return to the current question.", form: "Use the form", unknown: "Unknown", source: "Source",
    ability: { independent: "Independent", partial: "Some assistance", dependent: "Full assistance", unknown: "Unknown" },
    frequency: { daily: "Daily", weekly: "Weekly", occasional: "Occasionally", not_applicable: "No assistance needed", unknown: "Frequency unknown" },
    physical: "Physical help", guidance: "Reminders / guidance", supervision: "Supervision", yes: "yes", no: "no",
    sources: { self: "person receiving care", relative: "relative", caregiver: "caregiver", unknown: "unknown" },
  },
};

const tasks: Record<string, [string, string]> = {
  select_clothes: ["Kleidung auswählen", "Choosing clothes"], put_on_clothes: ["Ankleiden", "Dressing"], remove_clothes: ["Auskleiden", "Undressing"],
  washing: ["Waschen", "Washing"], teeth_or_dentures: ["Zähne / Prothesen", "Teeth / dentures"], shower_or_bath: ["Duschen / Baden", "Showering / bathing"],
  organise_medication: ["Medikamente organisieren", "Organising medication"], take_medication: ["Medikamente einnehmen", "Taking medication"],
  prepare_meal: ["Mahlzeit zubereiten", "Preparing a meal"], use_kitchen_safely: ["Küche sicher benutzen", "Kitchen safety"],
  get_up_or_transfer: ["Aufstehen / Umsetzen", "Getting up / transferring"], move_around_home: ["In der Wohnung bewegen", "Moving indoors"],
  obtain_necessities: ["Notwendiges besorgen", "Obtaining essentials"], carry_purchases: ["Einkäufe transportieren", "Carrying purchases"],
};

export function summarizeAnswer(answer: AssessmentAnswer, lang: Language): string[] {
  const t = voiceCopy[lang], f = answer.facts;
  if (f.ability === "unknown") return [`${t.unknown}: ${f.unknown_reason || t.unknown}`, f.source ? `${t.source}: ${t.sources[f.source]}` : ""];
  return [
    [f.ability ? t.ability[f.ability] : t.unknown, f.frequency ? t.frequency[f.frequency] : "", f.reason]
      .filter((value, index, values) => value && values.findIndex((item) => item?.trim().toLowerCase() === value.trim().toLowerCase()) === index).join(" · "),
    f.ability === "independent" ? "" : ([["physical_help", t.physical], ["guidance", t.guidance], ["supervision", t.supervision]] as const)
      .map(([key, label]) => `${label}: ${f[key] == null ? t.unknown : f[key] ? t.yes : t.no}`).join(" · "),
    f.ability === "independent" ? "" : Object.entries(f.tasks ?? {}).map(([id, value]) => `${tasks[id]?.[lang === "de" ? 0 : 1] ?? t.unknown}: ${t.ability[value]}`).join(" · "),
    [f.aids, f.notes].filter(Boolean).join(" · "),
    f.source ? `${t.source}: ${t.sources[f.source]}` : "",
  ].filter(Boolean);
}
