import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Link } from "react-router-dom";
import { api } from "../api/client";
import type { Policy, Provider } from "../types";

export function ProvidersPage() {
  const queryClient = useQueryClient();
  const providers = useQuery({ queryKey: ["providers"], queryFn: () => api<Provider[]>("/providers") });
  const policies = useQuery({ queryKey: ["policies"], queryFn: () => api<Policy[]>("/providers/policies") });
  const savePolicy = useMutation({
    mutationFn: (policy: Policy) =>
      api(`/providers/policies/${policy.capability}`, { method: "PUT", body: JSON.stringify(policy) }),
    onSuccess: () => void queryClient.invalidateQueries({ queryKey: ["policies"] }),
  });
  const remove = useMutation({
    mutationFn: (id: string) => api(`/providers/${id}`, { method: "DELETE" }),
    onSuccess: () => void queryClient.invalidateQueries({ queryKey: ["providers"] }),
  });

  return (
    <div className="space-y-6">
      <header className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <h1 className="font-display text-4xl">AI provider management</h1>
          <p className="mt-2 max-w-3xl text-slate-600">
            Each row is one capability. Keys are encrypted on the server. This page only shows whether a key is saved, plus a short hint.
          </p>
        </div>
        <Link to="/providers/new" className="rounded-xl bg-tide px-4 py-2 font-semibold text-white">Add provider</Link>
      </header>
      <section className="grid gap-3 md:grid-cols-2">
        {(policies.data ?? []).map((policy) => (
          <article key={policy.capability} className="rounded-2xl border border-line bg-white p-4">
            <h2 className="font-semibold uppercase tracking-wide text-tide">{policy.capability}</h2>
            <p className="mt-2 text-sm text-slate-600">Fallback switches only when this box is on. Leave it off for privacy-sensitive workloads.</p>
            <label className="mt-3 flex items-center gap-2 text-sm">
              <input
                type="checkbox"
                checked={policy.privacy_fallback_allowed}
                onChange={(event) => savePolicy.mutate({ ...policy, privacy_fallback_allowed: event.target.checked })}
              />
              Allow fallback for this capability
            </label>
          </article>
        ))}
      </section>
      <div className="overflow-x-auto rounded-3xl border border-line bg-white">
        <table className="min-w-full text-left text-sm">
          <thead className="bg-paper text-slate-500">
            <tr>
              <th className="px-4 py-3">Name</th>
              <th className="px-4 py-3">Capability</th>
              <th className="px-4 py-3">Model</th>
              <th className="px-4 py-3">Key</th>
              <th className="px-4 py-3">Role</th>
              <th className="px-4 py-3">Status</th>
              <th className="px-4 py-3"></th>
            </tr>
          </thead>
          <tbody>
            {(providers.data ?? []).map((provider) => (
              <tr key={provider.id} className="border-t border-line">
                <td className="px-4 py-3">
                  <div className="font-semibold">{provider.name}</div>
                  <div className="text-xs text-slate-500">{provider.vendor_label}{provider.deprecated ? " · deprecated model path" : ""}</div>
                </td>
                <td className="px-4 py-3 uppercase">{provider.capability}</td>
                <td className="px-4 py-3">{provider.model_name || "—"}</td>
                <td className="px-4 py-3">{provider.has_api_key ? provider.api_key_hint : "Not saved"}</td>
                <td className="px-4 py-3">
                  {provider.is_default ? "Default" : ""} {provider.is_fallback ? "Fallback" : ""}
                  {!provider.is_default && !provider.is_fallback ? "—" : ""}
                </td>
                <td className="px-4 py-3">{provider.enabled ? provider.status : "Disabled"}</td>
                <td className="px-4 py-3 text-right">
                  <Link className="text-tide" to={`/providers/${provider.id}`}>Configure</Link>
                  <button className="ml-3 text-clay" type="button" onClick={() => remove.mutate(provider.id)}>Delete</button>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  );
}
