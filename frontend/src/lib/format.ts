export function formatWhen(value?: string | null) {
  if (!value) return "—";
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return value;
  return date.toLocaleString();
}

export function formatNumber(value: number | null | undefined) {
  if (value === null || value === undefined) return "Not reported";
  return value.toLocaleString();
}

export function formatCost(value: number | null | undefined) {
  if (value === null || value === undefined) return "Not priced";
  return `$${value.toFixed(6)} est.`;
}

export function costCaption(basis?: string | null) {
  if (basis === "configured_list_price") return "Estimated from the configured list price. This is not an invoice.";
  if (basis === "configured_list_price_partial") return "Partial estimate. A usage figure or list price was missing.";
  return "Cost unavailable. The provider did not return usage, or no list price is configured.";
}
