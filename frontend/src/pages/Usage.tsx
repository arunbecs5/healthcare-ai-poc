import { useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { api } from "../api/client";
import { formatCost, formatNumber, formatWhen } from "../lib/format";

type Summary = {
  cost_label: string;
  totals: {
    requests: number;
    input_tokens: number | null;
    output_tokens: number | null;
    audio_seconds: number | null;
    estimated_cost_usd: number | null;
    failed_requests: number;
    unpriced_requests: number;
  };
  llm_requests: number;
  stt_requests: number;
  tts_requests: number;
  embedding_requests: number;
  average_llm_latency_ms: number | null;
  average_transcription_latency_ms: number | null;
  average_speech_latency_ms: number | null;
};

type ProviderRow = {
  provider_name: string;
  model_name: string | null;
  capability: string;
  requests: number;
  input_tokens: number | null;
  output_tokens: number | null;
  audio_seconds: number | null;
  estimated_cost_usd: number | null;
  failed_requests: number;
  average_latency_ms: number | null;
};

type LogRow = {
  id: string;
  created_at: string;
  capability: string;
  provider_name: string;
  model_name: string | null;
  status: string;
  input_tokens: number | null;
  output_tokens: number | null;
  estimated_cost_usd: number | null;
  cost_basis: string | null;
  error_detail: string | null;
};

export function UsagePage() {
  const [preset, setPreset] = useState("7d");
  const [start, setStart] = useState("");
  const [end, setEnd] = useState("");
  const query = preset === "custom" && start && end
    ? `preset=custom&start=${encodeURIComponent(new Date(start).toISOString())}&end=${encodeURIComponent(new Date(end).toISOString())}`
    : `preset=${preset}`;
  const enabled = preset !== "custom" || Boolean(start && end);
  const summary = useQuery({ queryKey: ["usage-summary", query], queryFn: () => api<Summary>(`/usage/summary?${query}`), enabled });
  const providers = useQuery({ queryKey: ["usage-providers", query], queryFn: () => api<ProviderRow[]>(`/usage/providers?${query}`), enabled });
  const logs = useQuery({ queryKey: ["usage-logs", query], queryFn: () => api<{ items: LogRow[] }>(`/usage/logs?${query}`), enabled });
  const totals = summary.data?.totals;

  return (
    <div className="space-y-6">
      <header>
        <h1 className="font-display text-4xl">AI usage</h1>
        <p className="mt-2 max-w-3xl text-sm text-slate-600">{summary.data?.cost_label || "Estimated costs use configured list prices. Missing provider usage stays blank."}</p>
      </header>
      <div className="flex flex-wrap gap-2">
        {[
          ["today", "Today"],
          ["7d", "Last 7 days"],
          ["30d", "Last 30 days"],
          ["custom", "Custom"],
        ].map(([value, label]) => (
          <button key={value} className={`rounded-full px-4 py-2 text-sm ${preset === value ? "bg-tide text-white" : "bg-white border border-line"}`} type="button" onClick={() => setPreset(value)}>
            {label}
          </button>
        ))}
        {preset === "custom" && (
          <>
            <input className="rounded-xl border border-line px-3" type="datetime-local" value={start} onChange={(event) => setStart(event.target.value)} />
            <input className="rounded-xl border border-line px-3" type="datetime-local" value={end} onChange={(event) => setEnd(event.target.value)} />
          </>
        )}
      </div>
      <section className="grid gap-3 md:grid-cols-4">
        <Stat label="LLM requests" value={formatNumber(summary.data?.llm_requests ?? null)} />
        <Stat label="Input tokens" value={formatNumber(totals?.input_tokens)} />
        <Stat label="Output tokens" value={formatNumber(totals?.output_tokens)} />
        <Stat label="Estimated spend" value={formatCost(totals?.estimated_cost_usd)} />
        <Stat label="STT requests" value={formatNumber(summary.data?.stt_requests ?? null)} />
        <Stat label="TTS requests" value={formatNumber(summary.data?.tts_requests ?? null)} />
        <Stat label="Embedding requests" value={formatNumber(summary.data?.embedding_requests ?? null)} />
        <Stat label="Audio seconds" value={formatNumber(totals?.audio_seconds)} />
        <Stat label="Average LLM latency" value={summary.data?.average_llm_latency_ms == null ? "Not reported" : `${Math.round(summary.data.average_llm_latency_ms)} ms`} />
        <Stat label="Average transcription" value={summary.data?.average_transcription_latency_ms == null ? "Not reported" : `${Math.round(summary.data.average_transcription_latency_ms)} ms`} />
        <Stat label="Average speech generation" value={summary.data?.average_speech_latency_ms == null ? "Not reported" : `${Math.round(summary.data.average_speech_latency_ms)} ms`} />
        <Stat label="Failed requests" value={formatNumber(totals?.failed_requests ?? null)} />
      </section>
      <p className="text-xs text-slate-500">Unpriced requests in this range: {totals?.unpriced_requests ?? "not reported"}. They are excluded from the estimate.</p>
      <section className="overflow-x-auto rounded-3xl border border-line bg-white">
        <table className="min-w-full text-left text-sm">
          <thead className="bg-paper text-slate-500">
            <tr>
              <th className="px-3 py-2">Provider</th>
              <th className="px-3 py-2">Model</th>
              <th className="px-3 py-2">Capability</th>
              <th className="px-3 py-2">Requests</th>
              <th className="px-3 py-2">Tokens in/out</th>
              <th className="px-3 py-2">Estimate</th>
              <th className="px-3 py-2">Failed</th>
            </tr>
          </thead>
          <tbody>
            {(providers.data ?? []).map((row) => (
              <tr key={`${row.provider_name}-${row.model_name}-${row.capability}`} className="border-t border-line">
                <td className="px-3 py-2">{row.provider_name}</td>
                <td className="px-3 py-2">{row.model_name || "—"}</td>
                <td className="px-3 py-2">{row.capability}</td>
                <td className="px-3 py-2">{row.requests}</td>
                <td className="px-3 py-2">{formatNumber(row.input_tokens)} / {formatNumber(row.output_tokens)}</td>
                <td className="px-3 py-2">{formatCost(row.estimated_cost_usd)}</td>
                <td className="px-3 py-2">{row.failed_requests}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </section>
      <section className="space-y-2">
        {(logs.data?.items ?? []).map((row) => (
          <article key={row.id} className="rounded-2xl border border-line bg-white px-4 py-3 text-sm">
            <div className="flex flex-wrap justify-between gap-2">
              <span className="font-semibold">{row.provider_name} · {row.capability}</span>
              <span>{formatWhen(row.created_at)}</span>
            </div>
            <p className="text-slate-600">{row.status} · {row.model_name || "model not reported"} · {formatCost(row.estimated_cost_usd)}</p>
            {row.error_detail && <p className="text-clay">{row.error_detail}</p>}
          </article>
        ))}
      </section>
    </div>
  );
}

function Stat({ label, value }: { label: string; value: string }) {
  return (
    <article className="rounded-2xl border border-line bg-white p-4">
      <p className="text-xs uppercase tracking-wide text-slate-500">{label}</p>
      <p className="mt-2 text-xl font-semibold">{value}</p>
    </article>
  );
}
