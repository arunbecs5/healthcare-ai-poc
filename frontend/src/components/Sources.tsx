import type { Source } from "../types";

export function Sources({ sources, notice }: { sources: Source[]; notice?: string | null }) {
  if (!sources.length && !notice) return null;
  return (
    <div className="mt-3 space-y-2">
      {notice && <p className="text-xs text-slate-600">{notice}</p>}
      {sources.length > 0 && (
        <p className="text-xs font-semibold uppercase tracking-wide text-tide">
          {sources.length} retrieved {sources.length === 1 ? "excerpt" : "excerpts"}
        </p>
      )}
      {sources.map((source, index) => (
        <article key={source.chunk_id || index} className="rounded-xl border border-line bg-white p-3 text-sm">
          <div className="flex flex-wrap gap-2 text-xs text-slate-500">
            <span className="font-semibold text-ink">[{index + 1}] {source.document_title}</span>
            <span>Page {source.page_number ?? "not available"}</span>
            <span>
              {source.score_label === "keyword_overlap" ? "Keyword overlap" : "Qdrant score"}{" "}
              {source.score ?? "not reported"}
            </span>
          </div>
          <p className="mt-2 text-slate-700">{source.snippet}</p>
        </article>
      ))}
    </div>
  );
}
