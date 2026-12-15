import { useQuery } from "@tanstack/react-query";
import { Mic, Square } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { api, ApiError } from "../api/client";
import { AudioPlayer } from "../components/AudioPlayer";
import { MarkdownView } from "../components/MarkdownView";
import { Sources } from "../components/Sources";
import { initialVoiceState, voiceReducer } from "../lib/voice";
import type { ChatResponse, SpeechPayload } from "../types";

type VoiceOptions = {
  autoplay: boolean;
  stt_configured: boolean;
  tts_configured: boolean;
  stt_provider: string | null;
  tts_provider: string | null;
  tts_model: string | null;
  voices: string[];
  stt_streaming: boolean;
  tts_streaming: boolean;
  deprecated: boolean;
  notes: string | null;
  recording_stored: boolean;
};

export function VoicePage() {
  const options = useQuery({ queryKey: ["voice-options"], queryFn: () => api<VoiceOptions>("/voice/options") });
  const [state, setState] = useState(initialVoiceState);
  const [transcript, setTranscript] = useState("");
  const [answer, setAnswer] = useState<ChatResponse | null>(null);
  const [audioSrc, setAudioSrc] = useState<string | null>(null);
  const [voice, setVoice] = useState("");
  const [level, setLevel] = useState(0);
  const recorderRef = useRef<MediaRecorder | null>(null);
  const armingRef = useRef(false);
  const chunksRef = useRef<Blob[]>([]);
  const streamRef = useRef<MediaStream | null>(null);
  const silenceStopRef = useRef<(() => void) | null>(null);
  const conversationalRef = useRef(false);
  conversationalRef.current = state.conversational;

  useEffect(() => {
    if (!voice && options.data?.voices[0]) setVoice(options.data.voices[0]);
  }, [options.data, voice]);

  useEffect(() => () => stopTracks(), []);

  function dispatch(event: Parameters<typeof voiceReducer>[1]) {
    setState((current) => voiceReducer(current, event));
  }

  function stopTracks() {
    silenceStopRef.current?.();
    silenceStopRef.current = null;
    streamRef.current?.getTracks().forEach((track) => track.stop());
    streamRef.current = null;
    recorderRef.current = null;
  }

  async function beginRecording() {
    if (armingRef.current || recorderRef.current) return;
    armingRef.current = true;
    let stream: MediaStream;
    try {
      stream = await navigator.mediaDevices.getUserMedia({ audio: true });
    } catch {
      armingRef.current = false;
      dispatch({ type: "fail", message: "Microphone permission is required before recording can start." });
      return;
    }
    let recorder: MediaRecorder;
    try {
      recorder = new MediaRecorder(stream);
    } catch {
      stream.getTracks().forEach((track) => track.stop());
      armingRef.current = false;
      dispatch({ type: "fail", message: "This browser could not start an audio recording." });
      return;
    }
    const stopOnce = () => {
      if (recorder.state === "recording") recorder.stop();
    };
    try {
      streamRef.current = stream;
      chunksRef.current = [];
      recorder.ondataavailable = (event) => {
        if (event.data.size) chunksRef.current.push(event.data);
      };
      recorder.onstop = () => {
        void finishRecording(recorder.mimeType);
      };
      recorder.start();
    } catch {
      stream.getTracks().forEach((track) => track.stop());
      armingRef.current = false;
      dispatch({ type: "fail", message: "This browser could not start an audio recording." });
      return;
    }
    recorderRef.current = recorder;
    armingRef.current = false;
    dispatch({ type: "start_recording" });
    if (conversationalRef.current) silenceStopRef.current = watchSilence(stream, stopOnce, setLevel);
    window.setTimeout(stopOnce, 30000);
  }

  async function finishRecording(mimeType: string) {
    dispatch({ type: "stop_recording" });
    const blob = new Blob(chunksRef.current, { type: mimeType || "audio/webm" });
    stopTracks();
    const body = new FormData();
    body.append("file", blob, "speech.webm");
    body.append("language", "en");
    try {
      const result = await api<{ text: string; demo_mode: boolean; message: string }>("/voice/transcribe", { method: "POST", body });
      setTranscript(result.text);
      dispatch({ type: "transcript" });
      if (!result.text && result.demo_mode) {
        setAnswer({
          conversation_id: "",
          content: result.message,
          demo_mode: true,
          provider_name: null,
          model_name: null,
          sources: [],
          retrieved_chunk_count: 0,
          retrieval_mode: null,
          retrieval_notice: null,
          usage: { input_tokens: null, output_tokens: null, estimated_cost_usd: null, cost_basis: "unavailable" },
          latency_ms: null,
          used_fallback: false,
        });
        dispatch({ type: "answer_ready" });
        return;
      }
      if (conversationalRef.current && result.text) await ask(result.text);
    } catch (error) {
      dispatch({ type: "fail", message: error instanceof ApiError ? error.message : "Transcription failed." });
    }
  }

  async function ask(text: string) {
    dispatch({ type: "submit" });
    try {
      const response = await api<ChatResponse>("/voice/ask", {
        method: "POST",
        body: JSON.stringify({ text, voice: voice || null, use_rag: true }),
      });
      setAnswer(response);
      setAudioSrc(toAudioUrl(response.audio));
      dispatch({ type: "answer_ready" });
    } catch (error) {
      dispatch({ type: "fail", message: error instanceof ApiError ? error.message : "The assistant could not answer." });
    }
  }

  const phaseLabel: Record<string, string> = {
    idle: "Ready",
    recording: "Listening",
    transcribing: "Transcribing the completed recording",
    review: "Review the transcript",
    thinking: "Searching the knowledge base",
    speaking: "Speaking",
    error: "Needs attention",
  };

  return (
    <div className="space-y-6">
      <header>
        <p className="text-sm font-semibold uppercase tracking-[0.18em] text-tide">Voice desk</p>
        <h1 className="font-display text-4xl">Speak with the training assistant</h1>
        <p className="mt-2 max-w-3xl text-sm text-slate-600">
          {options.data?.stt_provider ? `Transcription: ${options.data.stt_provider}.` : "No speech-to-text provider is configured."}
          {" "}
          {options.data?.tts_provider ? `Speech: ${options.data.tts_provider}${options.data.tts_model ? ` · ${options.data.tts_model}` : ""}.` : "No text-to-speech provider is configured."}
          {" "}
          Speech and transcription use complete audio files. This screen does not claim a live provider stream.
        </p>
      </header>
      <section className="grid gap-6 rounded-3xl border border-line bg-white p-6 shadow-card lg:grid-cols-[280px_1fr]">
        <div className="flex flex-col items-center">
          <div className="relative grid h-40 w-40 place-items-center">
            {state.phase === "recording" && <span className="mic-ring absolute inset-0 rounded-full bg-clay/30" />}
            <button
              type="button"
              className={`relative grid h-32 w-32 place-items-center rounded-full text-white ${state.phase === "recording" ? "bg-clay" : "bg-tide"}`}
              onClick={() => {
                if (state.phase === "recording") recorderRef.current?.stop();
                else if (state.phase === "speaking" || state.phase === "thinking") {
                  dispatch({ type: "interrupt" });
                  void beginRecording();
                } else void beginRecording();
              }}
              aria-label={state.phase === "recording" ? "Stop recording" : "Start recording"}
            >
              {state.phase === "recording" ? <Square /> : <Mic size={36} />}
            </button>
          </div>
          <p className="mt-4 font-semibold">{phaseLabel[state.phase]}</p>
          <div className="mt-3 h-2 w-full overflow-hidden rounded-full bg-mist">
            <div className="h-full bg-tide" style={{ width: `${Math.min(100, level * 400)}%` }} />
          </div>
          <label className="mt-4 flex items-center gap-2 text-sm">
            <input
              type="checkbox"
              checked={state.conversational}
              onChange={(event) => dispatch({ type: "set_conversational", enabled: event.target.checked })}
            />
            Conversational mode
          </label>
          <p className="mt-2 text-center text-xs text-slate-500">
            Conversational mode starts the next recording after playback, only after you turn it on and allow the microphone. A short pause ends the recording in the browser.
          </p>
          {options.data?.voices && options.data.voices.length > 0 && (
            <label className="mt-4 w-full text-sm">
              Voice
              <select className="mt-1 w-full rounded-xl border border-line px-2 py-2" value={voice} onChange={(event) => setVoice(event.target.value)}>
                {options.data.voices.map((item) => <option key={item} value={item}>{item}</option>)}
              </select>
            </label>
          )}
          {voice && <p className="mt-2 text-xs text-slate-500">Selected voice: {voice}</p>}
        </div>
        <div className="space-y-4">
          {state.error && <p className="rounded-xl bg-red-50 px-3 py-2 text-sm text-clay">{state.error}</p>}
          <label className="block text-sm font-semibold">
            Recognized speech
            <textarea className="mt-1 min-h-24 w-full rounded-2xl border border-line px-3 py-2 font-normal" value={transcript} onChange={(event) => { setTranscript(event.target.value); dispatch({ type: "edit" }); }} />
          </label>
          {state.phase === "review" && (
            <button className="rounded-xl bg-ink px-4 py-2 text-white" type="button" onClick={() => void ask(transcript)}>
              Send transcript
            </button>
          )}
          {state.phase === "thinking" && <p className="text-sm text-tide">The assistant is reading indexed excerpts and calling the configured model.</p>}
          {answer && (
            <article className="rounded-2xl bg-paper p-4">
              {answer.demo_mode && <p className="mb-2 text-xs font-semibold uppercase text-amberink">Demo mode</p>}
              <MarkdownView content={answer.content} />
              <Sources sources={answer.sources} notice={answer.retrieval_notice} />
              {answer.audio?.message && <p className="mt-3 text-xs text-slate-500">{answer.audio.message}</p>}
            </article>
          )}
          <AudioPlayer
            src={audioSrc}
            autoPlay={Boolean(options.data?.tts_configured) && state.phase === "speaking"}
            onEnded={() => {
              setState((current) => {
                if (current.phase !== "speaking") return current;
                if (current.conversational) queueMicrotask(() => void beginRecording());
                return voiceReducer(current, { type: "playback_ended" });
              });
            }}
          />
        </div>
      </section>
    </div>
  );
}

function toAudioUrl(audio?: SpeechPayload) {
  if (!audio || audio.demo_mode) return null;
  if (audio.audio_url) return audio.audio_url;
  if (!audio.audio_base64 || !audio.mime_type) return null;
  const binary = atob(audio.audio_base64);
  const bytes = new Uint8Array(binary.length);
  for (let index = 0; index < binary.length; index += 1) bytes[index] = binary.charCodeAt(index);
  return URL.createObjectURL(new Blob([bytes], { type: audio.mime_type }));
}

function watchSilence(stream: MediaStream, stop: () => void, setLevel: (value: number) => void) {
  const context = new AudioContext();
  const source = context.createMediaStreamSource(stream);
  const analyser = context.createAnalyser();
  analyser.fftSize = 2048;
  source.connect(analyser);
  const data = new Uint8Array(analyser.fftSize);
  let heard = false;
  let silentSince: number | null = null;
  let frame = 0;
  const tick = () => {
    analyser.getByteTimeDomainData(data);
    let sum = 0;
    for (const value of data) {
      const centered = (value - 128) / 128;
      sum += centered * centered;
    }
    const rms = Math.sqrt(sum / data.length);
    setLevel(rms);
    if (rms > 0.045) {
      heard = true;
      silentSince = null;
    } else if (heard) {
      silentSince = silentSince ?? performance.now();
      if (performance.now() - silentSince > 1200) {
        stop();
        return;
      }
    }
    frame = requestAnimationFrame(tick);
  };
  frame = requestAnimationFrame(tick);
  return () => {
    cancelAnimationFrame(frame);
    void context.close();
  };
}
