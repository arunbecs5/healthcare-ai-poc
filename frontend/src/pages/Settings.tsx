import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { FormEvent, useEffect, useState } from "react";
import { api, ApiError } from "../api/client";
import type { Settings } from "../types";

export function SettingsPage() {
  const queryClient = useQueryClient();
  const settings = useQuery({ queryKey: ["settings"], queryFn: () => api<Settings>("/settings") });
  const [form, setForm] = useState<Settings | null>(null);
  const [message, setMessage] = useState<string | null>(null);

  useEffect(() => {
    if (settings.data) setForm(settings.data);
  }, [settings.data]);

  const save = useMutation({
    mutationFn: (value: Settings) => api("/settings", { method: "PUT", body: JSON.stringify(value) }),
    onSuccess: async () => {
      setMessage("Settings saved.");
      await queryClient.invalidateQueries({ queryKey: ["settings"] });
    },
    onError: (error) => setMessage(error instanceof ApiError ? error.message : "Save failed."),
  });

  function submit(event: FormEvent) {
    event.preventDefault();
    if (form) save.mutate(form);
  }

  if (!form) return <p>Loading settings…</p>;

  return (
    <form onSubmit={submit} className="max-w-3xl space-y-4">
      <h1 className="font-display text-4xl">System settings</h1>
      <p className="text-sm text-slate-600">{form.clinical_notice}</p>
      <p className="rounded-2xl bg-mist p-4 text-sm">{form.recording_behavior}</p>
      <div className="grid gap-4 rounded-3xl border border-line bg-white p-6 md:grid-cols-2">
        <NumberField label="Chunk size" value={form.chunk_size} onChange={(value) => setForm({ ...form, chunk_size: value })} />
        <NumberField label="Chunk overlap" value={form.chunk_overlap} onChange={(value) => setForm({ ...form, chunk_overlap: value })} />
        <NumberField label="Retrieved excerpts" value={form.top_k} onChange={(value) => setForm({ ...form, top_k: value })} />
        <NumberField label="Generated audio retention hours" value={form.tts_retention_hours} onChange={(value) => setForm({ ...form, tts_retention_hours: value })} />
        <NumberField label="Requests per minute" value={form.requests_per_minute} onChange={(value) => setForm({ ...form, requests_per_minute: value })} />
        <NumberField label="Monthly request quota (0 = none)" value={form.monthly_request_quota} onChange={(value) => setForm({ ...form, monthly_request_quota: value })} />
        <label className="flex items-center gap-2 text-sm">
          <input type="checkbox" checked={form.autoplay} onChange={(event) => setForm({ ...form, autoplay: event.target.checked })} />
          Auto-play generated speech
        </label>
        <label className="flex items-center gap-2 text-sm">
          <input type="checkbox" checked={form.store_user_audio} onChange={(event) => setForm({ ...form, store_user_audio: event.target.checked })} />
          Request recording retention
        </label>
      </div>
      <p className="text-xs text-slate-500">Turning on recording retention stores the preference. This build still discards microphone audio after transcription.</p>
      {message && <p className="text-sm text-tide">{message}</p>}
      <button className="rounded-xl bg-tide px-4 py-2 font-semibold text-white" type="submit">Save settings</button>
    </form>
  );
}

function NumberField({ label, value, onChange }: { label: string; value: number; onChange: (value: number) => void }) {
  return (
    <label className="text-sm font-semibold">
      {label}
      <input className="mt-1 w-full rounded-xl border border-line px-3 py-2 font-normal" type="number" value={value} onChange={(event) => onChange(Number(event.target.value))} />
    </label>
  );
}
