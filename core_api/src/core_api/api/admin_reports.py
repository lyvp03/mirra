"""/admin/reports (B5 3-4; UC26; plan C9 rule 6, D16-D18). Admin only."""

from __future__ import annotations

from datetime import date
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Query, Response

from core_api.api.deps import get_report_service, require_role
from core_api.core.security import CurrentUser
from core_api.domain.roles import Role
from core_api.schemas.reports import ReportSummary
from core_api.services.reports import ReportService

router = APIRouter(prefix="/admin/reports", tags=["admin"])
Reports = Annotated[ReportService, Depends(get_report_service)]
AdminUser = Annotated[CurrentUser, Depends(require_role(Role.ADMIN))]
FIRST_DAY, LAST_DAY = date(2000, 1, 1), date(2999, 12, 31)
From = Annotated[date, Query(alias="from", ge=FIRST_DAY, le=LAST_DAY)]
To = Annotated[date, Query(alias="to", ge=FIRST_DAY, le=LAST_DAY)]


@router.get("/summary")
async def summary(start: From, end: To, user: AdminUser, reports: Reports) -> ReportSummary:
    """Vietnam days `from` to `to`, both included, 1 to 366 of them (D16)."""
    return await reports.summary(start, end)


@router.get("/export")
async def export(
    start: From,
    end: To,
    user: AdminUser,
    reports: Reports,
    format: Literal["csv"] = "csv",
) -> Response:
    """The summary as CSV, UTF-8 with a BOM (D18)."""
    content = await reports.export_csv(start, end)
    name = f"mirra-bao-cao-{start.isoformat()}_{end.isoformat()}.csv"
    return Response(
        content,
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{name}"'},
    )
