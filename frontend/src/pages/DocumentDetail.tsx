import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Link, useNavigate, useParams } from "react-router-dom";
import { api } from "../api/client";
import { useSession } from "../stores/session";
import type { DocumentDetail } from "../types";

export function DocumentDetailPage() {
  const { documentId = "" } = useParams();
  const navigate = useNavigate();
  const role = useSession((state) => state.user?.role);
  const queryClient = useQueryClient();
  const document = useQuery({
    queryKey: ["document", documentId],
    queryFn: () => api<DocumentDetail>(`/knowledge/documents/${documentId}`),
    refetchInterval: (query) => (query.state.data?.status === "processing" ? 2000 : false),
  });
  const reindex = useMutation({
    mutationFn: () => api(`/knowledge/documents/${documentId}/reindex`, { method: "POST" }),
    onSuccess: () => void queryClient.invalidateQueries({ queryKey: ["document", documentId] }),
  });
  const remove = useMutation({
    mutationFn: () => api(`/knowledge/documents/${documentId}`, { method: "DELETE" }),
    onSuccess: () => navigate("/knowledge"),
  });
  const canWrite = role === "admin" || role === "operator";
  const detail = document.data;

  return (
    <div className="space-y-5">
      <Link className="text-sm text-tide" to="/knowledge">Knowledge base</Link>
      <header className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <h1 className="font-display text-4xl">{detail?.title || "Document"}</h1>
          <p className="mt-2 text-sm text-slate-600">
            {detail?.status} · {detail?.index_method || "pending"} · {detail?.chunk_count ?? 0} chunks
            {detail?.embedding_model ? ` · ${detail.embedding_model}` : ""}
          </p>
          {detail?.error_detail && <p className="mt-2 text-sm text-clay">{detail.error_detail}</p>}
        </div>
        {canWrite && (
          <div className="flex gap-2">
            <button className="rounded-xl border border-line px-4 py-2" type="button" onClick={() => reindex.mutate()}>Re-index</button>
            <button className="rounded-xl border border-clay px-4 py-2 text-clay" type="button" onClick={() => remove.mutate()}>Delete</button>
          </div>
        )}
      </header>
      <div className="space-y-3">
        {(detail?.chunks ?? []).map((chunk) => (
          <article key={chunk.id} className="rounded-2xl border border-line bg-white p-4">
            <p className="text-xs text-slate-500">Chunk {chunk.chunk_index + 1} · page {chunk.page_number ?? "not available"} · {chunk.char_count} characters</p>
            <p className="mt-2 whitespace-pre-wrap text-sm">{chunk.content}</p>
          </article>
        ))}
      </div>
    </div>
  );
}
