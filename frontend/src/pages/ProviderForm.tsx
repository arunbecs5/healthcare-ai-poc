import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { FormEvent, useEffect, useState, type ReactNode } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import { api, ApiError } from "../api/client";
import type { Provider, Vendor } from "../types";

type FormState = {
  name: string;
  vendor: string;
  capability: string;
  api_base_url: string;
  model_name: string;
  api_key: string;
  temperature: string;
  max_output_tokens: string;
  timeout_seconds: number;
  retry_count: number;
  enabled: boolean;
  is_default: boolean;
  is_fallback: boolean;
  account_id: string;
  voice: string;
  input_per_million: string;
  output_per_million: string;
  per_audio_hour: string;
  per_million_characters: string;
};

const empty: FormState = {
  name: "",
  vendor: "groq",
  capability: "llm",
  api_base_url: "https://api.groq.com/openai/v1",
  model_name: "llama-3.3-70b-versatile",
  api_key: "",
  temperature: "0.2",
  max_output_tokens: "800",
  timeout_seconds: 60,
  retry_count: 2,
  enabled: false,
  is_default: false,
  is_fallback: false,
  account_id: "",
  voice: "",
  input_per_million: "",
  output_per_million: "",
  per_audio_hour: "",
  per_million_characters: "",
};

export function ProviderFormPage() {
  const { providerId } = useParams();
  const navigate = useNavigate();
  const queryClient = useQueryClient();
  const vendors = useQuery({ queryKey: ["vendors"], queryFn: () => api<Vendor[]>("/providers/vendors") });
  const providers = useQuery({ queryKey: ["providers"], queryFn: () => api<Provider[]>("/providers") });
  const existingProvider = providers.data?.find((item) => item.id === providerId);
  const [form, setForm] = useState<FormState>(empty);
  const [message, setMessage] = useState<string | null>(null);
  const [models, setModels] = useState<Array<{ model_id: string; guessed_capability: string | null }>>([]);

  useEffect(() => {
    if (!existingProvider) return;
    const price = (existingProvider.extra_config.list_price || {}) as Record<string, unknown>;
    setForm({
      ...empty,
      name: existingProvider.name,
      vendor: existingProvider.vendor,
      capability: existingProvider.capability,
      api_base_url: existingProvider.api_base_url,
      model_name: existingProvider.model_name,
      temperature: existingProvider.temperature?.toString() ?? "",
      max_output_tokens: existingProvider.max_output_tokens?.toString() ?? "",
      timeout_seconds: existingProvider.timeout_seconds,
      retry_count: existingProvider.retry_count,
      enabled: existingProvider.enabled,
      is_default: existingProvider.is_default,
      is_fallback: existingProvider.is_fallback,
      account_id: String(existingProvider.extra_config.account_id || ""),
      voice: String(existingProvider.extra_config.voice || ""),
      input_per_million: price.input_per_million?.toString() ?? "",
      output_per_million: price.output_per_million?.toString() ?? "",
      per_audio_hour: price.per_audio_hour?.toString() ?? "",
      per_million_characters: price.per_million_characters?.toString() ?? "",
    });
  }, [existingProvider]);

  const vendor = vendors.data?.find((item) => item.key === form.vendor);

  function applyVendor(key: string, capability = form.capability) {
    const spec = vendors.data?.find((item) => item.key === key);
    if (!spec) return;
    const nextCapability = spec.capabilities.includes(capability) ? capability : spec.capabilities[0];
    setForm((current) => ({
      ...current,
      vendor: key,
      capability: nextCapability,
      api_base_url: spec.default_base_url || current.api_base_url,
      model_name: spec.default_models[nextCapability] || "",
      voice: spec.voices[0] || current.voice,
    }));
  }

  const save = useMutation({
    mutationFn: async () => {
      const listPrice: Record<string, number> = {};
      if (form.input_per_million) listPrice.input_per_million = Number(form.input_per_million);
      if (form.output_per_million) listPrice.output_per_million = Number(form.output_per_million);
      if (form.per_audio_hour) listPrice.per_audio_hour = Number(form.per_audio_hour);
      if (form.per_million_characters) listPrice.per_million_characters = Number(form.per_million_characters);
      const extra: Record<string, unknown> = { ...(existingProvider?.extra_config || {}) };
      if (Object.keys(listPrice).length) {
        extra.list_price = { ...(typeof extra.list_price === "object" && extra.list_price ? extra.list_price : {}), ...listPrice };
      }
      if (form.account_id) extra.account_id = form.account_id;
      if (form.voice) extra.voice = form.voice;
      const payload = {
        name: form.name,
        vendor: form.vendor,
        capability: form.capability,
        api_base_url: form.api_base_url,
        model_name: form.model_name,
        api_key: form.api_key || null,
        temperature: form.capability === "llm" && form.temperature ? Number(form.temperature) : null,
        max_output_tokens: form.capability === "llm" && form.max_output_tokens ? Number(form.max_output_tokens) : null,
        timeout_seconds: Number(form.timeout_seconds),
        retry_count: Number(form.retry_count),
        enabled: form.enabled,
        is_default: form.is_default,
        is_fallback: form.is_fallback,
        extra_config: extra,
      };
      if (providerId) return api<Provider>(`/providers/${providerId}`, { method: "PUT", body: JSON.stringify(payload) });
      return api<Provider>("/providers", { method: "POST", body: JSON.stringify(payload) });
    },
    onSuccess: async (provider) => {
      setForm((current) => ({ ...current, api_key: "" }));
      await queryClient.invalidateQueries({ queryKey: ["providers"] });
      navigate(`/providers/${provider.id}`);
    },
    onError: (error) => setMessage(error instanceof ApiError ? error.message : "Save failed."),
  });

  async function testConnection() {
    if (!providerId) return;
    setMessage(null);
    try {
      const result = await api<{ success: boolean; message: string }>(`/providers/${providerId}/test`, { method: "POST" });
      setMessage(result.message);
    } catch (error) {
      setMessage(error instanceof ApiError ? error.message : "The connection test failed.");
    }
  }

  async function listModels() {
    if (!providerId) return;
    const rows = await api<Array<{ model_id: string; guessed_capability: string | null }>>(`/providers/${providerId}/models`);
    setModels(rows);
  }

  function submit(event: FormEvent) {
    event.preventDefault();
    setMessage(null);
    save.mutate();
  }

  return (
    <form onSubmit={submit} className="space-y-5">
      <Link to="/providers" className="text-sm text-tide">Back to providers</Link>
      <h1 className="font-display text-4xl">{providerId ? "Provider configuration" : "Add a provider"}</h1>
      {vendor && <p className="max-w-3xl text-sm text-slate-600">{vendor.notes}</p>}
      {existingProvider?.deprecated && (
        <p className="rounded-xl bg-amber-50 px-3 py-2 text-sm text-amberink">This vendor path is deprecated. A test will show whether the account still serves it.</p>
      )}
      <div className="grid gap-4 rounded-3xl border border-line bg-white p-6 md:grid-cols-2">
        <Field label="Name"><input className="field" value={form.name} onChange={(event) => setForm({ ...form, name: event.target.value })} required /></Field>
        <Field label="Vendor">
          <select className="field" value={form.vendor} onChange={(event) => applyVendor(event.target.value)}>
            {(vendors.data ?? []).map((item) => <option key={item.key} value={item.key}>{item.display_name}</option>)}
          </select>
        </Field>
        <Field label="Capability">
          <select className="field" value={form.capability} onChange={(event) => applyVendor(form.vendor, event.target.value)}>
            {(vendor?.capabilities ?? [form.capability]).map((item) => <option key={item} value={item}>{item}</option>)}
          </select>
        </Field>
        <Field label="Model"><input className="field" value={form.model_name} onChange={(event) => setForm({ ...form, model_name: event.target.value })} /></Field>
        <Field label="API endpoint" wide><input className="field" value={form.api_base_url} onChange={(event) => setForm({ ...form, api_base_url: event.target.value })} required /></Field>
        <Field label={existingProvider?.has_api_key ? `API key (saved ${existingProvider.api_key_hint})` : "API key"}>
          <input className="field" type="password" autoComplete="new-password" value={form.api_key} placeholder="Leave blank to keep the saved key" onChange={(event) => setForm({ ...form, api_key: event.target.value })} />
        </Field>
        {form.capability === "llm" && (
          <>
            <Field label="Temperature"><input className="field" value={form.temperature} onChange={(event) => setForm({ ...form, temperature: event.target.value })} /></Field>
            <Field label="Maximum output tokens"><input className="field" value={form.max_output_tokens} onChange={(event) => setForm({ ...form, max_output_tokens: event.target.value })} /></Field>
          </>
        )}
        <Field label="Timeout seconds"><input className="field" type="number" value={form.timeout_seconds} onChange={(event) => setForm({ ...form, timeout_seconds: Number(event.target.value) })} /></Field>
        <Field label="Retry count"><input className="field" type="number" value={form.retry_count} onChange={(event) => setForm({ ...form, retry_count: Number(event.target.value) })} /></Field>
        {form.vendor === "cloudflare" && (
          <Field label="Cloudflare account id"><input className="field" value={form.account_id} onChange={(event) => setForm({ ...form, account_id: event.target.value })} /></Field>
        )}
        {form.capability === "tts" && (
          <Field label="Voice">
            <input className="field" list="voices" value={form.voice} onChange={(event) => setForm({ ...form, voice: event.target.value })} />
            <datalist id="voices">{(vendor?.voices ?? []).map((voice) => <option key={voice} value={voice} />)}</datalist>
          </Field>
        )}
        <Field label="Input price / 1M tokens"><input className="field" value={form.input_per_million} onChange={(event) => setForm({ ...form, input_per_million: event.target.value })} placeholder="Optional estimate" /></Field>
        <Field label="Output price / 1M tokens"><input className="field" value={form.output_per_million} onChange={(event) => setForm({ ...form, output_per_million: event.target.value })} placeholder="Optional estimate" /></Field>
        <Field label="Price / audio hour"><input className="field" value={form.per_audio_hour} onChange={(event) => setForm({ ...form, per_audio_hour: event.target.value })} placeholder="Optional estimate" /></Field>
        <Field label="Price / 1M characters"><input className="field" value={form.per_million_characters} onChange={(event) => setForm({ ...form, per_million_characters: event.target.value })} placeholder="Optional estimate" /></Field>
        <label className="flex items-center gap-2 text-sm"><input type="checkbox" checked={form.enabled} onChange={(event) => setForm({ ...form, enabled: event.target.checked })} /> Enabled</label>
        <label className="flex items-center gap-2 text-sm"><input type="checkbox" checked={form.is_default} onChange={(event) => setForm({ ...form, is_default: event.target.checked, is_fallback: event.target.checked ? false : form.is_fallback })} /> Default for this capability</label>
        <label className="flex items-center gap-2 text-sm"><input type="checkbox" checked={form.is_fallback} onChange={(event) => setForm({ ...form, is_fallback: event.target.checked, is_default: event.target.checked ? false : form.is_default })} /> Fallback for this capability</label>
      </div>
      {vendor && (
        <p className="text-xs text-slate-500">
          Chat streaming: {vendor.supports_llm_stream ? "available for LLM calls" : "not offered"}.
          Speech streaming: {vendor.supports_tts_stream ? "available" : "complete audio files only"}.
          Transcription streaming: {vendor.supports_stt_stream ? "available" : "complete audio files only"}.
        </p>
      )}
      {message && <p className="rounded-xl bg-mist px-3 py-2 text-sm">{message}</p>}
      <div className="flex flex-wrap gap-3">
        <button className="rounded-xl bg-tide px-4 py-2 font-semibold text-white" type="submit">{save.isPending ? "Saving…" : "Save provider"}</button>
        {providerId && <button className="rounded-xl border border-line px-4 py-2" type="button" onClick={() => void testConnection()}>Test connection</button>}
        {providerId && <button className="rounded-xl border border-line px-4 py-2" type="button" onClick={() => void listModels()}>List models</button>}
      </div>
      {models.length > 0 && (
        <ul className="max-h-64 overflow-auto rounded-2xl border border-line bg-white p-4 text-sm">
          {models.slice(0, 80).map((model) => (
            <li key={model.model_id}>
              <button type="button" className="text-left text-tide" onClick={() => setForm({ ...form, model_name: model.model_id })}>
                {model.model_id}
              </button>
              <span className="ml-2 text-xs text-slate-500">{model.guessed_capability || "unclassified"}</span>
            </li>
          ))}
        </ul>
      )}
      <style>{`.field{margin-top:0.25rem;width:100%;border:1px solid #d5e2e4;border-radius:0.75rem;padding:0.5rem 0.75rem}`}</style>
    </form>
  );
}

function Field({ label, children, wide = false }: { label: string; children: ReactNode; wide?: boolean }) {
  return (
    <label className={`block text-sm font-semibold ${wide ? "md:col-span-2" : ""}`}>
      {label}
      {children}
    </label>
  );
}
