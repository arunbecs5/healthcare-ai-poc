export type VoicePhase = "idle" | "recording" | "transcribing" | "review" | "thinking" | "speaking" | "error";

export type VoiceState = {
  phase: VoicePhase;
  conversational: boolean;
  error: string | null;
};

export type VoiceEvent =
  | { type: "start_recording" }
  | { type: "stop_recording" }
  | { type: "transcript" }
  | { type: "edit" }
  | { type: "submit" }
  | { type: "answer_ready" }
  | { type: "playback_ended" }
  | { type: "interrupt" }
  | { type: "fail"; message: string }
  | { type: "reset" }
  | { type: "set_conversational"; enabled: boolean };

export const initialVoiceState: VoiceState = {
  phase: "idle",
  conversational: false,
  error: null,
};

export function voiceReducer(state: VoiceState, event: VoiceEvent): VoiceState {
  switch (event.type) {
    case "set_conversational":
      return { ...state, conversational: event.enabled };
    case "start_recording":
      return { ...state, phase: "recording", error: null };
    case "stop_recording":
      return state.phase === "recording" ? { ...state, phase: "transcribing" } : state;
    case "transcript":
      return { ...state, phase: state.conversational ? "thinking" : "review", error: null };
    case "edit":
      return { ...state, phase: "review" };
    case "submit":
      return { ...state, phase: "thinking", error: null };
    case "answer_ready":
      return { ...state, phase: "speaking" };
    case "playback_ended":
      return state.conversational
        ? { ...state, phase: "recording", error: null }
        : { ...state, phase: "idle" };
    case "interrupt":
      if (state.phase === "speaking" || state.phase === "thinking") {
        return { ...state, phase: "recording", error: null };
      }
      return state;
    case "fail":
      return { ...state, phase: "error", error: event.message };
    case "reset":
      return { ...state, phase: "idle", error: null };
    default:
      return state;
  }
}
