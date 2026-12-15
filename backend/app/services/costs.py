from __future__ import annotations

from decimal import Decimal, ROUND_HALF_UP


def estimate_cost(
    extra: dict | None,
    *,
    input_tokens: int | None = None,
    output_tokens: int | None = None,
    audio_seconds: float | None = None,
    character_count: int | None = None,
) -> tuple[float | None, str]:
    """Estimate a cost only from configured list prices and metrics the provider actually returned.

    Missing prices or missing metrics stay null. They are never filled with zeroes.
    """
    price = (extra or {}).get("list_price") if isinstance(extra, dict) else None
    if not isinstance(price, dict) or not price:
        return None, "unavailable"
    audio_rate = ("per_audio_hour", Decimal(3600))
    if price.get("per_audio_hour") is None and price.get("per_audio_minute") is not None:
        audio_rate = ("per_audio_minute", Decimal(60))
    pairs = (
        (input_tokens, price.get("input_per_million"), Decimal(1_000_000)),
        (output_tokens, price.get("output_per_million"), Decimal(1_000_000)),
        (audio_seconds, price.get(audio_rate[0]), audio_rate[1]),
        (character_count, price.get("per_million_characters"), Decimal(1_000_000)),
    )
    components: list[Decimal] = []
    missing = False
    for metric, rate, divisor in pairs:
        if rate is None:
            continue
        if metric is None:
            missing = True
            continue
        components.append(Decimal(str(rate)) * Decimal(str(metric)) / divisor)
    if not components:
        return None, "unavailable"
    total = sum(components, Decimal("0")).quantize(Decimal("0.000001"), rounding=ROUND_HALF_UP)
    basis = "configured_list_price_partial" if missing else "configured_list_price"
    return float(total), basis
