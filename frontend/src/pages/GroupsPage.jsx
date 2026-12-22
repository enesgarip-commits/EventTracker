import { useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import { createGroupRequest, listGroupsRequest } from '../api/client';
import AppHeader from '../components/AppHeader';
import CopyField from '../components/CopyField';
import { inviteLink } from '../utils/inviteLink';

export default function GroupsPage() {
  const [groups, setGroups] = useState([]);
  const [loading, setLoading] = useState(true);
  const [loadError, setLoadError] = useState('');

  const [name, setName] = useState('');
  const [createError, setCreateError] = useState('');
  const [submitting, setSubmitting] = useState(false);
  const [created, setCreated] = useState(null);

  useEffect(() => {
    let cancelled = false;
    listGroupsRequest()
      .then((data) => {
        if (!cancelled) {
          setGroups(data);
        }
      })
      .catch((err) => {
        if (!cancelled) {
          setLoadError(err.message || 'Unable to load your groups.');
        }
      })
      .finally(() => {
        if (!cancelled) {
          setLoading(false);
        }
      });
    return () => {
      cancelled = true;
    };
  }, []);

  async function handleCreate(event) {
    event.preventDefault();
    setCreateError('');
    setSubmitting(true);
    try {
      const group = await createGroupRequest(name.trim());
      setGroups((current) => [...current, group]);
      setCreated(group);
      setName('');
    } catch (err) {
      setCreateError(err.message || 'Unable to create the group.');
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <main className="events-page">
      <AppHeader title="Groups" />

      <section className="card" aria-labelledby="create-heading">
        <h2 id="create-heading" className="card-title">
          Create a group
        </h2>
        {createError && (
          <p className="form-error" role="alert">
            {createError}
          </p>
        )}
        <form onSubmit={handleCreate} className="inline-form">
          <label className="field inline-field">
            <span>Group name</span>
            <input
              required
              maxLength={100}
              value={name}
              onChange={(e) => setName(e.target.value)}
              placeholder="e.g. Chess Club"
            />
          </label>
          <button type="submit" className="btn-primary" disabled={submitting}>
            {submitting ? 'Creating…' : 'Create'}
          </button>
        </form>

        {created && (
          <div className="form-success" role="status">
            <p>
              <strong>{created.name}</strong> is ready. Share the passcode or
              the invite link with your members.
            </p>
            <CopyField label="Passcode" value={created.passcode} />
            <CopyField
              label="Invite link"
              value={inviteLink(created.invite_token)}
            />
          </div>
        )}
      </section>

      <section aria-labelledby="mine-heading">
        <h2 id="mine-heading" className="section-title">
          My groups
        </h2>
        {loading && <p className="events-empty">Loading…</p>}
        {loadError && (
          <p className="form-error" role="alert">
            {loadError}
          </p>
        )}
        {!loading && !loadError && groups.length === 0 && (
          <p className="events-empty">
            You are not in any group yet. Create one above or{' '}
            <Link to="/join">join with a passcode</Link>.
          </p>
        )}
        <ul className="group-list">
          {groups.map((group) => (
            <li key={group.id} className="card">
              <div className="group-row">
                <strong>{group.name}</strong>
                <span className={`role-badge role-${group.role.toLowerCase()}`}>
                  {group.role === 'ORGANIZER' ? 'Organizer' : 'Member'}
                </span>
              </div>
              {group.passcode && (
                <details className="group-codes">
                  <summary>Passcode and invite link</summary>
                  <CopyField label="Passcode" value={group.passcode} />
                  <CopyField
                    label="Invite link"
                    value={inviteLink(group.invite_token)}
                  />
                </details>
              )}
            </li>
          ))}
        </ul>
      </section>
    </main>
  );
}
