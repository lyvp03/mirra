"""Report DTOs (B5 3-4, 4-3; UC26; plan C9 section 2, D16, D17). Money is whole VND, AI costs
are USD. `ReportSummary` keeps every key the fake core of ai_service serves (`from`, `to`,
`revenue`, `orders_by_status`, `top_products`)."""

from __future__ import annotations

from datetime import date
from uuid import UUID

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field

# --------------------------------------------------------------------------- from ai_service


class _AiPart(BaseModel):
    model_config = ConfigDict(extra="ignore")


class JobKindUsage(_AiPart):
    kind: str
    total: int
    completed: int
    failed: int
    success_rate: float | None


class RoleCount(_AiPart):
    role: str
    count: int


class FeatureCost(_AiPart):
    feature: str
    units: int
    cost_usd: float


class DayCost(_AiPart):
    date: date
    cost_usd: float


class Budget(_AiPart):
    spent_usd: float
    cap_usd: float
    ratio: float
    warning: bool  # from 80 % of `ai.budget_usd_month`


class TryOnPairIn(_AiPart):
    user_id: UUID
    variant_ids: list[UUID]
    first_at: AwareDatetime


class AiUsageIn(_AiPart):
    """`GET /internal/v1/usage/summary` of ai_service (B5 4-3). `tryon_pairs` is optional until
    every ai_service sends it (D17)."""

    tryon_jobs: list[JobKindUsage]
    webcam_seconds: int
    conversations: list[RoleCount]
    costs: list[FeatureCost]
    by_day: list[DayCost]
    budget: Budget
    tryon_pairs: list[TryOnPairIn] | None = None


# --------------------------------------------------------------------------- the summary


class AiSummary(BaseModel):
    tryon_jobs: list[JobKindUsage]
    webcam_seconds: int
    conversations: list[RoleCount]
    costs: list[FeatureCost]
    by_day: list[DayCost]
    budget: Budget


class DayRevenue(BaseModel):
    date: date
    revenue: int  # delivered orders created that day, lines and shipping
    orders: int  # orders created that day


class TopProduct(BaseModel):
    product_id: UUID
    slug: str
    product_name: str
    quantity: int
    revenue: int


class TryOnConversion(BaseModel):
    tried: int
    bought: int
    rate: float | None


class ReportSummary(BaseModel):
    model_config = ConfigDict(populate_by_name=True, serialize_by_alias=True)

    from_: date = Field(alias="from")
    to: date
    revenue: int  # DELIVERED orders created in the period: lines and shipping (D16)
    order_count: int  # every order created in the period
    delivered_count: int
    aov: int | None  # revenue / delivered_count; None without delivered orders
    orders_by_status: dict[str, int]  # only the statuses present
    revenue_by_day: list[DayRevenue]  # every day of the period
    top_products: list[TopProduct]  # 10 at most
    ai: AiSummary | None  # None when ai_service did not answer (UC26 2a)
    tryon_conversion: TryOnConversion | None
