import { useEffect, useRef, useState } from 'react';
import { Link } from 'react-router-dom';
import { listEventsRequest, listGroupsRequest } from '../api/client';
import ActionButton from '../components/ActionButton';
import AddToCalendarButton from '../components/AddToCalendarButton';
import AppHeader from '../components/AppHeader';
import StatusBadge from '../components/StatusBadge';
import {
  ChevronDownIcon,
  ClockIcon,
  PencilIcon,
  PinIcon,
  PlusIcon,
  RepeatIcon,
  UsersIcon,
} from '../components/Icons';
import { formatTimeRange, groupByDay } from '../utils/eventDays';
import { useReturnCount } from '../utils/useReturnCount';

function startOfWeek(date) {
  const day = new Date(date.getFullYear(), date.getMonth(), date.getDate());
  // Monday = 0, Tuesday = 1, ..., Sunday = 6
  const offset = (day.getDay() + 6) % 7;
  day.setDate(day.getDate() - offset);
  return day;
}

function getWeekLabel(weekStart, today = new Date()) {
  const thisWeek = startOfWeek(today);
  const days = Math.round((weekStart - thisWeek) / 86_400_000);
  const dateText = weekStart.toLocaleDateString('en-GB', {
    day: 'numeric',
    month: 'short',
  });
  if (days === 0) {
    return `This week · Mon ${dateText}`;
  }
  if (days === 7) {
    return `Next week · Mon ${dateText}`;
  }
  return `Week of Mon ${dateText}`;
}

const PERIODS = [
  { value: 'today', label: 'Today' },
  { value: 'tomorrow', label: 'Tomorrow' },
  { value: 'week', label: '1 week' },
  { value: '2weeks', label: '2 weeks' },
  { value: 'month', label: '1 month' },
  { value: 'all', label: 'All upcoming' },
];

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
  // `groupIds: null` means all groups are selected. Also migrate old `groupId`.
  // `knownGroupIds` are the groups there were to choose from at that time.
  let groupIds = null;
  if (Array.isArray(saved?.groupIds)) {
    groupIds = saved.groupIds.map(String);
  } else if (typeof saved?.groupId === 'string' && saved.groupId !== '') {
    groupIds = [saved.groupId];
  }
  return {
    period: knownPeriod ? saved.period : 'week',
    groupIds,
    knownGroupIds: saved?.knownGroupIds ?? null,
  };
}

export default function MyEventsPage() {
  const [filters, setFilters] = useState(loadFilters);
  const [groups, setGroups] = useState(null);
  const [events, setEvents] = useState(null);
  const [error, setError] = useState('');
  const returnCount = useReturnCount();

  // Keep only IDs of groups the user is still in; null means all groups. A
  // group joined after the choice was made is shown until the user hides it.
  const allGroupIds = groups ? groups.map((g) => String(g.id)) : [];
  const selectedGroupIds =
    filters.groupIds === null
      ? allGroupIds
      : allGroupIds.filter(
          (id) =>
            filters.groupIds.includes(id) ||
            (filters.knownGroupIds && !filters.knownGroupIds.includes(id))
        );

  useEffect(() => {
    let cancelled = false;
    listGroupsRequest()
      .then((data) => {
        if (!cancelled) {
          setGroups(data);
          setError('');
        }
      })
      .catch((err) => !cancelled && setError(err.message));
    return () => {
      cancelled = true;
    };
  }, [returnCount]);

  // Runs again after every load of the groups, so also when the user returns.
  useEffect(() => {
    if (!groups?.length) {
      return undefined;
    }
    let cancelled = false;
    listEventsRequest({ period: filters.period })
      .then((data) => {
        if (!cancelled) {
          setEvents(data);
          setError('');
        }
      })
      .catch((err) => !cancelled && setError(err.message));
    return () => {
      cancelled = true;
    };
  }, [groups, filters.period]);

  function updateFilters(change) {
    const next = { ...filters, ...change };
    if ('groupIds' in change) {
      next.knownGroupIds = allGroupIds;
    }
    if ('period' in change) {
      setEvents(null);
    }
    setFilters(next);
    localStorage.setItem(FILTERS_KEY, JSON.stringify(next));
  }

  function handleToggleGroup(id) {
    const current = new Set(selectedGroupIds);
    if (current.has(id)) {
      current.delete(id);
    } else {
      current.add(id);
    }
    const nextIds = allGroupIds.filter((gid) => current.has(gid));
    updateFilters({
      groupIds: nextIds.length === allGroupIds.length ? null : nextIds,
    });
  }

  const visibleEvents =
    events &&
    events.filter((ev) => selectedGroupIds.includes(String(ev.group_id)));

  return (
    <main className="events-page">
      <AppHeader
        title="My Events"
        actions={
          groups?.some((g) => g.role === 'ORGANIZER') && (
            <Link to="/events/new" className="btn-primary">
              <PlusIcon />
              New event
            </Link>
          )
        }
      />

      {/* A failed refresh does not matter while there are events to show. */}
      {error && events === null && (
        <p className="form-error" role="alert">
          {error}
        </p>
      )}

      {groups?.length === 0 && (
        <section className="card empty-state">
          <p>You are not in any group yet, so there are no events to show.</p>
          <Link to="/groups#join-group" className="btn-primary">
            Join a group
          </Link>
          <Link to="/groups#create-group" className="text-link">
            or create one
          </Link>
        </section>
      )}

      {groups?.length > 0 && (
        <>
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
            <GroupFilterMenu
              groups={groups}
              selectedIds={selectedGroupIds}
              onToggle={handleToggleGroup}
              onSelectAll={() => updateFilters({ groupIds: null })}
              onClearAll={() => updateFilters({ groupIds: [] })}
            />
          </div>

          <div role="status">
            {events === null && !error && (
              <p className="events-empty">Loading…</p>
            )}
            {events !== null && selectedGroupIds.length === 0 && (
              <div className="card empty-state empty-centered">
                <p className="empty-title">No groups selected</p>
                <p>Choose at least one group above to see its events.</p>
              </div>
            )}
            {visibleEvents?.length === 0 && selectedGroupIds.length > 0 && (
              <div className="card empty-state empty-centered">
                <p className="empty-title">No upcoming events</p>
                <p>Nothing is planned in this period. Try a longer period.</p>
              </div>
            )}
          </div>
          {visibleEvents &&
            visibleEvents.length > 0 &&
            groupByDay(visibleEvents).map((section, index, sections) => {
              const prev = sections[index - 1];
              const currentWeek = startOfWeek(section.day);
              const prevWeek = prev ? startOfWeek(prev.day) : null;
              const isNewWeek = Boolean(
                prevWeek && currentWeek.getTime() !== prevWeek.getTime()
              );
              const weekTitle = getWeekLabel(currentWeek);
              return (
                <div key={section.day.getTime()}>
                  {isNewWeek && (
                    <div className="week-divider">
                      <span>{weekTitle}</span>
                    </div>
                  )}
                  <section aria-label={section.label}>
                    <h2 className="day-title">
                      {section.label}
                      <span className="day-count" aria-hidden="true">
                        {section.events.length}
                      </span>
                    </h2>
                    <ul className="event-list">
                      {section.events.map((event) => (
                        <EventCard
                          key={event.id}
                          event={event}
                          day={section.day}
                        />
                      ))}
                    </ul>
                  </section>
                </div>
              );
            })}
        </>
      )}
    </main>
  );
}

function GroupFilterMenu({
  groups,
  selectedIds,
  onToggle,
  onSelectAll,
  onClearAll,
}) {
  const [open, setOpen] = useState(false);
  const containerRef = useRef(null);
  const triggerRef = useRef(null);

  useEffect(() => {
    if (!open) {
      return undefined;
    }
    function handlePointerDown(event) {
      if (!containerRef.current?.contains(event.target)) {
        setOpen(false);
      }
    }
    function handleKeyDown(event) {
      if (event.key === 'Escape') {
        setOpen(false);
        triggerRef.current.focus();
      }
    }
    document.addEventListener('mousedown', handlePointerDown);
    document.addEventListener('keydown', handleKeyDown);
    return () => {
      document.removeEventListener('mousedown', handlePointerDown);
      document.removeEventListener('keydown', handleKeyDown);
    };
  }, [open]);

  function handleBlur(event) {
    const next = event.relatedTarget;
    if (next && !containerRef.current.contains(next)) {
      setOpen(false);
    }
  }

  let summary = 'All groups';
  if (selectedIds.length === 0) {
    summary = 'No groups';
  } else if (selectedIds.length === 1) {
    const chosen = groups.find((g) => String(g.id) === selectedIds[0]);
    summary = chosen?.name ?? '1 group';
  } else if (selectedIds.length < groups.length) {
    summary = `${selectedIds.length} of ${groups.length} groups`;
  }

  return (
    <div className="field group-filter" ref={containerRef} onBlur={handleBlur}>
      <span id="group-filter-label">Groups</span>
      <button
        ref={triggerRef}
        type="button"
        className="group-filter-trigger"
        aria-labelledby="group-filter-label group-filter-summary"
        aria-expanded={open}
        onClick={() => setOpen((v) => !v)}
      >
        <span id="group-filter-summary" className="group-filter-summary">
          {summary}
        </span>
        <ChevronDownIcon size={18} />
      </button>

      {open && (
        <div
          className="group-filter-panel"
          role="group"
          aria-label="Filter by group"
        >
          <div className="group-filter-actions">
            <ActionButton
              type="button"
              className="group-filter-link"
              onClick={onSelectAll}
              inactive={selectedIds.length === groups.length}
            >
              Select all
            </ActionButton>
            <ActionButton
              type="button"
              className="group-filter-link"
              onClick={onClearAll}
              inactive={selectedIds.length === 0}
            >
              Clear
            </ActionButton>
          </div>
          <ul className="group-filter-list">
            {groups.map((group) => {
              const id = String(group.id);
              const checked = selectedIds.includes(id);
              return (
                <li key={group.id}>
                  <label className="checkbox-field group-filter-option">
                    <input
                      type="checkbox"
                      checked={checked}
                      onChange={() => onToggle(id)}
                    />
                    <span>{group.name}</span>
                  </label>
                </li>
              );
            })}
          </ul>
        </div>
      )}
    </div>
  );
}

function EventCard({ event, day }) {
  const canceled = event.status === 'CANCELED';
  const status = event.status.toLowerCase();
  const change = event.latest_change;
  const oldValues = change?.old_values ?? {};

  const timeChanged = Boolean(oldValues.start_at || oldValues.end_at);
  const oldTimeRange = timeChanged
    ? formatTimeRange(
        oldValues.start_at ?? event.start_at,
        oldValues.end_at ?? event.end_at,
        day
      )
    : null;
  const currentTimeRange = formatTimeRange(event.start_at, event.end_at, day);
  const oldLocation = oldValues.location ?? null;

  return (
    <li
      className={`card event-card event-${status}${canceled ? ' event-canceled' : ''}`}
    >
      <div className="event-top">
        <Link to={`/events/${event.id}`} className="event-title-link">
          <strong className="event-title">{event.title}</strong>
        </Link>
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
          {oldLocation ? (
            <span className="changed-value">
              <del className="old-value">{oldLocation}</del>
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
      {change?.reason && (
        <p className="change-reason">
          “{change.reason}”
          {change.changed_by && <span> — {change.changed_by}</span>}
        </p>
      )}
      <div className="event-card-actions">
        <Link to={`/events/${event.id}`} className="event-edit">
          {change ? 'Details & history' : 'Details'}
        </Link>
        {event.can_edit && (
          <Link to={`/events/${event.id}/edit`} className="event-edit">
            <PencilIcon size={16} />
            Edit or cancel
          </Link>
        )}
        <AddToCalendarButton eventId={event.id} className="event-edit" />
      </div>
    </li>
  );
}
