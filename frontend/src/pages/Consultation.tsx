import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Mic, Square } from "lucide-react";
import { useEffect, useLayoutEffect, useRef, useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import { api, ApiError } from "../api/client";
import { AudioPlayer } from "../components/AudioPlayer";
import { SummaryFailureNotice } from "../components/SummaryFailureNotice";
import { useSession } from "../stores/session";
import type { SpeechPayload } from "../types";

type Profile = {
  display_name: string;
  age: number | null;
  sex: string | null;
  medical_history: string;
  medications: string;
  allergies: string;
  synthetic: boolean;
};

type Message = {
  id: string;
  role: string;
  content: string;
  created_at?: string;
  metadata?: {
    language_code?: string;
    original_transcript?: string;
    is_language_switch?: boolean;
    mixed_language?: boolean;
  };
};
type Summary = Record<string, unknown> & { notice?: string };
type Consultation = {
  id: string;
  status: string;
  summary_status: string;
  language: string;
  preferred_language?: string;
  detected_language?: string;
  language_detection_confidence?: number | null;
  is_language_switch?: boolean;
  mixed_language?: boolean;
  summary_language?: string;
  language_status?: string;
  demo_patient: string;
  ready_to_finish: boolean;
  summary_model: string | null;
  summary_provider: string | null;
  prompt_version: string | null;
  generated_at: string | null;
  reviewed_at: string | null;
  model_unavailable?: boolean;
  summary_error?: string | null;
  summary_error_category?: string | null;
  escalation_reason: string | null;
  clinician_note: string | null;
  model_note: string | null;
  summary: Summary | null;
  original_summary: Summary | null;
  messages: Message[];
  transcript?: string;
  ai_response?: string | null;
  audio?: SpeechPayload | null;
};
type ListItem = { id: string; status: string; chief_complaint: string | null; updated_at: string };

const SUMMARY_FIELDS = [
  ["chief_complaint", "Chief complaint"],
  ["history_of_present_illness", "History of present illness"],
  ["symptoms_reported", "Symptoms reported"],
  ["symptom_onset", "Symptom onset"],
  ["duration", "Duration"],
  ["frequency", "Frequency"],
  ["severity", "Severity"],
  ["progression", "Progression"],
  ["associated_symptoms", "Associated symptoms"],
  ["aggravating_factors", "Aggravating factors"],
  ["relieving_factors", "Relieving factors"],
  ["relevant_medical_history", "Relevant patient-reported medical history"],
  ["reported_medication_history", "Patient-reported medications"],
  ["reported_allergies", "Patient-reported allergies"],
  ["safety_screening_results", "Safety screening information"],
  ["important_patient_statements", "Important patient statements"],
  ["missing_information", "Missing information"],
  ["items_requiring_clarification", "Items requiring doctor clarification"],
  ["overall_discussion_summary", "Consultation discussion summary"],
] as const;

function statusLabel(status: string | undefined) {
  if (status === "reviewed") return "Reviewed";
  if (status === "edited") return "Edited";
  if (status === "generated") return "Generated";
  if (status === "draft" || status === "pending_review") return "Draft";
  return "Not generated";
}

function fieldValue(summary: Summary | null | undefined, key: string) {
  if (!summary) return "";
  if (summary[key]) return String(summary[key]);
  if (key === "symptom_onset" || key === "duration") return String(summary.onset_and_duration ?? "");
  if (key === "missing_information") return String(summary.information_not_collected ?? "");
  return "";
}

export function ConsultationHomePage() {
  const navigate = useNavigate();
  const client = useQueryClient();
  const role = useSession((state) => state.user?.role);
  const profile = useQuery({ queryKey: ["consult-profile"], queryFn: () => api<Profile>("/consultations/profile") });
  const history = useQuery({ queryKey: ["consultations"], queryFn: () => api<ListItem[]>("/consultations") });
  const queue = useQuery({
    queryKey: ["consult-queue"],
    queryFn: () => api<ListItem[]>("/consultations/review-queue"),
    enabled: role === "admin" || role === "operator",
  });
  const [form, setForm] = useState<Profile | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [demoPatient, setDemoPatient] = useState("DEMO-001");
  const current = form ?? profile.data ?? null;

  async function start() {
    setError(null);
    try {
      const created = await api<Consultation>("/consultations", { method: "POST", body: JSON.stringify({ demo_patient: demoPatient, language: "auto" }) });
      navigate(`/consultation/${created.id}`);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "The consultation could not be started.");
    }
  }

  async function saveProfile() {
    if (!current) return;
    setError(null);
    try {
      await api("/consultations/profile", { method: "PUT", body: JSON.stringify(current) });
      await client.invalidateQueries({ queryKey: ["consult-profile"] });
      setForm(null);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "The profile could not be saved.");
    }
  }

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-2xl font-extrabold text-ink">Patient consultation</h1>
        <p className="mt-2 max-w-3xl text-sm leading-6 text-[#3d4f69]">
          Start a voice consultation in English or Tamil. The language is detected from what the patient says. The interview collects what the patient reports so a doctor can review it. It does not diagnose, prescribe, or replace professional care. Use synthetic details only.
        </p>
      </div>
      {error && <p className="text-sm text-clay">{error}</p>}
      <div className="flex flex-wrap items-end gap-3 rounded-2xl border border-line bg-white p-4">
        <label className="text-sm">Demo patient name or ID
          <input className="mt-1 block rounded-lg border border-line px-3 py-2" value={demoPatient} onChange={(event) => setDemoPatient(event.target.value)} />
        </label>
        <p className="text-sm text-[#667085]">Language is detected automatically</p>
        <button type="button" className="rounded-lg bg-tide px-4 py-2 text-sm font-semibold text-white" onClick={() => void start()}>
          Start voice consultation
        </button>
      </div>
      <section className="rounded-2xl border border-line bg-white p-5">
        <h2 className="text-lg font-bold text-ink">Synthetic profile</h2>
        {current && (
          <div className="mt-4 grid gap-3 md:grid-cols-2">
            <label className="text-sm">Name<input className="mt-1 w-full rounded-lg border border-line px-3 py-2" value={current.display_name} onChange={(event) => setForm({ ...current, display_name: event.target.value })} /></label>
            <label className="text-sm">Age<input className="mt-1 w-full rounded-lg border border-line px-3 py-2" type="number" value={current.age ?? ""} onChange={(event) => setForm({ ...current, age: event.target.value ? Number(event.target.value) : null })} /></label>
            <label className="text-sm">Sex<input className="mt-1 w-full rounded-lg border border-line px-3 py-2" value={current.sex ?? ""} onChange={(event) => setForm({ ...current, sex: event.target.value })} /></label>
            <label className="text-sm md:col-span-2">Medical history<textarea className="mt-1 w-full rounded-lg border border-line px-3 py-2" rows={2} value={current.medical_history} onChange={(event) => setForm({ ...current, medical_history: event.target.value })} /></label>
            <label className="text-sm">Medications<textarea className="mt-1 w-full rounded-lg border border-line px-3 py-2" rows={2} value={current.medications} onChange={(event) => setForm({ ...current, medications: event.target.value })} /></label>
            <label className="text-sm">Allergies<textarea className="mt-1 w-full rounded-lg border border-line px-3 py-2" rows={2} value={current.allergies} onChange={(event) => setForm({ ...current, allergies: event.target.value })} /></label>
          </div>
        )}
        <button type="button" className="mt-4 rounded-lg border border-line px-4 py-2 text-sm font-semibold" onClick={() => void saveProfile()}>Save synthetic profile</button>
      </section>
      <HistoryList title="Consultation history" items={history.data ?? []} />
      {(role === "admin" || role === "operator") && <HistoryList title="Waiting for clinician review" items={queue.data ?? []} review />}
    </div>
  );
}

function HistoryList({ title, items, review = false }: { title: string; items: ListItem[]; review?: boolean }) {
  return (
    <section className="rounded-2xl border border-line bg-white p-5">
      <h2 className="text-lg font-bold text-ink">{title}</h2>
      <ul className="mt-3 space-y-2">
        {items.length === 0 && <li className="text-sm text-[#667085]">None yet.</li>}
        {items.map((item) => (
          <li key={item.id}>
            <Link className="text-sm font-semibold text-tideDark" to={review || (item.status !== "interviewing" && item.status !== "paused") ? `/consultation/${item.id}/summary` : `/consultation/${item.id}`}>
              {item.chief_complaint || "Interview in progress"} · {item.status.replaceAll("_", " ")}
            </Link>
          </li>
        ))}
      </ul>
    </section>
  );
}

export function ConsultationInterviewPage() {
  const { consultationId } = useParams();
  const navigate = useNavigate();
  const [detail, setDetail] = useState<Consultation | null>(null);
  const [draft, setDraft] = useState("");
  const [busy, setBusy] = useState(false);
  const [generating, setGenerating] = useState(false);
  const [recording, setRecording] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [audioSrc, setAudioSrc] = useState<string | null>(null);
  const [speechNote, setSpeechNote] = useState<string | null>(null);
  const [aiSpeaking, setAiSpeaking] = useState(false);
  const threadRef = useRef<HTMLDivElement>(null);
  const recorderRef = useRef<MediaRecorder | null>(null);
  const chunksRef = useRef<Blob[]>([]);
  const streamRef = useRef<MediaStream | null>(null);

  useEffect(() => {
    if (!consultationId) return;
    api<Consultation>(`/consultations/${consultationId}`).then(setDetail).catch((err: Error) => setError(err.message));
  }, [consultationId]);

  useLayoutEffect(() => {
    if (threadRef.current) threadRef.current.scrollTop = threadRef.current.scrollHeight;
  }, [detail?.messages.length]);

  useEffect(() => () => stopTracks(), []);

  function stopTracks() {
    streamRef.current?.getTracks().forEach((track) => track.stop());
    streamRef.current = null;
    recorderRef.current = null;
  }

  async function startRecording() {
    if (!consultationId || busy || recording || detail?.status !== "interviewing") return;
    setError(null);
    let stream: MediaStream;
    try {
      stream = await navigator.mediaDevices.getUserMedia({ audio: true });
    } catch {
      setError("Microphone permission is required before recording can start. You can type the answer instead.");
      return;
    }
    const recorder = new MediaRecorder(stream);
    streamRef.current = stream;
    chunksRef.current = [];
    recorder.ondataavailable = (event) => {
      if (event.data.size) chunksRef.current.push(event.data);
    };
    recorder.onstop = () => {
      void finishRecording(recorder.mimeType);
    };
    recorderRef.current = recorder;
    recorder.start();
    setRecording(true);
  }

  async function finishRecording(mimeType: string) {
    setRecording(false);
    const blob = new Blob(chunksRef.current, { type: mimeType || "audio/webm" });
    stopTracks();
    if (!consultationId || blob.size === 0) return;
    setBusy(true);
    setError(null);
    const body = new FormData();
    body.append("file", blob, "speech.webm");
    try {
      const next = await api<Consultation>(`/consultations/${consultationId}/voice-turn`, { method: "POST", body });
      applyTurn(next);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "The recording could not be processed.");
    } finally {
      setBusy(false);
    }
  }

  async function send() {
    if (!consultationId || !draft.trim() || busy || recording) return;
    setBusy(true);
    setError(null);
    try {
      const next = await api<Consultation>(`/consultations/${consultationId}/messages`, { method: "POST", body: JSON.stringify({ text: draft }) });
      setDraft("");
      applyTurn(next);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "The answer could not be saved.");
    } finally {
      setBusy(false);
    }
  }

  async function pauseOrResume() {
    if (!consultationId || busy) return;
    if (recording) recorderRef.current?.stop();
    setBusy(true);
    setError(null);
    try {
      const path = detail?.status === "paused" ? "resume" : "pause";
      setDetail(await api<Consultation>(`/consultations/${consultationId}/${path}`, { method: "POST" }));
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "The consultation state could not be changed.");
    } finally {
      setBusy(false);
    }
  }

  async function finish() {
    if (!consultationId || busy) return;
    setBusy(true);
    setGenerating(true);
    setError(null);
    try {
      const next = await api<Consultation>(`/consultations/${consultationId}/finish`, { method: "POST" });
      navigate(`/consultation/${next.id}/summary`);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "The consultation could not be ended.");
    } finally {
      setBusy(false);
      setGenerating(false);
    }
  }

  function applyTurn(next: Consultation) {
    setDetail(next);
    const src = audioUrl(next.audio);
    setAudioSrc(src);
    setAiSpeaking(Boolean(src));
    setSpeechNote(!src && next.audio?.message ? next.audio.message : null);
    if (next.model_unavailable) setError(next.messages.at(-1)?.content || "The hosted interview model is unavailable.");
    else if (next.model_note) setError(next.model_note);
    else setError(null);
  }

  const hasPatientTurn = Boolean(detail?.messages.some((message) => message.role === "user"));
  const languageStatus = aiSpeaking
    ? detail?.preferred_language === "ta"
      ? "AI responding in Tamil"
      : "AI responding in English"
    : detail?.language_status || (hasPatientTurn ? "English detected" : "Detecting language...");
  const phase = recording ? "Patient speaking" : aiSpeaking ? "AI speaking" : busy ? "Working" : detail?.status === "paused" ? "Paused" : "Ready";

  return (
    <div className="flex h-full min-h-0 flex-col">
      <header className="shrink-0 border-b border-line bg-white px-6 py-4">
        <h1 className="text-lg font-extrabold text-ink">Voice consultation</h1>
        <p className="text-sm text-[#667085]">Speak in English or Tamil, or type if the microphone is unavailable. The language is detected automatically. One question at a time.</p>
        <p className="mt-1 text-sm font-semibold text-tideDark">{phase}</p>
        <p className="mt-1 text-sm text-[#3d4f69]">{languageStatus}{detail?.is_language_switch ? " · Language switched" : ""}</p>
      </header>
      <div ref={threadRef} className="custom-scrollbar min-h-0 flex-1 space-y-3 overflow-y-auto px-6 py-4">
        {detail?.messages.map((message) => (
          <div key={message.id} className={`max-w-3xl whitespace-pre-wrap rounded-2xl px-4 py-3 text-sm leading-6 ${message.role === "user" ? "ml-auto bg-tide text-white" : "border border-line bg-[#F8F9FC] text-ink"}`}>
            <p className="text-xs opacity-80">{message.role === "user" ? "Patient" : "Interview"}{message.metadata?.language_code ? ` · ${message.metadata.language_code === "ta" ? "Tamil" : "English"}` : ""}{message.created_at ? ` · ${new Date(message.created_at).toLocaleString()}` : ""}</p>
            {message.content}
          </div>
        ))}
        {detail?.status === "escalated" && (
          <p className="rounded-xl bg-mist px-4 py-3 text-sm text-[#054F31]">
            Routine questions stopped. This consultation is marked for review. End it to generate a draft summary.
          </p>
        )}
        {detail?.ready_to_finish && detail.status === "interviewing" && (
          <p className="rounded-xl bg-mist px-4 py-3 text-sm text-[#054F31]">
            The interview has enough information. End the consultation when you are ready.
          </p>
        )}
        {generating && <p className="text-sm font-semibold text-tideDark">Generating the clinical review summary…</p>}
        {audioSrc && <AudioPlayer src={audioSrc} autoPlay onEnded={() => setAiSpeaking(false)} />}
        {speechNote && <p className="text-sm text-[#667085]">{speechNote}</p>}
        {error && <p className="text-sm text-clay">{error}</p>}
      </div>
      <form className="shrink-0 border-t border-line bg-white p-4" onSubmit={(event) => { event.preventDefault(); void send(); }}>
        <div className="mb-3 flex flex-wrap gap-2">
          <button type="button" className="rounded-lg bg-tide px-4 py-2 text-sm font-semibold text-white" disabled={busy || detail?.status !== "interviewing"} onClick={() => recording ? recorderRef.current?.stop() : void startRecording()}>
            {recording ? <span className="inline-flex items-center gap-2"><Square size={16} /> Stop recording</span> : <span className="inline-flex items-center gap-2"><Mic size={16} /> Start recording</span>}
          </button>
          <button type="button" className="rounded-lg border border-line px-4 py-2 text-sm font-semibold" disabled={busy || (detail?.status !== "interviewing" && detail?.status !== "paused")} onClick={() => void pauseOrResume()}>
            {detail?.status === "paused" ? "Resume consultation" : "Pause consultation"}
          </button>
          <button type="button" className="rounded-lg border border-line px-4 py-2 text-sm font-semibold" disabled={busy} onClick={() => void finish()}>End consultation</button>
        </div>
        <div className="flex gap-2">
          <input className="min-w-0 flex-1 rounded-lg border border-line px-3 py-2" value={draft} onChange={(event) => setDraft(event.target.value)} placeholder="Type the patient answer in English or Tamil" disabled={detail?.status !== "interviewing" || recording} />
          <button type="submit" className="rounded-lg bg-tide px-4 py-2 text-sm font-semibold text-white" disabled={busy || recording || detail?.status !== "interviewing"}>{busy ? "Saving…" : "Send"}</button>
        </div>
      </form>
    </div>
  );
}

export function ConsultationSummaryPage() {
  const { consultationId } = useParams();
  const role = useSession((state) => state.user?.role);
  const [detail, setDetail] = useState<Consultation | null>(null);
  const [draft, setDraft] = useState<Record<string, string>>({});
  const [note, setNote] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  function apply(payload: Consultation) {
    setDetail(payload);
    setError(payload.summary && !payload.summary_error ? null : payload.summary_error || null);
    const next: Record<string, string> = {};
    for (const [key] of SUMMARY_FIELDS) next[key] = fieldValue(payload.summary, key);
    setDraft(next);
  }

  useEffect(() => {
    if (!consultationId) return;
    api<Consultation>(`/consultations/${consultationId}`).then(apply).catch((err: Error) => setError(err.message));
  }, [consultationId]);

  async function save() {
    if (!consultationId) return;
    setError(null);
    try {
      apply(await api<Consultation>(`/consultations/${consultationId}/summary`, { method: "PUT", body: JSON.stringify({ updates: draft }) }));
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "The corrections could not be saved.");
    }
  }

  async function generate() {
    if (!consultationId || busy) return;
    setBusy(true);
    setError(null);
    try {
      apply(await api<Consultation>(`/consultations/${consultationId}/summary/generate`, { method: "POST" }));
    } catch (err) {
      const message = err instanceof ApiError ? err.message : "The summary could not be generated.";
      try {
        const payload = await api<Consultation>(`/consultations/${consultationId}`);
        apply(payload);
        setError(payload.summary_error || message);
      } catch {
        setError(message);
      }
    } finally {
      setBusy(false);
    }
  }

  async function review() {
    if (!consultationId) return;
    setError(null);
    try {
      apply(await api<Consultation>(`/consultations/${consultationId}/review`, { method: "POST", body: JSON.stringify({ note }) }));
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "The review could not be saved.");
    }
  }

  const summary = detail?.summary;
  return (
    <div className="space-y-4">
      <Link to="/consultation" className="text-sm font-semibold text-tideDark">Back to consultations</Link>
      <div className="flex flex-wrap items-center justify-between gap-3">
        <h1 className="text-2xl font-extrabold text-ink">Doctor review</h1>
        <span className="rounded-full bg-mist px-3 py-1 text-sm font-semibold text-tideDark">{statusLabel(detail?.summary_status)}</span>
      </div>
      <p className="text-sm text-[#3d4f69]">The summary is an AI-generated draft for doctor review. It is not a finalized clinical record, a diagnosis, or a prescription. The doctor-facing summary is written in English. The original transcript is kept in the language the patient used.</p>
      {detail?.preferred_language && <p className="text-sm text-[#667085]">Consultation language: {detail.preferred_language === "ta" ? "Tamil" : "English"} · Summary language: English</p>}
      {error && summary && <p className="text-sm text-clay">{error}</p>}
      {busy && <p className="text-sm font-semibold text-tideDark">Generating the clinical review summary…</p>}
      {detail?.escalation_reason && <p className="rounded-xl bg-mist px-4 py-3 text-sm text-[#054F31]">Marked for review: {detail.escalation_reason}</p>}
      {summary?.notice && <p className="text-sm leading-6 text-[#3d4f69]">{String(summary.notice)}</p>}
      {detail?.summary_model && <p className="text-xs text-[#667085]">Summary model: {detail.summary_provider} · {detail.summary_model} · {detail.prompt_version}{detail.generated_at ? ` · ${new Date(detail.generated_at).toLocaleString()}` : ""}</p>}
      <div className="grid gap-4 lg:grid-cols-2">
        <section className="rounded-2xl border border-line bg-white p-4">
          <h2 className="font-bold text-ink">Consultation transcript</h2>
          <div className="mt-3 max-h-[70vh] space-y-2 overflow-y-auto">
            {detail?.messages.map((message) => (
              <p key={message.id} className="whitespace-pre-wrap text-sm leading-6">
                <strong>{message.role === "user" ? "Patient" : "Interview"}:</strong> {message.content}
                {message.metadata?.language_code && <span className="block text-xs text-[#667085]">{message.metadata.language_code === "ta" ? "Tamil" : "English"}</span>}
                {message.created_at && <span className="block text-xs text-[#667085]">{new Date(message.created_at).toLocaleString()}</span>}
              </p>
            ))}
          </div>
        </section>
        <section className="space-y-3 rounded-2xl border border-line bg-white p-4">
          <h2 className="font-bold text-ink">Clinical review summary</h2>
          <p className="text-xs font-semibold uppercase tracking-wide text-tideDark">AI-generated draft for doctor review</p>
          {!summary && (
            <SummaryFailureNotice
              error={error || "No summary has been generated. The transcript is still available."}
              busy={busy}
              onRetry={() => void generate()}
            />
          )}
          {summary && SUMMARY_FIELDS.map(([key, label]) => (
            <label key={key} className="block text-sm font-semibold text-ink">
              {label}
              <textarea className="mt-1 w-full rounded-lg border border-line px-3 py-2 font-normal" rows={2} value={draft[key] ?? ""} onChange={(event) => setDraft({ ...draft, [key]: event.target.value })} disabled={detail?.summary_status === "reviewed"} />
            </label>
          ))}
          {detail?.original_summary && detail.summary_status === "edited" && (
            <details className="rounded-xl border border-line bg-[#F8F9FC] p-3">
              <summary className="cursor-pointer text-sm font-semibold text-ink">Original AI-generated summary</summary>
              <div className="mt-2 space-y-2">
                {SUMMARY_FIELDS.map(([key, label]) => (
                  <p key={key} className="text-sm leading-6"><strong>{label}:</strong> {fieldValue(detail.original_summary, key) || "Not provided"}</p>
                ))}
              </div>
            </details>
          )}
        </section>
      </div>
      {summary && detail?.summary_status !== "reviewed" && (
        <div className="flex flex-wrap gap-2">
          <button type="button" className="rounded-lg border border-line px-4 py-2 text-sm font-semibold" onClick={() => void save()}>Save draft</button>
          <button type="button" className="rounded-lg border border-line px-4 py-2 text-sm font-semibold" disabled={busy} onClick={() => void generate()}>Regenerate summary</button>
          {(role === "admin" || role === "operator") && (
            <button type="button" className="rounded-lg bg-tide px-4 py-2 text-sm font-semibold text-white" onClick={() => void review()}>Mark as reviewed</button>
          )}
        </div>
      )}
      {summary && (role === "admin" || role === "operator") && detail?.summary_status !== "reviewed" && (
        <textarea className="w-full rounded-lg border border-line px-3 py-2 text-sm" rows={2} value={note} onChange={(event) => setNote(event.target.value)} placeholder="Doctor review note" />
      )}
      {detail?.reviewed_at && <p className="text-sm">Reviewed at {new Date(detail.reviewed_at).toLocaleString()}</p>}
      {detail?.clinician_note && <p className="text-sm">Review note: {detail.clinician_note}</p>}
    </div>
  );
}

function audioUrl(audio?: SpeechPayload | null) {
  if (!audio || audio.demo_mode) return null;
  if (audio.audio_url) return audio.audio_url;
  if (!audio.audio_base64 || !audio.mime_type) return null;
  const binary = atob(audio.audio_base64);
  const bytes = new Uint8Array(binary.length);
  for (let index = 0; index < binary.length; index += 1) bytes[index] = binary.charCodeAt(index);
  return URL.createObjectURL(new Blob([bytes], { type: audio.mime_type }));
}
