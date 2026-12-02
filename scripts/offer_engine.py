"""Motor determinístico de avaliação de ofertas. Não publica diretamente.

A aprovação exige dados de preço recentes, referência, histórico suficiente,
estoque confirmado e link afiliado verificado. A política é provisória e
precisa ser calibrada com observações reais.
"""
from dataclasses import dataclass, asdict
from math import isfinite
from statistics import median
from typing import Optional


@dataclass(frozen=True)
class OfferPolicy:
    min_score: int = 70
    min_discount_percent: float = 15.0
    min_history_observations: int = 5
    min_history_discount_percent: float = 10.0
    max_price_age_hours: float = 24.0
    reference_price_max_history_ratio: float = 1.25


def _positive_number(name, value, *, allow_zero=False):
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not isfinite(value):
        raise ValueError(f"{name} precisa ser um número finito")
    if value < 0 or (value == 0 and not allow_zero):
        comparator = "não pode ser negativo" if allow_zero else "precisa ser maior que zero"
        raise ValueError(f"{name} {comparator}")
    return float(value)


def evaluate_offer(
    *,
    current_price: float,
    reference_price: Optional[float],
    shipping_price: Optional[float] = None,
    coupon_discount: float = 0,
    availability: str = "unknown",
    affiliate_verified: bool = False,
    seller_rating: Optional[float] = None,
    price_history: Optional[list[float]] = None,
    latest_price_observation_age_hours: Optional[float] = None,
    policy: OfferPolicy = OfferPolicy(),
) -> dict:
    """Retorna score, status sugerido e motivos; não executa publicação."""
    current = _positive_number("current_price", current_price)
    shipping = _positive_number("shipping_price", shipping_price, allow_zero=True) if shipping_price is not None else 0.0
    coupon = _positive_number("coupon_discount", coupon_discount, allow_zero=True)
    subtotal = current + shipping
    if coupon > subtotal:
        raise ValueError("coupon_discount não pode superar preço + frete")
    final_price = subtotal - coupon

    if reference_price is not None:
        reference = _positive_number("reference_price", reference_price)
    else:
        reference = None
    if seller_rating is not None:
        rating = _positive_number("seller_rating", seller_rating, allow_zero=True)
        if rating > 5:
            raise ValueError("seller_rating deve estar entre 0 e 5")
    else:
        rating = None
    if latest_price_observation_age_hours is not None:
        age = _positive_number("latest_price_observation_age_hours", latest_price_observation_age_hours, allow_zero=True)
    else:
        age = None
    if policy.min_history_observations < 1 or policy.max_price_age_hours <= 0:
        raise ValueError("política de histórico/idade inválida")

    reasons = []
    price_is_fresh = age is not None and age <= policy.max_price_age_hours
    if not price_is_fresh:
        reasons.append("preco_desatualizado_ou_sem_timestamp")

    discount = max(0.0, (reference - final_price) / reference * 100) if reference else None
    history = []
    for item in (price_history or []):
        history.append(_positive_number("price_history item", item))
    history_median = median(history) if len(history) >= policy.min_history_observations else None
    history_discount = max(0.0, (history_median - final_price) / history_median * 100) if history_median else None
    reference_price_suspicious = bool(
        history_median is not None and reference is not None
        and reference > history_median * policy.reference_price_max_history_ratio
    )

    score = 0
    if discount is not None:
        if reference_price_suspicious:
            reasons.append("preco_referencia_suspeito")
        elif discount >= 30:
            score += 35
        elif discount >= policy.min_discount_percent:
            score += 25
        elif discount > 0:
            score += 10
        else:
            reasons.append("sem_desconto_real_vs_referencia")
    else:
        reasons.append("preco_referencia_ausente")

    if history_median is not None:
        if history_discount >= 20:
            score += 30
        elif history_discount >= policy.min_history_discount_percent:
            score += 20
        elif history_discount > 0:
            score += 10
        else:
            reasons.append("preco_nao_supera_historico")
    else:
        reasons.append("historico_insuficiente")

    if availability == "in_stock":
        score += 15
    else:
        reasons.append("disponibilidade_nao_confirmada")

    if rating is not None:
        if rating >= 4.7:
            score += 10
        elif rating >= 4.4:
            score += 7
        elif rating >= 4.0:
            score += 3
        else:
            reasons.append("reputacao_vendedor_baixa")
    else:
        reasons.append("reputacao_vendedor_ausente")

    if affiliate_verified:
        score += 10
    else:
        reasons.append("link_afiliado_nao_verificado")

    score = min(100, score)
    if not affiliate_verified:
        status = "pending_affiliate"
    elif not price_is_fresh:
        status = "candidate"
    elif availability != "in_stock":
        status = "candidate"
    elif discount is None or discount < policy.min_discount_percent:
        status = "candidate"
    elif history_median is None or history_discount < policy.min_history_discount_percent:
        status = "candidate"
    elif reference_price_suspicious:
        status = "candidate"
    elif score >= policy.min_score:
        status = "approved"
    else:
        status = "candidate"

    return {
        "status": status,
        "score": score,
        "current_price": round(final_price, 2),
        "reference_price": reference,
        "discount_percent": round(discount, 2) if discount is not None else None,
        "history_median": round(history_median, 2) if history_median is not None else None,
        "reference_price_suspicious": reference_price_suspicious,
        "history_discount_percent": round(history_discount, 2) if history_discount is not None else None,
        "price_age_hours": age,
        "reasons": reasons,
        "policy": asdict(policy),
        "publishable": False,
    }
