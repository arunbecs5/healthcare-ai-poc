import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Link } from "react-router-dom";
import { api } from "../api/client";
import { formatWhen } from "../lib/format";
import { useSession } from "../stores/session";
import type { DocumentSummary } from "../types";

export function KnowledgePage() {
  const role = useSession((state) => state.user?.role);
  const queryClient = useQueryClient();
  const documents = useQuery({ queryKey: ["documents"], queryFn: () => api<DocumentSummary[]>("/knowledge/documents") });
  const canWrite = role === "admin" || role === "operator";
  const importSamples = useMutation({
    mutationFn: () => api<DocumentSummary[]>("/knowledge/documents/import-samples", { method: "POST" }),
    onSuccess: () => void queryClient.invalidateQueries({ queryKey: ["documents"] }),
  });

  return (
    <div className="space-y-6">
      <header className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <h1 className="font-display text-4xl">Knowledge base</h1>
          <p className="mt-2 max-w-3xl text-slate-600">
            Documents are chunked, embedded when an embedding provider is configured, and stored in Qdrant. Without embeddings they stay available for labeled keyword matching.
          </p>
        </div>
        {canWrite && (
          <div className="flex gap-2">
            <button className="rounded-xl border border-line px-4 py-2" type="button" onClick={() => importSamples.mutate()}>
              {importSamples.isPending ? "Loading…" : "Load fictional samples"}
            </button>
            <Link className="rounded-xl bg-tide px-4 py-2 font-semibold text-white" to="/knowledge/upload">Upload</Link>
          </div>
        )}
      </header>
      <Link className="text-sm text-tide" to="/knowledge/indexing">Indexing progress</Link>
      <div className="grid gap-3">
        {(documents.data ?? []).map((document) => (
          <Link key={document.id} to={`/knowledge/${document.id}`} className="rounded-2xl border border-line bg-white p-4 shadow-card">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <h2 className="text-lg font-semibold">{document.title}</h2>
              <span className="rounded-full bg-mist px-3 py-1 text-xs uppercase text-tideDark">{document.status}</span>
            </div>
            <p className="mt-1 text-sm text-slate-500">
              {document.index_method === "vector" ? "Vector index" : document.index_method === "keyword" ? "Keyword index" : "Not indexed"}
              {" · "}
              {document.chunk_count} chunks · {formatWhen(document.updated_at)}
            </p>
            {document.error_detail && <p className="mt-2 text-sm text-clay">{document.error_detail}</p>}
          </Link>
        ))}
        {documents.data?.length === 0 && <p className="text-slate-600">No documents yet. Load the fictional samples or upload a file.</p>}
      </div>
    </div>
  );
}
