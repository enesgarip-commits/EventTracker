import { useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import { listEventsRequest, listGroupsRequest } from '../api/client';
import AppHeader from '../components/AppHeader';
import { formatTimeRange, groupByDay } from '../utils/eventDays';

const PERIODS = [
  { value: 'today', label: 'Today' },
  { value: 'week', label: '1 week' },
  { value: '2weeks', label: '2 weeks' },
  { value: 'month', label: '1 month' },
];

const STATUS_LABELS = {
  ON_TIME: 'On time',
  DELAYED: 'Delayed',
  MOVED: 'Moved',
  CANCELED: 'Canceled',
};

// FR-19: the last period and group choice is remembered on this device.
const FILTERS_KEY = 'eventtracker_event_filters';

function loadFilters() {
  let saved = null;
  try {
    saved = JSON.parse(localStorage.getItem(FILTERS_KEY));
  } catch {
    saved = null;
  }
  const knownPeriod = PERIODS.some((p) => p.value === saved?.period);
  return {
    period: knownPeriod ? saved.period : 'week',
    groupId: typeof saved?.groupId === 'string' ? saved.groupId : '',
  };
}

export default function MyEventsPage() {
  const [filters, setFilters] = useState(loadFilters);
  const [groups, setGroups] = useState(null);
  const [events, setEvents] = useState(null);
  const [error, setError] = useState('');

  // A remembered group the user has since left falls back to "All groups".
  const groupId = groups?.some((g) => String(g.id) === filters.groupId)
    ? filters.groupId
    : '';

  useEffect(() => {
    let cancelled = false;
    listGroupsRequest()
      .then((data) => !cancelled && setGroups(data))
      .catch((err) => !cancelled && setError(err.message));
    return () => {
      cancelled = true;
    };
  }, []);

  useEffect(() => {
    if (!groups?.length) {
      return undefined;
    }
    let cancelled = false;
    setEvents(null);
    listEventsRequest({ period: filters.period, groupId })
      .then((data) => !cancelled && setEvents(data))
      .catch((err) => !cancelled && setError(err.message));
    return () => {
      cancelled = true;
    };
  }, [groups, filters.period, groupId]);

  function updateFilters(change) {
    const next = { ...filters, ...change };
    setFilters(next);
    localStorage.setItem(FILTERS_KEY, JSON.stringify(next));
  }

  return (
    <main className="events-page">
      <AppHeader title="My Events" />

      {error && (
        <p className="form-error" role="alert">
          {error}
        </p>
      )}

      {groups?.length === 0 && (
        <section className="card empty-state">
          <p>You are not in any group yet, so there are no events to show.</p>
          <Link to="/join" className="btn-primary">
            Join a group
          </Link>
          <Link to="/groups" className="text-link">
            or create one
          </Link>
        </section>
      )}

      {groups?.length > 0 && (
        <>
          {groups.some((g) => g.role === 'ORGANIZER') && (
            <Link to="/events/new" className="btn-primary new-event-btn">
              New event
            </Link>
          )}
          <div className="event-filters">
            <label className="field">
              <span>Period</span>
              <select
                value={filters.period}
                onChange={(e) => updateFilters({ period: e.target.value })}
              >
                {PERIODS.map((p) => (
                  <option key={p.value} value={p.value}>
                    {p.label}
                  </option>
                ))}
              </select>
            </label>
            <label className="field">
              <span>Group</span>
              <select
                value={groupId}
                onChange={(e) => updateFilters({ groupId: e.target.value })}
              >
                <option value="">All groups</option>
                {groups.map((g) => (
                  <option key={g.id} value={String(g.id)}>
                    {g.name}
                  </option>
                ))}
              </select>
            </label>
          </div>

          {events === null && !error && (
            <p className="events-empty">Loading…</p>
          )}
          {events?.length === 0 && (
            <p className="events-empty">No upcoming events in this period.</p>
          )}
          {events &&
            groupByDay(events).map((section) => (
              <section key={section.day.getTime()} aria-label={section.label}>
                <h2 className="section-title">{section.label}</h2>
                <ul className="group-list">
                  {section.events.map((event) => (
                    <EventCard key={event.id} event={event} day={section.day} />
                  ))}
                </ul>
              </section>
            ))}
        </>
      )}
    </main>
  );
}

function EventCard({ event, day }) {
  const canceled = event.status === 'CANCELED';
  return (
    <li className={`card event-card${canceled ? ' event-canceled' : ''}`}>
      <div className="group-row">
        <strong className="event-title">{event.title}</strong>
        <span className={`status-badge status-${event.status.toLowerCase()}`}>
          {STATUS_LABELS[event.status]}
        </span>
      </div>
      <p className="event-meta">
        {formatTimeRange(event.start_at, event.end_at, day)} ·{' '}
        {event.group_name}
      </p>
      <p className="event-meta">{event.location}</p>
      {event.can_edit && (
        <Link to={`/events/${event.id}/edit`} className="text-link">
          Edit or cancel
        </Link>
      )}
    </li>
  );
}
