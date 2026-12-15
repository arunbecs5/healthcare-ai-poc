import { FormEvent, useState } from "react";
import { useNavigate } from "react-router-dom";
import { api, ApiError } from "../api/client";

export function UploadPage() {
  const navigate = useNavigate();
  const [title, setTitle] = useState("");
  const [file, setFile] = useState<File | null>(null);
  const [chunkSize, setChunkSize] = useState(1000);
  const [overlap, setOverlap] = useState(150);
  const [confirmed, setConfirmed] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [pending, setPending] = useState(false);

  async function submit(event: FormEvent) {
    event.preventDefault();
    if (!file) return;
    setPending(true);
    setError(null);
    const body = new FormData();
    body.append("file", file);
    if (title) body.append("title", title);
    body.append("chunk_size", String(chunkSize));
    body.append("chunk_overlap", String(overlap));
    body.append("external_processing_confirmed", confirmed ? "true" : "false");
    try {
      const document = await api<{ id: string }>("/knowledge/documents", { method: "POST", body });
      navigate(`/knowledge/${document.id}`);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Upload failed.");
    } finally {
      setPending(false);
    }
  }

  return (
    <form onSubmit={submit} className="mx-auto max-w-2xl space-y-4 rounded-3xl border border-line bg-white p-6 shadow-card">
      <h1 className="font-display text-4xl">Upload a document</h1>
      <p className="text-sm text-slate-600">PDF, DOCX, TXT, or Markdown. 20 MB maximum. Real patient files do not belong in this proof of concept.</p>
      <label className="block text-sm font-semibold">
        Title
        <input className="mt-1 w-full rounded-xl border border-line px-3 py-2" value={title} onChange={(event) => setTitle(event.target.value)} />
      </label>
      <label className="block text-sm font-semibold">
        File
        <input className="mt-1 block w-full" type="file" accept=".pdf,.docx,.txt,.md,.markdown" onChange={(event) => setFile(event.target.files?.[0] ?? null)} required />
      </label>
      <div className="grid grid-cols-2 gap-3">
        <label className="text-sm font-semibold">Chunk size
          <input className="mt-1 w-full rounded-xl border border-line px-3 py-2" type="number" value={chunkSize} onChange={(event) => setChunkSize(Number(event.target.value))} />
        </label>
        <label className="text-sm font-semibold">Overlap
          <input className="mt-1 w-full rounded-xl border border-line px-3 py-2" type="number" value={overlap} onChange={(event) => setOverlap(Number(event.target.value))} />
        </label>
      </div>
      <label className="flex items-start gap-2 text-sm">
        <input type="checkbox" checked={confirmed} onChange={(event) => setConfirmed(event.target.checked)} />
        I confirm this file is fictional or approved for external AI processing and contains no real patient information.
      </label>
      {error && <p className="text-sm text-clay">{error}</p>}
      <button className="rounded-xl bg-tide px-4 py-2 font-semibold text-white" disabled={pending || !confirmed} type="submit">
        {pending ? "Uploading…" : "Upload and index"}
      </button>
    </form>
  );
}
