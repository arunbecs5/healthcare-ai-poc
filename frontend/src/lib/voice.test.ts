import { describe, expect, it } from "vitest";
import { initialVoiceState, voiceReducer } from "./voice";

describe("voice conversation state", () => {
  it("keeps a standard recording available for review", () => {
    let state = voiceReducer(initialVoiceState, { type: "start_recording" });
    state = voiceReducer(state, { type: "stop_recording" });
    state = voiceReducer(state, { type: "transcript" });
    expect(state.phase).toBe("review");
  });

  it("submits automatically only after conversational mode is enabled", () => {
    let state = voiceReducer(initialVoiceState, { type: "set_conversational", enabled: true });
    state = voiceReducer(state, { type: "start_recording" });
    state = voiceReducer(state, { type: "transcript" });
    expect(state.phase).toBe("thinking");
    state = voiceReducer(state, { type: "answer_ready" });
    state = voiceReducer(state, { type: "playback_ended" });
    expect(state.phase).toBe("recording");
  });

  it("interrupts speech by returning to the microphone", () => {
    const speaking = voiceReducer(initialVoiceState, { type: "answer_ready" });
    expect(voiceReducer(speaking, { type: "interrupt" }).phase).toBe("recording");
  });
});
