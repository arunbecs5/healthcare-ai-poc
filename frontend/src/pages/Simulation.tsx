import { Mic, Square } from "lucide-react";
import { useEffect, useLayoutEffect, useRef, useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import { api, ApiError } from "../api/client";
import { AudioPlayer } from "../components/AudioPlayer";
import { SimulationCaseCard, type SimulationCase } from "../components/SimulationCaseCard";
import type { SpeechPayload } from "../types";

type Message = {
  id: string;
  role: string;
  message: string;
  sequence_number: number;
  created_at?: string;
};

type SimulationSession = {
  id: string;
  case_id: string;
  status: string;
  started_at: string | null;
  ended_at: string | null;
  patient: { name: string; age: number; gender: string };
  case: SimulationCase;
  messages: Message[];
  transcript?: string;
  audio?: SpeechPayload | null;
};

export function SimulationHomePage() {
  const navigate = useNavigate();
  const [cases, setCases] = useState<SimulationCase[]>([]);
  const [sessions, setSessions] = useState<SimulationSession[]>([]);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    Promise.all([
      api<SimulationCase[]>("/patient-simulation/cases"),
      api<SimulationSession[]>("/patient-simulation/sessions"),
    ])
      .then(([nextCases, nextSessions]) => {
        setCases(nextCases);
        setSessions(nextSessions);
      })
      .catch((err: Error) => setError(err.message));
  }, []);

  async function startCase(caseId: string) {
    setBusy(true);
    setError(null);
    try {
      const created = await api<SimulationSession>("/patient-simulation/sessions", {
        method: "POST",
        body: JSON.stringify({ case_id: caseId }),
      });
      navigate(`/simulation/${created.id}`);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "The simulation could not be started.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="space-y-6">
      <header>
        <p className="text-sm font-semibold uppercase tracking-[0.18em] text-tide">Clinical training</p>
        <h1 className="font-display text-4xl">AI Patient Simulation</h1>
        <p className="mt-2 max-w-3xl text-slate-600">
          You are the doctor. Choose a sample case, then ask questions. The hosted model answers as the patient, and the reply is spoken aloud. Hidden case details are not revealed at the start. This is a training exercise, not a real consultation.
        </p>
      </header>
      {error && <p className="text-sm text-clay">{error}</p>}
      <section className="grid gap-4 md:grid-cols-2 xl:grid-cols-3">
        {cases.map((item) => (
          <SimulationCaseCard key={item.id} item={item} busy={busy} onStart={(caseId) => void startCase(caseId)} />
        ))}
      </section>
      {sessions.length > 0 && (
        <section className="rounded-3xl border border-line bg-white p-6 shadow-card">
          <h2 className="font-display text-2xl">Recent simulations</h2>
          <ul className="mt-4 space-y-2 text-sm">
            {sessions.slice(0, 8).map((item) => (
              <li key={item.id} className="flex items-center justify-between gap-3 border-b border-line py-2 last:border-0">
                <span>
                  {item.case.case_name} · {item.patient.name} · {item.status}
                </span>
                <Link to={`/simulation/${item.id}`} className="font-semibold text-tideDark">
                  Open
                </Link>
              </li>
            ))}
          </ul>
        </section>
      )}
    </div>
  );
}

export function SimulationSessionPage() {
  const { sessionId } = useParams();
  const [detail, setDetail] = useState<SimulationSession | null>(null);
  const [draft, setDraft] = useState("");
  const [busy, setBusy] = useState(false);
  const [recording, setRecording] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [audioSrc, setAudioSrc] = useState<string | null>(null);
  const [speechNote, setSpeechNote] = useState<string | null>(null);
  const [patientSpeaking, setPatientSpeaking] = useState(false);
  const threadRef = useRef<HTMLDivElement>(null);
  const recorderRef = useRef<MediaRecorder | null>(null);
  const chunksRef = useRef<Blob[]>([]);
  const streamRef = useRef<MediaStream | null>(null);

  useEffect(() => {
    if (!sessionId) return;
    api<SimulationSession>(`/patient-simulation/sessions/${sessionId}`)
      .then(setDetail)
      .catch((err: Error) => setError(err.message));
  }, [sessionId]);

  useLayoutEffect(() => {
    if (threadRef.current) threadRef.current.scrollTop = threadRef.current.scrollHeight;
  }, [detail?.messages.length]);

  useEffect(() => () => stopTracks(), []);

  function stopTracks() {
    streamRef.current?.getTracks().forEach((track) => track.stop());
    streamRef.current = null;
    recorderRef.current = null;
  }

  async function startConsultation() {
    if (!sessionId || busy) return;
    setBusy(true);
    setError(null);
    try {
      setDetail(await api<SimulationSession>(`/patient-simulation/sessions/${sessionId}/start`, { method: "POST" }));
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "The consultation could not be started.");
    } finally {
      setBusy(false);
    }
  }

  async function send(text = draft) {
    if (!sessionId || !text.trim() || busy || recording || detail?.status !== "active") return;
    setBusy(true);
    setError(null);
    try {
      const next = await api<SimulationSession>(`/patient-simulation/sessions/${sessionId}/messages`, {
        method: "POST",
        body: JSON.stringify({ text, speak: true }),
      });
      setDraft("");
      applyTurn(next);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "The question could not be sent.");
      if (sessionId) {
        api<SimulationSession>(`/patient-simulation/sessions/${sessionId}`).then(setDetail).catch(() => undefined);
      }
    } finally {
      setBusy(false);
    }
  }

  async function startRecording() {
    if (!sessionId || busy || recording || detail?.status !== "active") return;
    setError(null);
    let stream: MediaStream;
    try {
      stream = await navigator.mediaDevices.getUserMedia({ audio: true });
    } catch {
      setError("Microphone permission is required before recording can start. You can type the question instead.");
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
    if (!sessionId || blob.size === 0) return;
    setBusy(true);
    setError(null);
    const body = new FormData();
    body.append("file", blob, "speech.webm");
    body.append("speak", "true");
    try {
      const next = await api<SimulationSession>(`/patient-simulation/sessions/${sessionId}/voice-turn`, { method: "POST", body });
      applyTurn(next);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "The recording could not be processed.");
    } finally {
      setBusy(false);
    }
  }

  async function endConsultation() {
    if (!sessionId || busy) return;
    setBusy(true);
    setError(null);
    try {
      setDetail(await api<SimulationSession>(`/patient-simulation/sessions/${sessionId}/end`, { method: "POST" }));
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "The consultation could not be ended.");
    } finally {
      setBusy(false);
    }
  }

  async function resetSimulation() {
    if (!sessionId || busy) return;
    setBusy(true);
    setError(null);
    setAudioSrc(null);
    setSpeechNote(null);
    setPatientSpeaking(false);
    try {
      setDetail(await api<SimulationSession>(`/patient-simulation/sessions/${sessionId}/reset`, { method: "POST" }));
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "The simulation could not be reset.");
    } finally {
      setBusy(false);
    }
  }

  function applyTurn(next: SimulationSession) {
    setDetail(next);
    const src = audioUrl(next.audio);
    setAudioSrc(src);
    setPatientSpeaking(Boolean(src));
    setSpeechNote(!src && next.audio?.message ? next.audio.message : null);
  }

  const phase =
    recording ? "Doctor speaking" : patientSpeaking ? "Patient speaking" : busy ? "Patient answering" : detail?.status === "ended" ? "Ended" : detail?.status === "active" ? "Ready" : "Not started";

  return (
    <div className="flex h-full min-h-0 flex-col lg:flex-row">
      <aside className="shrink-0 border-b border-line bg-white px-6 py-4 lg:w-72 lg:border-b-0 lg:border-r">
        <p className="text-xs font-semibold uppercase tracking-[0.16em] text-tide">Simulated patient</p>
        <h1 className="mt-1 text-lg font-extrabold text-ink">{detail?.patient.name || "Loading…"}</h1>
        <p className="text-sm text-[#3d4f69]">
          {detail ? `${detail.patient.age} years · ${detail.patient.gender}` : ""}
        </p>
        <p className="mt-3 text-sm font-semibold text-ink">{detail?.case.case_name}</p>
        <p className="mt-1 text-sm leading-6 text-slate-600">{detail?.case.visible_description}</p>
        <p className="mt-3 text-sm font-semibold text-tideDark">{phase}</p>
        <p className="mt-2 text-xs text-[#667085]">Ask one question at a time. The patient will not volunteer the full history.</p>
        <Link to="/simulation" className="mt-4 inline-block text-sm font-semibold text-tideDark">
          Back to cases
        </Link>
      </aside>
      <div className="flex min-h-0 min-w-0 flex-1 flex-col">
        <div ref={threadRef} className="custom-scrollbar min-h-0 flex-1 space-y-3 overflow-y-auto px-6 py-4">
          {detail?.status === "ready" && (
            <p className="rounded-xl bg-mist px-4 py-3 text-sm text-[#054F31]">
              Start the consultation, then ask what brought the patient in today.
            </p>
          )}
          {detail?.messages.map((message) => (
            <div
              key={message.id}
              className={`max-w-3xl whitespace-pre-wrap rounded-2xl px-4 py-3 text-sm leading-6 ${
                message.role === "doctor" ? "ml-auto bg-tide text-white" : "border border-line bg-[#F8F9FC] text-ink"
              }`}
            >
              <p className="text-xs opacity-80">
                {message.role === "doctor" ? "Doctor" : "Patient"}
                {message.created_at ? ` · ${new Date(message.created_at).toLocaleString()}` : ""}
              </p>
              {message.message}
            </div>
          ))}
          {audioSrc && <AudioPlayer src={audioSrc} autoPlay onEnded={() => setPatientSpeaking(false)} />}
          {speechNote && <p className="text-sm text-[#667085]">{speechNote}</p>}
          {error && <p className="text-sm text-clay">{error}</p>}
        </div>
        <form
          className="shrink-0 border-t border-line bg-white p-4"
          onSubmit={(event) => {
            event.preventDefault();
            void send();
          }}
        >
          <div className="mb-3 flex flex-wrap gap-2">
            <button
              type="button"
              className="rounded-lg bg-tide px-4 py-2 text-sm font-semibold text-white"
              disabled={busy || detail?.status !== "ready"}
              onClick={() => void startConsultation()}
            >
              Start consultation
            </button>
            <button
              type="button"
              className="rounded-lg border border-line px-4 py-2 text-sm font-semibold"
              disabled={busy || detail?.status === "ended"}
              onClick={() => void endConsultation()}
            >
              End consultation
            </button>
            <button type="button" className="rounded-lg border border-line px-4 py-2 text-sm font-semibold" disabled={busy} onClick={() => void resetSimulation()}>
              Reset simulation
            </button>
            <button
              type="button"
              className="rounded-lg bg-tide px-4 py-2 text-sm font-semibold text-white"
              disabled={busy || detail?.status !== "active"}
              onClick={() => (recording ? recorderRef.current?.stop() : void startRecording())}
            >
              {recording ? (
                <span className="inline-flex items-center gap-2">
                  <Square size={16} /> Stop recording
                </span>
              ) : (
                <span className="inline-flex items-center gap-2">
                  <Mic size={16} /> Ask by voice
                </span>
              )}
            </button>
          </div>
          <div className="flex gap-2">
            <input
              className="min-w-0 flex-1 rounded-lg border border-line px-3 py-2"
              value={draft}
              onChange={(event) => setDraft(event.target.value)}
              placeholder="Ask the patient a question"
              disabled={detail?.status !== "active" || recording}
            />
            <button type="submit" className="rounded-lg bg-tide px-4 py-2 text-sm font-semibold text-white" disabled={busy || recording || detail?.status !== "active"}>
              {busy ? "Waiting…" : "Send"}
            </button>
          </div>
        </form>
      </div>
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
