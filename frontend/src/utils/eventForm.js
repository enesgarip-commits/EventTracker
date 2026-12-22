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
  };
}

export function fieldsFromEvent(event) {
  const start = new Date(event.start_at);
  const end = new Date(event.end_at);
  const date = `${start.getFullYear()}-${pad(start.getMonth() + 1)}-${pad(start.getDate())}`;
  return {
    title: event.title,
    location: event.location,
    description: event.description ?? '',
    date,
    startTime: `${pad(start.getHours())}:${pad(start.getMinutes())}`,
    endTime: `${pad(end.getHours())}:${pad(end.getMinutes())}`,
  };
}

// "" when the times are fine, otherwise the message to show under them.
export function timeError(fields) {
  if (!fields.date || !fields.startTime || !fields.endTime) {
    return '';
  }
  return fields.endTime <= fields.startTime
    ? 'The end time must be after the start time.'
    : '';
}

function toInstant(date, time) {
  return new Date(`${date}T${time}`).toISOString();
}

// The full event, for creating one.
export function eventFromFields(fields) {
  return {
    title: fields.title.trim(),
    location: fields.location.trim(),
    description: fields.description.trim() || null,
    start_at: toInstant(fields.date, fields.startTime),
    end_at: toInstant(fields.date, fields.endTime),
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
