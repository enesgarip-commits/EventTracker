import { useState } from 'react';
import { downloadEventIcsRequest } from '../api/client';
import { CalendarIcon } from './Icons';

// FR-21: downloads the event's .ics file. Goes inside .event-card-actions.
export default function AddToCalendarButton({ eventId, className }) {
  const [error, setError] = useState('');

  async function handleClick() {
    setError('');
    try {
      await downloadEventIcsRequest(eventId);
    } catch (err) {
      setError(err.message);
    }
  }

  return (
    <>
      <button type="button" className={className} onClick={handleClick}>
        <CalendarIcon size={16} />
        Add to calendar
      </button>
      {error && (
        <p className="form-error" role="alert">
          {error}
        </p>
      )}
    </>
  );
}
