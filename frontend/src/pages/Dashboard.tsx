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

type ConsultDash = {
  total_consultations: number;
  active_discussions: number;
  completed_interviews: number;
  summaries_generated: number;
  pending_doctor_reviews: number;
  recent: {
    id: string;
    demo_patient: string;
    created_at: string;
    language: string;
    chief_complaint: string | null;
    status: string;
    summary_status: string;
  }[];
};

export function DashboardPage() {
  const role = useSession((state) => state.user?.role);
  const knowledge = useQuery({ queryKey: ["indexing"], queryFn: () => api<IndexStatus>("/knowledge/indexing-status") });
  const consultations = useQuery({ queryKey: ["consult-dashboard"], queryFn: () => api<ConsultDash>("/consultations/dashboard") });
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
      <section className="rounded-3xl border border-line bg-white p-6 shadow-card">
        <div className="flex items-center justify-between gap-3">
          <h2 className="font-display text-2xl">Voice consultation</h2>
          <Link to="/consultation" className="rounded-lg bg-tide px-4 py-2 text-sm font-semibold text-white">Start voice consultation</Link>
        </div>
        <p className="mt-2 text-sm text-slate-600">Counts come from stored consultations. Demonstration records are synthetic and are not real patient activity.</p>
        <div className="mt-4 grid gap-4 sm:grid-cols-5">
          <Metric label="Total consultations" value={String(consultations.data?.total_consultations ?? "—")} />
          <Metric label="Active consultations" value={String(consultations.data?.active_discussions ?? "—")} />
          <Metric label="Completed consultations" value={String(consultations.data?.completed_interviews ?? "—")} />
          <Metric label="Summaries generated" value={String(consultations.data?.summaries_generated ?? "—")} />
          <Metric label="Pending doctor reviews" value={String(consultations.data?.pending_doctor_reviews ?? "—")} />
        </div>
        <div className="mt-5 overflow-x-auto">
          <table className="w-full text-left text-sm">
            <thead className="text-xs uppercase tracking-wide text-slate-500">
              <tr>
                <th className="py-2">Consultation ID</th>
                <th>Demo ID</th>
                <th>Date</th>
                <th>Chief complaint</th>
                <th>Consultation</th>
                <th>Summary</th>
                <th></th>
              </tr>
            </thead>
            <tbody>
              {(consultations.data?.recent ?? []).length === 0 && (
                <tr><td className="py-3 text-slate-500" colSpan={7}>No consultations yet.</td></tr>
              )}
              {(consultations.data?.recent ?? []).map((item) => (
                <tr key={item.id} className="border-t border-line">
                  <td className="py-2 font-mono text-xs">{item.id.slice(0, 8)}</td>
                  <td>{item.demo_patient}</td>
                  <td>{new Date(item.created_at).toLocaleString()}</td>
                  <td>{item.chief_complaint || "Not provided"}</td>
                  <td>{item.status.replaceAll("_", " ")}</td>
                  <td>{item.summary_status.replaceAll("_", " ")}</td>
                  <td><Link className="font-semibold text-tideDark" to={item.status === "interviewing" || item.status === "paused" ? `/consultation/${item.id}` : `/consultation/${item.id}/summary`}>View</Link></td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </section>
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
