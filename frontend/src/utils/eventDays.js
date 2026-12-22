// Turns the API's event list (already sorted by start time) into day sections
// for My Events (FR-18), in the phone's local time zone. Dates are written in
// English to match the rest of the app.

const LOCALE = 'en-GB';

function startOfDay(date) {
  return new Date(date.getFullYear(), date.getMonth(), date.getDate());
}

function dayLabel(day, today) {
  const days = Math.round((day - today) / 86_400_000);
  if (days === 0) {
    return 'Today';
  }
  if (days === 1) {
    return 'Tomorrow';
  }
  return day.toLocaleDateString(LOCALE, {
    weekday: 'long',
    day: 'numeric',
    month: 'long',
  });
}

// An event that started on an earlier day and is still going on is listed
// under Today.
export function groupByDay(events, now = new Date()) {
  const today = startOfDay(now);
  const sections = [];
  for (const event of events) {
    const start = startOfDay(new Date(event.start_at));
    const day = start < today ? today : start;
    const last = sections[sections.length - 1];
    if (last && last.day.getTime() === day.getTime()) {
      last.events.push(event);
    } else {
      sections.push({ day, label: dayLabel(day, today), events: [event] });
    }
  }
  return sections;
}

// Backend change-history timestamps are stored as naive UTC ISO strings;
// append Z when no timezone is present so browsers convert to local time.
export function parseUtcDate(value) {
  if (value instanceof Date) {
    return value;
  }
  if (typeof value === 'string' && !/[zZ]|[+-]\d{2}:\d{2}$/.test(value)) {
    return new Date(`${value}Z`);
  }
  return new Date(value);
}

// A time on the section's own day shows as "14:45"; any other gets its date
// too, e.g. "21 Dec 12:45".
function formatMoment(date, day) {
  const time = date.toLocaleTimeString(LOCALE, {
    hour: '2-digit',
    minute: '2-digit',
  });
  if (day && startOfDay(date).getTime() === day.getTime()) {
    return time;
  }
  const dateText = date.toLocaleDateString(LOCALE, {
    day: 'numeric',
    month: 'short',
  });
  return `${dateText} ${time}`;
}

export function formatTimeRange(startAt, endAt, day) {
  return `${formatMoment(parseUtcDate(startAt), day)} – ${formatMoment(parseUtcDate(endAt), day)}`;
}

export function formatDateTime(value) {
  const date = parseUtcDate(value);
  return date.toLocaleString(LOCALE, {
    day: 'numeric',
    month: 'short',
    hour: '2-digit',
    minute: '2-digit',
  });
}
