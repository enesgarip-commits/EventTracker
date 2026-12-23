import { useEffect, useState } from 'react';
import {
  Link,
  useNavigate,
  useParams,
  useSearchParams,
} from 'react-router-dom';
import {
  cancelEventRequest,
  createEventRequest,
  getEventRequest,
  listGroupsRequest,
  updateEventRequest,
} from '../api/client';
import ActionButton from '../components/ActionButton';
import AppHeader from '../components/AppHeader';
import StatusMessage from '../components/StatusMessage';
import {
  STATUS_LABELS,
  changesFrom,
  detailsFrom,
  emptyFields,
  eventFromFields,
  fieldsFromEvent,
  lastWeeklyDate,
  repeatError,
  suggestedStatus,
  timeError,
  weeklyCount,
} from '../utils/eventForm';
import { usePanelFocus } from '../utils/usePanelFocus';

// /events/new creates an event; /events/:eventId/edit changes or cancels one
// (US-07 to US-09). Only organizers get here from the app.
export default function EventFormPage() {
  const { eventId } = useParams();
  return eventId ? <EditEvent eventId={eventId} /> : <NewEvent />;
}

function EventFields({ fields, onChange }) {
  const error = timeError(fields);
  const bind = (name) => ({
    value: fields[name],
    onChange: (e) => onChange(name, e.target.value),
  });

  return (
    <>
      <label className="field">
        <span>Title</span>
        <input required maxLength={200} {...bind('title')} />
      </label>
      <div className="time-fields">
        <label className="field">
          <span>Date</span>
          <input type="date" required {...bind('date')} />
        </label>
        <label className="field">
          <span>Starts</span>
          <input type="time" required {...bind('startTime')} />
        </label>
        <label className="field">
          <span>Ends</span>
          <input
            type="time"
            required
            aria-invalid={Boolean(error)}
            aria-describedby={error ? 'time-error' : undefined}
            {...bind('endTime')}
          />
        </label>
      </div>
      {error && (
        <p id="time-error" className="field-error" role="alert">
          {error}
        </p>
      )}
      {(error || fields.endsNextDay) && (
        <label className="checkbox-field">
          <input
            type="checkbox"
            checked={fields.endsNextDay}
            onChange={(e) => onChange('endsNextDay', e.target.checked)}
          />
          <span>Ends the next day</span>
        </label>
      )}
      <label className="field">
        <span>Location</span>
        <input required maxLength={200} {...bind('location')} />
      </label>
      <label className="field">
        <span>Description (optional)</span>
        <textarea rows={3} maxLength={2000} {...bind('description')} />
      </label>
    </>
  );
}

function NewEvent() {
  const navigate = useNavigate();
  const [searchParams] = useSearchParams();
  const [groups, setGroups] = useState(null);
  const [groupId, setGroupId] = useState(searchParams.get('group') ?? '');
  const [fields, setFields] = useState(emptyFields);
  const [repeat, setRepeat] = useState({ weekly: false, until: '' });
  const [error, setError] = useState('');
  const [submitting, setSubmitting] = useState(false);

  useEffect(() => {
    listGroupsRequest()
      .then((all) => setGroups(all.filter((g) => g.role === 'ORGANIZER')))
      .catch((err) => setError(err.message));
  }, []);

  const chosenGroup =
    groups?.find((g) => String(g.id) === groupId) ?? groups?.[0];

  async function handleSubmit(e) {
    e.preventDefault();
    setError('');
    setSubmitting(true);
    try {
      const created = await createEventRequest(chosenGroup.id, {
        ...eventFromFields(fields),
        repeat_weekly_until: repeat.weekly ? repeat.until : null,
      });
      // My Events may not show it: the chosen period can end before it.
      navigate(`/events/${created.id}`);
    } catch (err) {
      setError(err.message);
      setSubmitting(false);
    }
  }

  return (
    <main className="events-page">
      <AppHeader title="New event" />
      {error && (
        <p className="form-error" role="alert">
          {error}
        </p>
      )}
      {groups?.length === 0 && (
        <p className="events-empty">
          Only a group's organizers can create its events.{' '}
          <Link to="/groups">Create a group</Link> to organize one.
        </p>
      )}
      {groups?.length > 0 && (
        <form className="card event-form" onSubmit={handleSubmit}>
          <label className="field">
            <span>Group</span>
            <select
              value={String(chosenGroup.id)}
              onChange={(e) => setGroupId(e.target.value)}
            >
              {groups.map((g) => (
                <option key={g.id} value={String(g.id)}>
                  {g.name}
                </option>
              ))}
            </select>
          </label>
          <EventFields
            fields={fields}
            onChange={(name, value) =>
              setFields((f) => ({ ...f, [name]: value }))
            }
          />
          <WeeklyRepeat fields={fields} repeat={repeat} onChange={setRepeat} />
          <div className="form-actions">
            <ActionButton
              type="submit"
              className="btn-primary"
              inactive={
                submitting ||
                Boolean(timeError(fields) || repeatError(fields, repeat))
              }
            >
              {submitting ? 'Creating…' : 'Create event'}
            </ActionButton>
            <Link to="/events" className="muted-link">
              Back
            </Link>
          </div>
        </form>
      )}
    </main>
  );
}

function EditEvent({ eventId }) {
  const navigate = useNavigate();
  const [event, setEvent] = useState(null);
  const [fields, setFields] = useState(emptyFields);
  const [timesTouched, setTimesTouched] = useState(false);
  const [statusChoice, setStatusChoice] = useState('');
  const [scope, setScope] = useState('THIS_EVENT');
  const [reason, setReason] = useState('');
  const [error, setError] = useState('');
  const [submitting, setSubmitting] = useState(false);

  useEffect(() => {
    let cancelled = false;
    getEventRequest(eventId)
      .then((found) => {
        // A late answer must not erase what the organizer has typed.
        if (!cancelled) {
          setEvent(found);
          setFields(fieldsFromEvent(found));
        }
      })
      .catch((err) => !cancelled && setError(err.message));
    return () => {
      cancelled = true;
    };
  }, [eventId]);

  if (!event) {
    return (
      <main className="events-page">
        <AppHeader title="Edit event" />
        {error ? (
          <p className="form-error" role="alert">
            {error}
          </p>
        ) : (
          <p className="events-empty">Loading…</p>
        )}
      </main>
    );
  }

  if (!event.can_edit) {
    return (
      <main className="events-page">
        <AppHeader title="Edit event" />
        <p className="events-empty">
          Only the group's organizers can change an event, and only until it is
          canceled or over. <Link to="/events">Back to My Events</Link>
        </p>
      </main>
    );
  }

  const changes = changesFrom(event, fields, timesTouched);
  const suggested = suggestedStatus(event, changes);
  const newStatus = statusChoice || suggested;
  const unchanged =
    Object.keys(changes).length === 0 && newStatus === event.status;
  // FR-17: later events can still differ from this one, for example after
  // only this week was moved.
  const copying = unchanged && scope === 'THIS_AND_FUTURE';
  const nothingToSave = unchanged && !copying;
  // FR-22: title/description-only edits do not notify members.
  const willNotify =
    Boolean(changes.start_at || changes.end_at || changes.location) ||
    newStatus !== event.status;
  const notify = event.members_to_notify;

  // What saving does, shown above the button and read out by screen readers.
  function saveNote() {
    if (copying) {
      return "The later events will get this event's title, place and description. Members are notified if a place or status changes.";
    }
    if (nothingToSave) {
      return '';
    }
    return willNotify
      ? `Saving will notify ${notify} ${notify === 1 ? 'member' : 'members'}.`
      : 'Title and description edits do not notify members.';
  }

  function handleChange(name, value) {
    setFields((f) => ({ ...f, [name]: value }));
    if (['date', 'startTime', 'endTime', 'endsNextDay'].includes(name)) {
      setTimesTouched(true);
    }
  }

  async function handleSubmit(e) {
    e.preventDefault();
    setError('');
    setSubmitting(true);
    try {
      await updateEventRequest(event.id, {
        ...(copying ? detailsFrom(fields) : changes),
        ...(statusChoice && { status: statusChoice }),
        scope,
        ...(reason.trim() && { reason: reason.trim() }),
      });
      navigate('/events');
    } catch (err) {
      setError(err.message);
      setSubmitting(false);
    }
  }

  return (
    <main className="events-page">
      <AppHeader title="Edit event" />
      {error && (
        <p className="form-error" role="alert">
          {error}
        </p>
      )}
      <form className="card event-form" onSubmit={handleSubmit}>
        <p className="events-empty">
          {event.group_name} · now{' '}
          <strong>{STATUS_LABELS[event.status]}</strong>
        </p>
        <EventFields fields={fields} onChange={handleChange} />
        {event.series_id && (
          <ScopeChoice name="edit-scope" value={scope} onChange={setScope} />
        )}
        <label className="field">
          <span>Status</span>
          <select
            value={statusChoice}
            onChange={(e) => setStatusChoice(e.target.value)}
          >
            <option value="">Suggested: {STATUS_LABELS[suggested]}</option>
            {['ON_TIME', 'DELAYED', 'MOVED'].map((s) => (
              <option key={s} value={s}>
                {STATUS_LABELS[s]}
              </option>
            ))}
          </select>
        </label>
        <label className="field">
          <span>Reason for the change (optional)</span>
          <input
            maxLength={200}
            value={reason}
            onChange={(e) => setReason(e.target.value)}
            placeholder="e.g. The room is taken"
          />
        </label>
        <StatusMessage
          className={willNotify || copying ? 'notify-note' : 'events-empty'}
        >
          {saveNote()}
        </StatusMessage>
        <div className="form-actions">
          <ActionButton
            type="submit"
            className="btn-primary"
            inactive={submitting || nothingToSave || Boolean(timeError(fields))}
          >
            {submitting ? 'Saving…' : 'Save changes'}
          </ActionButton>
          <Link to="/events" className="muted-link">
            Back
          </Link>
        </div>
      </form>
      <CancelEvent event={event} onCanceled={() => navigate('/events')} />
    </main>
  );
}

// FR-15: canceling needs a second, explicit step.
function CancelEvent({ event, onCanceled }) {
  const [confirming, setConfirming] = useState(false);
  const [scope, setScope] = useState('THIS_EVENT');
  const [reason, setReason] = useState('');
  const [error, setError] = useState('');
  const [submitting, setSubmitting] = useState(false);
  const { panelRef, buttonRef } = usePanelFocus(confirming);

  async function handleCancel() {
    setError('');
    setSubmitting(true);
    try {
      await cancelEventRequest(event.id, reason.trim(), scope);
      onCanceled();
    } catch (err) {
      setError(err.message);
      setSubmitting(false);
    }
  }

  if (!confirming) {
    return (
      <button
        ref={buttonRef}
        type="button"
        className="btn-danger-outline"
        onClick={() => setConfirming(true)}
      >
        Cancel this event
      </button>
    );
  }

  const notify = event.members_to_notify;
  return (
    <section
      ref={panelRef}
      tabIndex={-1}
      className="card danger-zone"
      aria-labelledby="cancel-heading"
    >
      <h2 id="cancel-heading" className="card-title">
        Cancel “{event.title}”?
      </h2>
      <p>
        It stays in My Events as Canceled and can't be changed afterwards.{' '}
        {notify} {notify === 1 ? 'member' : 'members'} will be notified.
      </p>
      {error && (
        <p className="form-error" role="alert">
          {error}
        </p>
      )}
      {event.series_id && (
        <ScopeChoice name="cancel-scope" value={scope} onChange={setScope} />
      )}
      <label className="field">
        <span>Reason (optional)</span>
        <input
          maxLength={200}
          value={reason}
          onChange={(e) => setReason(e.target.value)}
        />
      </label>
      <div className="form-actions">
        <ActionButton
          type="button"
          className="btn-danger"
          inactive={submitting}
          onClick={handleCancel}
        >
          {submitting ? 'Canceling…' : 'Yes, cancel the event'}
        </ActionButton>
        <button
          type="button"
          className="btn-secondary"
          onClick={() => setConfirming(false)}
        >
          Keep it
        </button>
      </div>
    </section>
  );
}

// FR-17: "Repeat weekly" with the date of the last event (max 16 events).
function WeeklyRepeat({ fields, repeat, onChange }) {
  const error = repeatError(fields, repeat);
  const count = weeklyCount(fields.date, repeat.until);
  const weekday =
    fields.date &&
    new Date(`${fields.date}T12:00`).toLocaleDateString('en-GB', {
      weekday: 'long',
    });

  return (
    <div className="repeat-field">
      <label className="checkbox-field">
        <input
          type="checkbox"
          checked={repeat.weekly}
          onChange={(e) => onChange({ ...repeat, weekly: e.target.checked })}
        />
        <span>Repeat weekly</span>
      </label>
      {repeat.weekly && (
        <>
          <label className="field">
            <span>Last event on</span>
            <input
              type="date"
              required
              min={fields.date || undefined}
              max={fields.date ? lastWeeklyDate(fields.date) : undefined}
              aria-invalid={Boolean(error)}
              aria-describedby={error ? 'repeat-error' : undefined}
              value={repeat.until}
              onChange={(e) => onChange({ ...repeat, until: e.target.value })}
            />
          </label>
          {error ? (
            <p id="repeat-error" className="field-error" role="alert">
              {error}
            </p>
          ) : (
            count > 0 && (
              <p className="events-empty">
                Creates {count} {count === 1 ? 'event' : 'events'}, every{' '}
                {weekday}.
              </p>
            )
          )}
        </>
      )}
    </div>
  );
}

// FR-17: for an event in a weekly series, ask which events a change is for.
function ScopeChoice({ name, value, onChange }) {
  return (
    <fieldset className="scope-choice">
      <legend>This is a weekly event. Change:</legend>
      {[
        ['THIS_EVENT', 'This event only'],
        ['THIS_AND_FUTURE', 'This and all future events'],
      ].map(([option, label]) => (
        <label key={option} className="checkbox-field">
          <input
            type="radio"
            name={name}
            value={option}
            checked={value === option}
            onChange={() => onChange(option)}
          />
          <span>{label}</span>
        </label>
      ))}
    </fieldset>
  );
}
