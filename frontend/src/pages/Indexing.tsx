import { useQuery } from "@tanstack/react-query";
import { Link } from "react-router-dom";
import { api } from "../api/client";

type Status = {
  counts: Record<string, number>;
  documents: Array<{ id: string; title: string; status: string; index_method: string | null; chunk_count: number; error_detail: string | null }>;
  collection: { name: string | null; available: boolean; points: number | null; vector_size: number | null; error: string | null };
};

export function IndexingPage() {
  const status = useQuery({
    queryKey: ["indexing"],
    queryFn: () => api<Status>("/knowledge/indexing-status"),
    refetchInterval: 2000,
  });
  const data = status.data;

  return (
    <div className="space-y-5">
      <h1 className="font-display text-4xl">Indexing progress</h1>
      <section className="rounded-3xl border border-line bg-white p-5">
        <p className="text-sm text-slate-600">
          Collection {data?.collection.name || "not created"} · points {data?.collection.points ?? "not reported"} · dimension {data?.collection.vector_size ?? "not set"}
        </p>
        {data?.collection.error && <p className="mt-2 text-sm text-clay">{data.collection.error}</p>}
        <div className="mt-4 flex flex-wrap gap-3 text-sm">
          {Object.entries(data?.counts ?? {}).map(([key, value]) => (
            <span key={key} className="rounded-full bg-mist px-3 py-1">{key}: {value}</span>
          ))}
        </div>
      </section>
      <div className="space-y-2">
        {(data?.documents ?? []).map((document) => (
          <Link key={document.id} to={`/knowledge/${document.id}`} className="block rounded-2xl border border-line bg-white px-4 py-3">
            <div className="flex justify-between gap-3">
              <span className="font-semibold">{document.title}</span>
              <span className="text-sm uppercase text-tide">{document.status}</span>
            </div>
            <p className="text-xs text-slate-500">{document.index_method || "pending"} · {document.chunk_count} chunks</p>
            {document.error_detail && <p className="text-sm text-clay">{document.error_detail}</p>}
          </Link>
        ))}
      </div>
    </div>
  );
}
