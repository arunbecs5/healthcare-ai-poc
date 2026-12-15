import { useQuery } from "@tanstack/react-query";
import { Link } from "react-router-dom";
import { api } from "../api/client";
import { formatCost, formatNumber } from "../lib/format";
import { useSession } from "../stores/session";

type Summary = {
  totals: {
    requests: number;
    input_tokens: number | null;
    output_tokens: number | null;
    estimated_cost_usd: number | null;
    failed_requests: number;
    audio_seconds: number | null;
  };
  llm_requests: number;
  stt_requests: number;
  tts_requests: number;
  cost_label: string;
};

type IndexStatus = {
  counts: Record<string, number>;
  collection: { name: string | null; available: boolean; points: number | null; error: string | null };
};

export function DashboardPage() {
  const role = useSession((state) => state.user?.role);
  const knowledge = useQuery({ queryKey: ["indexing"], queryFn: () => api<IndexStatus>("/knowledge/indexing-status") });
  const usage = useQuery({
    queryKey: ["usage", "today"],
    queryFn: () => api<Summary>("/usage/summary?preset=today"),
    enabled: role === "admin" || role === "operator",
  });

  return (
    <div className="space-y-6">
      <header>
        <p className="text-sm font-semibold uppercase tracking-[0.18em] text-tide">Northwind training floor</p>
        <h1 className="font-display text-4xl">Today in the assistant</h1>
        <p className="mt-2 max-w-3xl text-slate-600">
          Upload fictional documents, ask by text or voice, and switch hosted providers from configuration. This screen is the working view of that proof of concept, not a generic analytics template.
        </p>
      </header>
      <div className="grid gap-4 md:grid-cols-3">
        <Link to="/voice" className="rounded-3xl bg-tide p-6 text-white shadow-card">
          <p className="text-sm uppercase tracking-wide text-white/80">Start here</p>
          <h2 className="mt-2 font-display text-3xl">Speak a training question</h2>
          <p className="mt-3 text-sm text-white/85">Record, review the transcript, then hear a grounded answer when speech providers are configured.</p>
        </Link>
        <Link to="/knowledge" className="rounded-3xl border border-line bg-white p-6 shadow-card">
          <p className="text-sm text-slate-500">Knowledge</p>
          <h2 className="mt-2 font-display text-3xl">{knowledge.data?.counts.indexed ?? "—"} indexed</h2>
          <p className="mt-2 text-sm text-slate-600">
            {knowledge.data?.counts.failed ?? 0} failed, {knowledge.data?.counts.processing ?? 0} processing.
            Collection {knowledge.data?.collection.available ? "is reachable" : "is not ready"}.
          </p>
        </Link>
        <Link to="/chat" className="rounded-3xl border border-line bg-white p-6 shadow-card">
          <p className="text-sm text-slate-500">Typed questions</p>
          <h2 className="mt-2 font-display text-3xl">Open the chat</h2>
          <p className="mt-2 text-sm text-slate-600">Streaming answers keep the retrieved excerpts beside the response.</p>
        </Link>
      </div>
      {(role === "admin" || role === "operator") && (
        <section className="rounded-3xl border border-line bg-white p-6 shadow-card">
          <h2 className="font-display text-2xl">Usage today</h2>
          <p className="mt-1 text-sm text-slate-500">{usage.data?.cost_label}</p>
          <div className="mt-4 grid gap-4 sm:grid-cols-4">
            <Metric label="LLM requests" value={formatNumber(usage.data?.llm_requests ?? null)} />
            <Metric label="Input tokens" value={formatNumber(usage.data?.totals.input_tokens)} />
            <Metric label="Output tokens" value={formatNumber(usage.data?.totals.output_tokens)} />
            <Metric label="Estimated spend" value={formatCost(usage.data?.totals.estimated_cost_usd)} />
            <Metric label="Speech-to-text" value={formatNumber(usage.data?.stt_requests ?? null)} />
            <Metric label="Text-to-speech" value={formatNumber(usage.data?.tts_requests ?? null)} />
            <Metric label="Audio seconds" value={formatNumber(usage.data?.totals.audio_seconds ?? null)} />
            <Metric label="Failed calls" value={formatNumber(usage.data?.totals.failed_requests ?? null)} />
          </div>
        </section>
      )}
    </div>
  );
}

function Metric({ label, value }: { label: string; value: string }) {
  return (
    <div>
      <p className="text-xs uppercase tracking-wide text-slate-500">{label}</p>
      <p className="mt-1 text-xl font-semibold">{value}</p>
    </div>
  );
}
