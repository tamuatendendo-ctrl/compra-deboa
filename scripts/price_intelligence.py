"""Análise conservadora de histórico de preços para o Garimpeiro."""
from __future__ import annotations
from datetime import datetime, timedelta, timezone
from math import isfinite
from statistics import median
from typing import Iterable


def _timestamp(value):
    if not isinstance(value, str):
        return None
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
        if parsed.tzinfo is None:
            parsed = parsed.replace(tzinfo=timezone.utc)
        return parsed.astimezone(timezone.utc)
    except ValueError:
        return None


def analyze_price_history(
    observations: Iterable[dict],
    current_price: float,
    *,
    as_of: datetime | None = None,
    lookback_days: int = 90,
    min_observations: int = 5,
    suspicious_reference_price: float | None = None,
) -> dict:
    """Calcula baseline robusto; nunca declara desconto sem histórico suficiente.

    Entradas precisam conter price/final_price e observed_at. Datas futuras,
    preços inválidos e observações fora da janela são ignorados.
    """
    if isinstance(current_price, bool) or not isinstance(current_price, (int, float)) or not isfinite(current_price) or current_price <= 0:
        raise ValueError("current_price precisa ser um número finito maior que zero")
    if lookback_days < 1 or min_observations < 2:
        raise ValueError("janela e mínimo de observações inválidos")
    now = as_of or datetime.now(timezone.utc)
    if now.tzinfo is None:
        now = now.replace(tzinfo=timezone.utc)
    now = now.astimezone(timezone.utc)
    cutoff = now - timedelta(days=lookback_days)

    by_time = {}
    for item in observations:
        if not isinstance(item, dict):
            continue
        price = item.get("final_price", item.get("price"))
        observed = _timestamp(item.get("observed_at"))
        if isinstance(price, bool) or not isinstance(price, (int, float)) or not isfinite(price) or price <= 0 or observed is None:
            continue
        if observed < cutoff or observed > now:
            continue
        by_time[(observed, round(float(price), 2))] = round(float(price), 2)

    values = [price for _, price in sorted(by_time.items(), key=lambda pair: pair[0][0])]
    baseline = median(values) if len(values) >= min_observations else None
    lowest = min(values) if values else None
    highest = max(values) if values else None
    current_vs_median = round((baseline - current_price) / baseline * 100, 2) if baseline else None
    current_vs_lowest = round((lowest - current_price) / lowest * 100, 2) if lowest else None
    try:
        reference_value = float(suspicious_reference_price) if suspicious_reference_price is not None else None
    except (TypeError, ValueError):
        reference_value = None
    reference_suspicious = bool(
        baseline and reference_value is not None and isfinite(reference_value)
        and reference_value > baseline * 1.25
    )
    return {
        "observations_used": len(values),
        "lookback_days": lookback_days,
        "median_price": round(baseline, 2) if baseline is not None else None,
        "lowest_observed_price": round(lowest, 2) if lowest is not None else None,
        "highest_observed_price": round(highest, 2) if highest is not None else None,
        "current_vs_median_discount_percent": current_vs_median,
        "current_vs_lowest_discount_percent": current_vs_lowest,
        "reference_price_suspicious": reference_suspicious,
        "reference_price_limit": round(baseline * 1.25, 2) if baseline else None,
        "history_sufficient": baseline is not None,
        "as_of": now.isoformat().replace("+00:00", "Z"),
    }
