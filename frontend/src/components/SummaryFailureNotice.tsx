export function SummaryFailureNotice({
  error,
  busy,
  onRetry,
}: {
  error: string;
  busy: boolean;
  onRetry: () => void;
}) {
  return (
    <div className="space-y-2">
      <p className="text-sm text-clay">{error}</p>
      <p className="text-sm text-[#667085]">No summary has been generated. The transcript is still available.</p>
      <button type="button" className="rounded-lg bg-tide px-4 py-2 text-sm font-semibold text-white" disabled={busy} onClick={onRetry}>
        {busy ? "Generating…" : "Retry summary generation"}
      </button>
    </div>
  );
}
