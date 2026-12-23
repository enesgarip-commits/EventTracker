import AppHeader from '../components/AppHeader';
import StatusBadge from '../components/StatusBadge';
import { useAuth } from '../context/AuthContext';
import { MAX_WEEKLY } from '../utils/eventForm';

const STATUSES = [
  ['ON_TIME', 'The event goes ahead as planned. New events start as On Time.'],
  ['DELAYED', 'The date or time changed.'],
  ['MOVED', 'The place changed.'],
  ['CANCELED', 'The event will not happen.'],
];

// Open to everyone, also without an account.
export default function HelpPage() {
  const { loading } = useAuth();
  if (loading) {
    return null;
  }

  return (
    <main className="events-page">
      <AppHeader title="Help" />

      <section className="card help-section">
        <h2 className="card-title">Join a group</h2>
        <ul>
          <li>
            <strong>With a passcode:</strong> open Groups, type the 6-character
            passcode under “Join a group” and press Join. The group&apos;s
            organizer can give you the passcode.
          </li>
          <li>
            <strong>With an invite link:</strong> open the link. If you are not
            logged in, log in or sign up first. You then join the group
            automatically.
          </li>
        </ul>
      </section>

      <section className="card help-section">
        <h2 className="card-title">Create a group and its events</h2>
        <ul>
          <li>
            Open Groups, type a name under “Create a group” and press Create.
            You are now the group&apos;s organizer.
          </li>
          <li>
            Share the passcode or the invite link with your members. Only
            organizers can see them.
          </li>
          <li>
            Press “New event” to add an event. Only organizers can do this.
            “Repeat weekly” adds the event every week, up to {MAX_WEEKLY} times.
          </li>
          <li>
            Under “Members and organizers” you can make another member an
            organizer too.
          </li>
        </ul>
      </section>

      <section className="card help-section">
        <h2 className="card-title">Change or cancel an event</h2>
        <ul>
          <li>
            Organizers press “Edit or cancel” on the event. This works until the
            event is canceled or over.
          </li>
          <li>
            For a weekly event, choose “This event only” or “This and all future
            events”.
          </li>
          <li>
            A canceled event cannot be changed again. It stays in My Events,
            marked as Canceled, until its end time.
          </li>
          <li>
            Members see the old and the new time or place on the event. “Details
            &amp; history” shows every change.
          </li>
        </ul>
      </section>

      <section className="card help-section">
        <h2 className="card-title">What the statuses mean</h2>
        <ul className="help-statuses">
          {STATUSES.map(([status, meaning]) => (
            <li key={status}>
              <StatusBadge status={status} />
              <span>{meaning}</span>
            </li>
          ))}
        </ul>
        <p>
          The app suggests Delayed or Moved when an organizer changes an event.
          The organizer can choose another status.
        </p>
      </section>

      <section className="card help-section">
        <h2 className="card-title">Add events to your calendar</h2>
        <ul>
          <li>
            <strong>One event:</strong> press “Add to calendar” on the event and
            open the downloaded file with your calendar app.
          </li>
          <li>
            <strong>All events of a group:</strong> open Groups and press “Add
            to calendar” on the group. This downloads its upcoming events and
            turns on calendar sync: you then get an email with a calendar file
            for every new event. Press “Calendar sync on” to stop these emails.
          </li>
          <li>
            Your calendar does not update by itself. After a change, open the
            file in the alert email or press “Add to calendar” on the event
            again.
          </li>
        </ul>
      </section>

      <section className="card help-section">
        <h2 className="card-title">Who gets alerts, and when</h2>
        <ul>
          <li>
            When an event is canceled, or its time, place or status changes,
            every member of the group gets an email. Members who muted the group
            do not.
          </li>
          <li>
            Changing several events of a weekly series at once sends one email.
          </li>
          <li>
            There is no alert when only the title or the description changes.
            For new events, you only get an email if you turned on calendar sync
            for the group.
          </li>
          <li>
            No email? Look in your spam or junk folder and mark the alert as not
            spam, so the next ones reach your inbox.
          </li>
        </ul>
      </section>

      <section className="card help-section">
        <h2 className="card-title">Mute a group</h2>
        <p>
          Open Groups and press “Alerts on” next to the group. It changes to
          “Muted” and you get no more alerts from that group. Its events stay in
          My Events. Press “Muted” to turn the alerts back on.
        </p>
      </section>

      <section className="card help-section">
        <h2 className="card-title">SMS alerts</h2>
        <p>
          You can also get a text message when an event that starts within 24
          hours changes or is canceled. SMS alerts are off unless you turn them
          on. Open your account page by pressing your name at the top, turn on
          “SMS alerts” and save your phone number. Other users never see your
          number, and it is deleted when you turn SMS alerts off.
        </p>
      </section>
    </main>
  );
}
