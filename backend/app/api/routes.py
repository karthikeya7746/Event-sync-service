"""Thin read-only handlers: validate the request, read the startup index, return a model."""

from datetime import date
from typing import Annotated

from fastapi import APIRouter, HTTPException, Query, Request

from app import __version__
from app.api.index import ApiIndex
from app.api.queries import ConfidenceFilter, MeetingQuery, SortOrder, StatusFilter, matches, paginate, sort_items
from app.api.schemas import IssuesResponse, MeetingDetail, MeetingListResponse, SummaryResponse
from app.models import ClassificationValue
from app.reconciliation.models import MatchStatus
from app.schemas import HealthComponents, HealthResponse, HealthSettings

SERVICE_NAME = "event-sync-service"
MAX_PAGE_SIZE = 100

router = APIRouter(prefix="/api")


def _index(request: Request) -> ApiIndex:
    index = request.app.state.api_index
    if index is None:  # only possible if startup did not run
        raise HTTPException(status_code=503, detail="Data has not been loaded")
    return index


def _reject_unknown_or_repeated_params(request: Request, allowed: set[str]) -> None:
    """Typos such as `stauts=` would otherwise be ignored silently and return everything."""
    unknown = sorted(set(request.query_params) - allowed)
    if unknown:
        raise HTTPException(status_code=422, detail=f"Unknown query parameter(s): {', '.join(unknown)}. "
                                                    f"Allowed: {', '.join(sorted(allowed))}.")
    repeated = sorted(k for k in request.query_params if len(request.query_params.getlist(k)) > 1)
    if repeated:
        raise HTTPException(status_code=422, detail=f"Query parameter(s) given more than once: {', '.join(repeated)}.")


@router.get("/health", response_model=HealthResponse, summary="Service and pipeline status")
def health(request: Request) -> HealthResponse:
    index = _index(request)
    result, settings = index.result, request.app.state.settings
    return HealthResponse(
        status="ok", service=SERVICE_NAME, version=__version__,
        generated_at=result.normalization.generated_at,
        components=HealthComponents(api="ok", ingestion="ok", normalization="ok", matching="ok",
                                    duplicate_detection="ok", reconciliation="ok"),
        settings=HealthSettings(default_timezone=settings.default_timezone,
                                internal_domains=list(settings.internal_domains)),
        sources=result.normalization.summaries,
        matching=result.matching.summary,
        reconciliation=result.reconciliation.summary,
    )


LIST_PARAMS = {"q", "composition", "status", "classification", "owner", "date_from", "date_to", "confidence",
               "has_conflicts", "has_possible_match", "has_duplicate", "has_issues", "sort", "page", "page_size"}


@router.get("/meetings", response_model=MeetingListResponse, summary="List unified meetings")
def list_meetings(
    request: Request,
    q: Annotated[str | None, Query(min_length=1, max_length=200,
                                   description="Case-insensitive text search (titles, client, company, owner, "
                                               "organizer, attendees, location, source ids)")] = None,
    composition: Annotated[MatchStatus | None, Query(description="matched, crm_only or calendar_only")] = None,
    status: Annotated[StatusFilter | None, Query(description="A canonical status, 'disputed', or 'unknown'")] = None,
    classification: ClassificationValue | None = None,
    owner: Annotated[str | None, Query(min_length=1, max_length=200,
                                       description="Relationship owner, exact name, case-insensitive")] = None,
    date_from: Annotated[date | None, Query(description="Inclusive, YYYY-MM-DD")] = None,
    date_to: Annotated[date | None, Query(description="Inclusive, YYYY-MM-DD")] = None,
    confidence: Annotated[ConfidenceFilter | None, Query(description="high, medium, or none (not matched)")] = None,
    has_conflicts: bool | None = None,
    has_possible_match: bool | None = None,
    has_duplicate: bool | None = None,
    has_issues: Annotated[bool | None, Query(description="Has data-quality warnings or errors")] = None,
    sort: Annotated[SortOrder, Query(description="start (default), -start, or title")] = "start",
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(ge=1, le=MAX_PAGE_SIZE)] = 50,
) -> MeetingListResponse:
    _reject_unknown_or_repeated_params(request, LIST_PARAMS)
    for name, value in (("q", q), ("owner", owner)):
        if value is not None and not value.strip():
            raise HTTPException(status_code=422, detail=f"{name} must contain at least one non-space character.")
    if date_from and date_to and date_from > date_to:
        raise HTTPException(status_code=422, detail="date_from must be on or before date_to.")

    index = _index(request)
    query = MeetingQuery(q=q, composition=composition, status=status, classification=classification, owner=owner,
                         date_from=date_from, date_to=date_to, confidence=confidence, has_conflicts=has_conflicts,
                         has_possible_match=has_possible_match, has_duplicate=has_duplicate, has_issues=has_issues)
    selected = [i for i in index.items if matches(i, index.search_text[i.id], query)]
    page_items, info = paginate(sort_items(selected, sort), page, page_size)
    return MeetingListResponse(items=page_items, pagination=info,
                               applied_filters={**query.applied(), "sort": sort},
                               total_meetings=len(index.items))


@router.get("/meetings/{meeting_id}", response_model=MeetingDetail, summary="One unified meeting, in full",
            responses={404: {"description": "No meeting with this id"}})
def get_meeting(meeting_id: str, request: Request) -> MeetingDetail:
    _reject_unknown_or_repeated_params(request, set())
    detail = _index(request).detail(meeting_id)
    if detail is None:
        raise HTTPException(status_code=404, detail=f"Meeting '{meeting_id}' not found.")
    return detail


@router.get("/summary", response_model=SummaryResponse, summary="Counts of records, meetings, issues and relationships")
def get_summary(request: Request) -> SummaryResponse:
    _reject_unknown_or_repeated_params(request, set())
    return _index(request).summary.model_copy(deep=True)  # never hand out the stored object


@router.get("/issues", response_model=IssuesResponse, summary="Data-quality diagnostics")
def get_issues(request: Request) -> IssuesResponse:
    _reject_unknown_or_repeated_params(request, set())
    return _index(request).issues.model_copy(deep=True)


@router.get("/{unknown_path:path}", include_in_schema=False)
def unknown_api_route(unknown_path: str) -> None:
    """Registered last: any other /api/... GET is a JSON 404, never the frontend page."""
    raise HTTPException(status_code=404, detail=f"No API endpoint at /api/{unknown_path}.")


@router.api_route("/{unknown_path:path}", methods=["HEAD"], include_in_schema=False)
def head_not_supported(unknown_path: str) -> None:
    """Without this, HEAD requests would fall through to the static-file handler (404).
    POST/PUT/PATCH/DELETE/OPTIONS on /api already return 405."""
    raise HTTPException(status_code=405, detail="Only GET is supported on /api.", headers={"Allow": "GET"})
