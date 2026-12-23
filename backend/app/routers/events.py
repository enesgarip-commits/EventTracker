"""EventRouter: /events endpoints (SDD CD-2). Holds no business rules itself;
it translates HTTP <-> EventService calls and service errors -> status codes."""

from fastapi import APIRouter, Depends, HTTPException, Response, status

from app.dependencies import current_user, get_event_service, get_ics_builder
from app.models import Event, EventStatus, User
from app.schemas import CancelIn, EventDetailOut, EventIn, EventOut, EventPatchIn, RowId
from app.services.event_service import (
    EventClosed,
    EventDraft,
    EventNotFound,
    EventService,
    InvalidEvent,
    Period,
)
from app.services.group_service import GroupNotFound, NotOrganizer
from app.services.ics_builder import CalendarMethod, IcsBuilder

router = APIRouter(tags=["events"])

ERRORS = {
    EventNotFound: status.HTTP_404_NOT_FOUND,
    GroupNotFound: status.HTTP_404_NOT_FOUND,
    NotOrganizer: status.HTTP_403_FORBIDDEN,
    EventClosed: status.HTTP_409_CONFLICT,
    InvalidEvent: 422,  # same code FastAPI uses for invalid input
}


def detail(events: EventService, user: User, event: Event) -> EventDetailOut:
    role = events.roles_for(user).get(event.group_id)
    can_edit = events.can_edit(event, role)
    notify = events.members_to_notify(event) if can_edit else None
    return EventDetailOut.from_event(event, can_edit, notify)


@router.post(
    "/groups/{group_id}/events",
    response_model=EventDetailOut,
    status_code=status.HTTP_201_CREATED,
)
def create_event(
    group_id: RowId,
    body: EventIn,
    user: User = Depends(current_user),
    events: EventService = Depends(get_event_service),
) -> EventDetailOut:
    try:
        event = events.create(user, group_id, EventDraft(**body.model_dump()))
    except tuple(ERRORS) as exc:
        raise HTTPException(ERRORS[type(exc)], str(exc)) from exc
    return detail(events, user, event)


@router.get("/groups/{group_id}/events.ics", response_class=Response)
def download_group_ics(
    group_id: RowId,
    user: User = Depends(current_user),
    events: EventService = Depends(get_event_service),
    ics: IcsBuilder = Depends(get_ics_builder),
) -> Response:
    """Download all upcoming events of a group as one .ics file."""
    try:
        group, upcoming = events.list_upcoming_for_group(user, group_id)
    except GroupNotFound as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc
    return Response(
        ics.build_group(group.name, upcoming),
        media_type="text/calendar; charset=utf-8; method=PUBLISH",
        headers={"Content-Disposition": f'attachment; filename="group-{group.id}.ics"'},
    )


@router.get("/events", response_model=list[EventOut])
def list_my_events(
    period: Period = Period.WEEK,
    group_id: RowId | None = None,
    user: User = Depends(current_user),
    events: EventService = Depends(get_event_service),
) -> list[EventOut]:
    try:
        found = events.list_for(user, period, group_id)
    except GroupNotFound as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc
    roles = events.roles_for(user)
    result = []
    for event in found:
        can_edit = events.can_edit(event, roles.get(event.group_id))
        notify = events.members_to_notify(event) if can_edit else None
        result.append(EventOut.from_event(event, can_edit, notify))
    return result


# Must stay above /events/{event_id}, which also matches "/events/5.ics".
@router.get("/events/{event_id}.ics", response_class=Response)
def download_ics(
    event_id: RowId,
    user: User = Depends(current_user),
    events: EventService = Depends(get_event_service),
    ics: IcsBuilder = Depends(get_ics_builder),
) -> Response:
    """FR-21: "Add to calendar"."""
    try:
        event, _ = events.get_for(user, event_id)
    except EventNotFound as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc
    canceled = event.status == EventStatus.CANCELED
    method = CalendarMethod.CANCEL if canceled else CalendarMethod.REQUEST
    return Response(
        ics.build(event, method),
        media_type=f"text/calendar; charset=utf-8; method={method.value}",
        headers={"Content-Disposition": f'attachment; filename="event-{event.id}.ics"'},
    )


@router.get("/events/{event_id}", response_model=EventDetailOut)
def get_event(
    event_id: RowId,
    user: User = Depends(current_user),
    events: EventService = Depends(get_event_service),
) -> EventDetailOut:
    try:
        event, _ = events.get_for(user, event_id)
    except EventNotFound as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc
    return detail(events, user, event)


@router.patch("/events/{event_id}", response_model=EventDetailOut)
def edit_event(
    event_id: RowId,
    body: EventPatchIn,
    user: User = Depends(current_user),
    events: EventService = Depends(get_event_service),
) -> EventDetailOut:
    try:
        event = events.edit(
            user, event_id, body.changes(), body.reason, body.status, body.scope
        )
    except tuple(ERRORS) as exc:
        raise HTTPException(ERRORS[type(exc)], str(exc)) from exc
    return detail(events, user, event)


@router.post("/events/{event_id}/cancel", response_model=EventDetailOut)
def cancel_event(
    event_id: RowId,
    body: CancelIn | None = None,
    user: User = Depends(current_user),
    events: EventService = Depends(get_event_service),
) -> EventDetailOut:
    try:
        body = body or CancelIn()
        event = events.cancel(user, event_id, body.reason, body.scope)
    except tuple(ERRORS) as exc:
        raise HTTPException(ERRORS[type(exc)], str(exc)) from exc
    return detail(events, user, event)
