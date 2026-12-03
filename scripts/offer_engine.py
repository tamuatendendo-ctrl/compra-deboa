"""Triagem comercial de ofertas. Aprovação e publicação são manuais no painel."""
from dataclasses import dataclass, asdict
from math import isfinite
from typing import Optional


@dataclass(frozen=True)
class OfferPolicy:
    minimum_savings_brl: float = 20.0
    max_price_age_hours: float = 24.0


def _number(name, value, *, allow_zero=False):
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not isfinite(value):
        raise ValueError(f"{name} precisa ser um número finito")
    if value < 0 or (value == 0 and not allow_zero):
        raise ValueError(f"{name} precisa ser maior que zero" if not allow_zero else f"{name} não pode ser negativo")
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
    """Calcula economia nominal; não exige histórico nem consulta checkout."""
    current = _number("current_price", current_price)
    shipping = _number("shipping_price", shipping_price, allow_zero=True) if shipping_price is not None else 0.0
    coupon = _number("coupon_discount", coupon_discount, allow_zero=True)
    if coupon > current + shipping:
        raise ValueError("coupon_discount não pode superar preço + frete")
    reference = _number("reference_price", reference_price) if reference_price is not None else None
    age = _number("latest_price_observation_age_hours", latest_price_observation_age_hours, allow_zero=True) if latest_price_observation_age_hours is not None else None
    final_price = round(current + shipping - coupon, 2)
    savings = round(reference - final_price, 2) if reference is not None else None
    discount = round(savings / reference * 100, 2) if reference and savings is not None else None
    fresh = age is not None and 0 <= age <= policy.max_price_age_hours
    qualifies = savings is not None and savings >= policy.minimum_savings_brl
    reasons = []
    if savings is None:
        reasons.append("preco_referencia_ausente")
    elif not qualifies:
        reasons.append("desconto_inferior_a_20_reais")
    if not fresh:
        reasons.append("preco_desatualizado_ou_sem_timestamp")
    if not affiliate_verified:
        reasons.append("link_afiliado_nao_verificado")
    if availability == "out_of_stock":
        reasons.append("produto_indisponivel_na_pagina")
    score = 70 if qualifies else 20
    if fresh:
        score += 10
    if affiliate_verified:
        score += 10
    if discount is not None and discount >= 30:
        score += 10
    return {
        "status": "candidate" if affiliate_verified else "pending_affiliate",
        "score": min(100, score),
        "current_price": final_price,
        "reference_price": reference,
        "savings_brl": savings,
        "discount_percent": discount,
        "reference_price_suspicious": False,
        "price_age_hours": age,
        "reasons": reasons,
        "policy": asdict(policy),
        "qualifies": qualifies,
        "publishable": False,
    }
