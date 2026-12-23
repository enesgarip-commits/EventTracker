// The event form works in local date and time fields; the API takes UTC
// instants. These helpers convert between the two and work out what an edit
// changes (FR-13, FR-14).

export const STATUS_LABELS = {
  ON_TIME: 'On time',
  DELAYED: 'Delayed',
  MOVED: 'Moved',
  CANCELED: 'Canceled',
};

function pad(n) {
  return String(n).padStart(2, '0');
}

export function emptyFields() {
  return {
    title: '',
    location: '',
    description: '',
    date: '',
    startTime: '',
    endTime: '',
    endsNextDay: false,
  };
}

function dateText(day) {
  return `${day.getFullYear()}-${pad(day.getMonth() + 1)}-${pad(day.getDate())}`;
}

export function fieldsFromEvent(event) {
  const start = new Date(event.start_at);
  const end = new Date(event.end_at);
  const date = dateText(start);
  return {
    title: event.title,
    location: event.location,
    description: event.description ?? '',
    date,
    startTime: `${pad(start.getHours())}:${pad(start.getMinutes())}`,
    endTime: `${pad(end.getHours())}:${pad(end.getMinutes())}`,
    endsNextDay: dateText(end) > date,
  };
}

// "" when the times are fine, otherwise the message to show under them.
export function timeError(fields) {
  if (!fields.date || !fields.startTime || !fields.endTime) {
    return '';
  }
  if (fields.endsNextDay) {
    return '';
  }
  return fields.endTime <= fields.startTime
    ? 'The end time must be after the start time.'
    : '';
}

function toInstant(date, time, days = 0) {
  const instant = new Date(`${date}T${time}`);
  instant.setDate(instant.getDate() + days);
  return instant.toISOString();
}

export function detailsFrom(fields) {
  return {
    title: fields.title.trim(),
    location: fields.location.trim(),
    description: fields.description.trim() || null,
  };
}

// The full event, for creating one.
export function eventFromFields(fields) {
  return {
    ...detailsFrom(fields),
    start_at: toInstant(fields.date, fields.startTime),
    end_at: toInstant(fields.date, fields.endTime, fields.endsNextDay ? 1 : 0),
  };
}

// Only what differs from `event`. Times are compared only when the user
// touched them, so an event that runs past midnight keeps its end date.
export function changesFrom(event, fields, timesTouched) {
  const next = eventFromFields(fields);
  const changes = {};
  for (const name of ['title', 'location', 'description']) {
    if (next[name] !== (event[name] ?? null)) {
      changes[name] = next[name];
    }
  }
  if (timesTouched) {
    for (const name of ['start_at', 'end_at']) {
      if (new Date(next[name]).getTime() !== new Date(event[name]).getTime()) {
        changes[name] = next[name];
      }
    }
  }
  return changes;
}

// The same rule as the backend: a new place suggests Moved, a new time
// suggests Delayed, anything else keeps the current status.
export function suggestedStatus(event, changes) {
  if ('location' in changes) {
    return 'MOVED';
  }
  if ('start_at' in changes || 'end_at' in changes) {
    return 'DELAYED';
  }
  return event.status;
}

// FR-17: a weekly event repeats up to and including `until`, at most 16 times.
export const MAX_WEEKLY = 16;

export function weeklyCount(date, until) {
  if (!date || !until) {
    return 0;
  }
  const days = (new Date(until) - new Date(date)) / 86_400_000;
  return days < 0 ? 0 : Math.floor(days / 7) + 1;
}

// "" when the repeat settings are fine, otherwise the message to show.
export function repeatError(fields, repeat) {
  if (!repeat.weekly || !fields.date) {
    return '';
  }
  if (!repeat.until) {
    return 'Choose the date of the last event.';
  }
  if (repeat.until < fields.date) {
    return 'The last event cannot be before the first one.';
  }
  if (weeklyCount(fields.date, repeat.until) > MAX_WEEKLY) {
    return `A weekly event can repeat at most ${MAX_WEEKLY} times.`;
  }
  return '';
}

export function lastWeeklyDate(date) {
  const last = new Date(date);
  last.setUTCDate(last.getUTCDate() + 7 * (MAX_WEEKLY - 1));
  return last.toISOString().slice(0, 10);
}
