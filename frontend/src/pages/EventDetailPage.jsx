import { useEffect, useState } from 'react';
import { Link, useParams } from 'react-router-dom';
import { getEventRequest } from '../api/client';
import AddToCalendarButton from '../components/AddToCalendarButton';
import AppHeader from '../components/AppHeader';
import StatusBadge from '../components/StatusBadge';
import {
  ClockIcon,
  PencilIcon,
  PinIcon,
  RepeatIcon,
  UsersIcon,
} from '../components/Icons';
import { formatDateTime, formatTimeRange } from '../utils/eventDays';
import { STATUS_LABELS } from '../utils/eventForm';
import { useReturnCount } from '../utils/useReturnCount';

const FIELD_LABELS = {
  title: 'Title',
  location: 'Location',
  description: 'Description',
  status: 'Status',
};

function formatFieldValue(field, value) {
  if (value === null || value === undefined || value === '') {
    return '—';
  }
  if (field === 'status') {
    return STATUS_LABELS[value] ?? value;
  }
  if (field === 'start_at' || field === 'end_at') {
    return formatDateTime(value);
  }
  return String(value);
}

// US-08, US-12: full event details, what changed, and complete change history.
export default function EventDetailPage() {
  const { eventId } = useParams();
  const [event, setEvent] = useState(null);
  const [error, setError] = useState('');
  const returnCount = useReturnCount();

  useEffect(() => {
    let cancelled = false;
    getEventRequest(eventId)
      .then((found) => !cancelled && setEvent(found))
      .catch((err) => !cancelled && setError(err.message));
    return () => {
      cancelled = true;
    };
  }, [eventId, returnCount]);

  if (!event) {
    return (
      <main className="events-page">
        <AppHeader title="Event details" />
        {error ? (
          <p className="form-error" role="alert">
            {error}
          </p>
        ) : (
          <p className="events-empty">Loading…</p>
        )}
        <Link to="/events" className="muted-link">
          Back to My Events
        </Link>
      </main>
    );
  }

  const canceled = event.status === 'CANCELED';
  const status = event.status.toLowerCase();
  const latest = event.latest_change;
  const oldValues = latest?.old_values ?? {};
  const timeChanged = Boolean(oldValues.start_at || oldValues.end_at);
  const oldTimeRange = timeChanged
    ? formatTimeRange(
        oldValues.start_at ?? event.start_at,
        oldValues.end_at ?? event.end_at
      )
    : null;
  const currentTimeRange = formatTimeRange(event.start_at, event.end_at);
  const history = [...(event.history ?? [])].reverse();

  return (
    <main className="events-page">
      <AppHeader
        title="Event details"
        actions={
          <div className="event-card-actions">
            {event.can_edit && (
              <Link to={`/events/${event.id}/edit`} className="btn-primary">
                <PencilIcon size={16} />
                Edit or cancel
              </Link>
            )}
            <AddToCalendarButton eventId={event.id} className="btn-secondary" />
          </div>
        }
      />

      <article
        className={`card event-card event-${status}${canceled ? ' event-canceled' : ''}`}
      >
        <div className="event-top">
          <h2 className="event-detail-title">{event.title}</h2>
          <StatusBadge status={event.status} />
        </div>

        <ul className="event-meta">
          <li>
            <ClockIcon />
            {oldTimeRange ? (
              <span className="changed-value">
                <del className="old-value">{oldTimeRange}</del>
                <span role="img" aria-label="changed to">
                  →
                </span>
                <strong>{currentTimeRange}</strong>
              </span>
            ) : (
              currentTimeRange
            )}
            {event.series_id && (
              <span className="weekly-tag">
                <RepeatIcon size={14} />
                Weekly
              </span>
            )}
          </li>
          <li>
            <PinIcon />
            {oldValues.location ? (
              <span className="changed-value">
                <del className="old-value">{oldValues.location}</del>
                <span role="img" aria-label="changed to">
                  →
                </span>
                <strong>{event.location}</strong>
              </span>
            ) : (
              event.location
            )}
          </li>
          <li>
            <UsersIcon />
            {event.group_name}
          </li>
        </ul>

        {event.description && (
          <p className="event-description">{event.description}</p>
        )}

        {latest?.reason && (
          <p className="change-reason">
            “{latest.reason}”
            {latest.changed_by && <span> — {latest.changed_by}</span>}
          </p>
        )}
      </article>

      <section aria-labelledby="history-heading">
        <h2 id="history-heading" className="section-title">
          Change history
        </h2>
        {history.length === 0 ? (
          <p className="events-empty">No changes have been made yet.</p>
        ) : (
          <ol className="history-list">
            {history.map((entry, idx) => (
              <HistoryItem
                key={`${entry.changed_at}-${idx}`}
                entry={entry}
                event={event}
              />
            ))}
          </ol>
        )}
      </section>

      <Link to="/events" className="muted-link">
        Back to My Events
      </Link>
    </main>
  );
}

function HistoryItem({ entry, event }) {
  const fields = Object.keys(entry.new_values ?? {});
  const hasTimeChange =
    fields.includes('start_at') || fields.includes('end_at');
  const otherFields = fields.filter(
    (field) => field !== 'start_at' && field !== 'end_at'
  );

  return (
    <li className="card history-item">
      <div className="history-header">
        <strong>{entry.changed_by || 'Organizer'}</strong>
        <time dateTime={entry.changed_at}>
          {formatDateTime(entry.changed_at)}
        </time>
      </div>
      <ul className="history-diffs">
        {hasTimeChange && (
          <li>
            <span className="diff-label">Time:</span>{' '}
            <span className="changed-value">
              <del className="old-value">
                {formatTimeRange(
                  entry.old_values?.start_at ?? event.start_at,
                  entry.old_values?.end_at ?? event.end_at
                )}
              </del>
              <span role="img" aria-label="changed to">
                →
              </span>
              <strong>
                {formatTimeRange(
                  entry.new_values?.start_at ?? event.start_at,
                  entry.new_values?.end_at ?? event.end_at
                )}
              </strong>
            </span>
          </li>
        )}
        {otherFields.map((field) => (
          <li key={field}>
            <span className="diff-label">{FIELD_LABELS[field] ?? field}:</span>{' '}
            <span className="changed-value">
              <del className="old-value">
                {formatFieldValue(field, entry.old_values?.[field])}
              </del>
              <span role="img" aria-label="changed to">
                →
              </span>
              <strong>
                {formatFieldValue(field, entry.new_values?.[field])}
              </strong>
            </span>
          </li>
        ))}
      </ul>
      {entry.reason && <p className="change-reason">“{entry.reason}”</p>}
    </li>
  );
}
