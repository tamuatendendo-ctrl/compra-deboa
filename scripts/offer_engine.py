"""Motor determinístico de avaliação de ofertas. Não publica diretamente.

A pontuação é explicável e conservadora: sem histórico suficiente, preço de
referência confiável ou disponibilidade confirmada, a oferta não é aprovada.
"""
from dataclasses import dataclass, asdict
from statistics import median
from typing import Optional


@dataclass(frozen=True)
class OfferPolicy:
    min_score: int = 70
    min_discount_percent: float = 15.0
    min_history_observations: int = 5
    min_history_discount_percent: float = 10.0
    max_price_age_hours: int = 24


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
    policy: OfferPolicy = OfferPolicy(),
) -> dict:
    """Retorna score, status sugerido e motivos; não executa publicação."""
    reasons = []
    if current_price is None or current_price <= 0:
        raise ValueError("current_price precisa ser maior que zero")
    if shipping_price is not None and shipping_price < 0:
        raise ValueError("shipping_price não pode ser negativo")
    if coupon_discount < 0:
        raise ValueError("coupon_discount não pode ser negativo")

    shipping = shipping_price or 0.0
    final_price = max(0.0, current_price + shipping - coupon_discount)
    discount = None
    if reference_price and reference_price > 0:
        discount = max(0.0, (reference_price - final_price) / reference_price * 100)

    history = [float(x) for x in (price_history or []) if x and float(x) > 0]
    history_median = median(history) if len(history) >= policy.min_history_observations else None
    history_discount = None
    if history_median:
        history_discount = max(0.0, (history_median - final_price) / history_median * 100)

    score = 0
    if discount is not None:
        if discount >= 30: score += 35
        elif discount >= policy.min_discount_percent: score += 25
        elif discount > 0: score += 10
        else: reasons.append("sem_desconto_real_vs_referencia")
    else:
        reasons.append("preco_referencia_ausente")

    if history_median is not None:
        if history_discount >= 20: score += 30
        elif history_discount >= policy.min_history_discount_percent: score += 20
        elif history_discount > 0: score += 10
        else: reasons.append("preco_nao_supera_historico")
    else:
        reasons.append("historico_insuficiente")

    if availability == "in_stock":
        score += 15
    else:
        reasons.append("disponibilidade_nao_confirmada")

    if seller_rating is not None:
        if seller_rating >= 4.7: score += 10
        elif seller_rating >= 4.4: score += 7
        elif seller_rating >= 4.0: score += 3
        else: reasons.append("reputacao_vendedor_baixa")
    else:
        reasons.append("reputacao_vendedor_ausente")

    if affiliate_verified:
        score += 10
    else:
        reasons.append("link_afiliado_nao_verificado")

    score = min(100, score)
    if not affiliate_verified:
        status = "pending_affiliate"
    elif availability != "in_stock":
        status = "candidate"
    elif discount is None or discount < policy.min_discount_percent:
        status = "candidate"
    elif history_median is None or history_discount < policy.min_history_discount_percent:
        status = "candidate"
    elif score >= policy.min_score:
        status = "approved"
    else:
        status = "candidate"

    return {
        "status": status,
        "score": score,
        "current_price": round(final_price, 2),
        "reference_price": reference_price,
        "discount_percent": round(discount, 2) if discount is not None else None,
        "history_median": round(history_median, 2) if history_median is not None else None,
        "history_discount_percent": round(history_discount, 2) if history_discount is not None else None,
        "reasons": reasons,
        "policy": asdict(policy),
        "publishable": False,
    }
