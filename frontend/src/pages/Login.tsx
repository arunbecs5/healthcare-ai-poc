import { FormEvent, useState } from "react";
import { api, ApiError } from "../api/client";
import { SafetyBanner } from "../components/SafetyBanner";

export function Login({ onSuccess }: { onSuccess: () => void }) {
  const [email, setEmail] = useState("admin@northwind-poc.local");
  const [password, setPassword] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [pending, setPending] = useState(false);

  async function submit(event: FormEvent) {
    event.preventDefault();
    setPending(true);
    setError(null);
    try {
      await api("/auth/login", { method: "POST", body: JSON.stringify({ email, password }) });
      onSuccess();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Sign-in failed.");
    } finally {
      setPending(false);
    }
  }

  return (
    <div className="min-h-screen">
      <SafetyBanner />
      <div className="mx-auto grid min-h-[calc(100vh-52px)] max-w-6xl items-center gap-8 px-4 py-10 md:grid-cols-2">
        <section>
          <p className="text-sm font-semibold uppercase tracking-[0.2em] text-tide">Fictional training environment</p>
          <h1 className="mt-3 font-display text-5xl font-extrabold text-ink">Healthcare voice assistant</h1>
          <p className="mt-4 max-w-xl text-lg text-slate-600">
            Ask questions about indexed fictional hospital documents by typing or speaking. Answers are grounded in those files when a hosted model is configured.
          </p>
          <ul className="mt-6 space-y-2 text-sm text-slate-600">
            <li>Hosted LLM, speech, and embedding APIs. No local model server.</li>
            <li>API keys stay encrypted on the server and are never sent back to this page.</li>
            <li>Demo mode is labeled when a provider key is missing. It does not invent a clinical answer.</li>
          </ul>
        </section>
        <form onSubmit={submit} className="rounded-3xl border border-line bg-white p-8 shadow-card">
          <h2 className="font-display text-3xl font-extrabold">Sign in</h2>
          <label className="mt-6 block text-sm font-semibold">
            Email
            <input className="mt-1 w-full rounded-xl border border-line px-3 py-2" value={email} onChange={(event) => setEmail(event.target.value)} autoComplete="username" />
          </label>
          <label className="mt-4 block text-sm font-semibold">
            Password
            <input className="mt-1 w-full rounded-xl border border-line px-3 py-2" type="password" value={password} onChange={(event) => setPassword(event.target.value)} autoComplete="current-password" />
          </label>
          {error && <p className="mt-3 text-sm text-clay">{error}</p>}
          <button className="mt-6 w-full rounded-xl bg-tide px-4 py-3 font-semibold text-white" disabled={pending} type="submit">
            {pending ? "Signing in…" : "Enter the training environment"}
          </button>
          <p className="mt-4 text-xs text-slate-500">
            POC accounts are created on first startup. The default administrator is admin@northwind-poc.local. Change that password before any shared use.
          </p>
        </form>
      </div>
    </div>
  );
}
