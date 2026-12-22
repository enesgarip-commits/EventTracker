import { useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import {
  createGroupRequest,
  leaveGroupRequest,
  listGroupMembersRequest,
  listGroupsRequest,
  regeneratePasscodeRequest,
  setGroupMutedRequest,
  setMemberRoleRequest,
} from '../api/client';
import AppHeader from '../components/AppHeader';
import CopyField from '../components/CopyField';
import {
  BellIcon,
  BellOffIcon,
  PlusIcon,
  RefreshIcon,
} from '../components/Icons';
import { useAuth } from '../context/AuthContext';
import { inviteLink } from '../utils/inviteLink';

export default function GroupsPage() {
  const { user } = useAuth();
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

  function handleGroupUpdated(updated) {
    setGroups((current) =>
      current.map((g) => (g.id === updated.id ? updated : g))
    );
    if (created?.id === updated.id) {
      setCreated(updated);
    }
  }

  function handleGroupLeft(groupId) {
    setGroups((current) => current.filter((g) => g.id !== groupId));
    if (created?.id === groupId) {
      setCreated(null);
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
            <GroupCard
              key={group.id}
              group={group}
              currentUserId={user?.id}
              onUpdated={handleGroupUpdated}
              onLeft={handleGroupLeft}
            />
          ))}
        </ul>
      </section>
    </main>
  );
}

function GroupCard({ group, currentUserId, onUpdated, onLeft }) {
  const [error, setError] = useState('');
  const [notice, setNotice] = useState('');
  const [muting, setMuting] = useState(false);
  const [confirmLeave, setConfirmLeave] = useState(false);
  const [leaving, setLeaving] = useState(false);
  const [confirmRegen, setConfirmRegen] = useState(false);
  const [regenerating, setRegenerating] = useState(false);

  const [members, setMembers] = useState(null);
  const [loadingMembers, setLoadingMembers] = useState(false);
  const [updatingMemberId, setUpdatingMemberId] = useState(null);

  const isOrganizer = group.role === 'ORGANIZER';

  async function handleToggleMute() {
    setError('');
    setNotice('');
    setMuting(true);
    try {
      const updated = await setGroupMutedRequest(group.id, !group.muted);
      onUpdated(updated);
      setNotice(
        updated.muted
          ? 'Alerts muted for this group. Events still appear in My Events.'
          : 'Alerts unmuted for this group.'
      );
    } catch (err) {
      setError(err.message || 'Unable to update alert settings.');
    } finally {
      setMuting(false);
    }
  }

  async function handleLeave() {
    setError('');
    setNotice('');
    setLeaving(true);
    try {
      await leaveGroupRequest(group.id);
      onLeft(group.id);
    } catch (err) {
      setError(err.message || 'Unable to leave the group.');
      setLeaving(false);
      setConfirmLeave(false);
    }
  }

  async function handleRegeneratePasscode() {
    setError('');
    setNotice('');
    setRegenerating(true);
    try {
      const updated = await regeneratePasscodeRequest(group.id);
      onUpdated(updated);
      setConfirmRegen(false);
      setNotice(
        'Passcode and invite link regenerated. The old ones no longer work.'
      );
    } catch (err) {
      setError(err.message || 'Unable to regenerate passcode.');
    } finally {
      setRegenerating(false);
    }
  }

  async function handleMembersToggle(event) {
    if (!event.currentTarget.open || members !== null || loadingMembers) {
      return;
    }
    setError('');
    setLoadingMembers(true);
    try {
      setMembers(await listGroupMembersRequest(group.id));
    } catch (err) {
      setError(err.message || 'Unable to load group members.');
    } finally {
      setLoadingMembers(false);
    }
  }

  async function handleSetRole(member, nextRole) {
    setError('');
    setNotice('');
    setUpdatingMemberId(member.user_id);
    try {
      const updatedMember = await setMemberRoleRequest(
        group.id,
        member.user_id,
        nextRole
      );
      setMembers((current) =>
        current.map((m) =>
          m.user_id === updatedMember.user_id ? updatedMember : m
        )
      );
      // If the organizer demoted themselves, update the card's own role.
      if (updatedMember.user_id === currentUserId) {
        onUpdated({
          ...group,
          role: updatedMember.role,
          passcode: updatedMember.role === 'ORGANIZER' ? group.passcode : null,
          invite_token:
            updatedMember.role === 'ORGANIZER' ? group.invite_token : null,
        });
      }
      setNotice(
        updatedMember.role === 'ORGANIZER'
          ? `${updatedMember.name} is now an organizer.`
          : `${updatedMember.name} is now a member.`
      );
    } catch (err) {
      setError(err.message || 'Unable to update member role.');
    } finally {
      setUpdatingMemberId(null);
    }
  }

  return (
    <li className="card">
      <div className="group-row">
        <strong>{group.name}</strong>
        <div className="badge-row">
          {group.muted && (
            <span className="role-badge role-muted">
              <BellOffIcon size={13} />
              Muted
            </span>
          )}
          <span className={`role-badge role-${group.role.toLowerCase()}`}>
            {isOrganizer ? 'Organizer' : 'Member'}
          </span>
        </div>
      </div>

      {error && (
        <p className="form-error group-feedback" role="alert">
          {error}
        </p>
      )}
      {notice && (
        <p className="form-success group-feedback" role="status">
          {notice}
        </p>
      )}

      <div className="group-actions">
        {isOrganizer && (
          <Link to={`/events/new?group=${group.id}`} className="btn-secondary">
            <PlusIcon size={16} />
            New event
          </Link>
        )}
        <button
          type="button"
          className="btn-secondary"
          disabled={muting}
          onClick={handleToggleMute}
        >
          {group.muted ? <BellIcon size={16} /> : <BellOffIcon size={16} />}
          {muting ? 'Saving…' : group.muted ? 'Unmute alerts' : 'Mute alerts'}
        </button>
        {!confirmLeave && (
          <button
            type="button"
            className="btn-danger-outline"
            onClick={() => {
              setError('');
              setConfirmLeave(true);
            }}
          >
            Leave group
          </button>
        )}
      </div>

      {confirmLeave && (
        <div className="inline-confirm" role="region" aria-label="Leave group">
          <p>
            Leave <strong>{group.name}</strong>? Its events will disappear from
            My Events and you will stop receiving alerts.
          </p>
          <div className="form-actions">
            <button
              type="button"
              className="btn-danger"
              disabled={leaving}
              onClick={handleLeave}
            >
              {leaving ? 'Leaving…' : 'Yes, leave group'}
            </button>
            <button
              type="button"
              className="btn-secondary"
              disabled={leaving}
              onClick={() => setConfirmLeave(false)}
            >
              Cancel
            </button>
          </div>
        </div>
      )}

      {group.passcode && (
        <details className="group-codes">
          <summary>Passcode and invite link</summary>
          <CopyField label="Passcode" value={group.passcode} />
          <CopyField
            label="Invite link"
            value={inviteLink(group.invite_token)}
          />
          <div className="regen-section">
            {!confirmRegen ? (
              <button
                type="button"
                className="btn-secondary"
                onClick={() => setConfirmRegen(true)}
              >
                <RefreshIcon size={16} />
                Regenerate passcode
              </button>
            ) : (
              <div className="inline-confirm">
                <p>
                  Generate a new passcode and invite link? The old ones will
                  stop working immediately; existing members stay in the group.
                </p>
                <div className="form-actions">
                  <button
                    type="button"
                    className="btn-primary"
                    disabled={regenerating}
                    onClick={handleRegeneratePasscode}
                  >
                    {regenerating ? 'Regenerating…' : 'Yes, regenerate'}
                  </button>
                  <button
                    type="button"
                    className="btn-secondary"
                    disabled={regenerating}
                    onClick={() => setConfirmRegen(false)}
                  >
                    Cancel
                  </button>
                </div>
              </div>
            )}
          </div>
        </details>
      )}

      {isOrganizer && (
        <details className="group-codes" onToggle={handleMembersToggle}>
          <summary>Members and organizers</summary>
          {loadingMembers && <p className="events-empty">Loading members…</p>}
          {members && (
            <ul className="member-list">
              {members.map((member) => {
                const memberIsOrganizer = member.role === 'ORGANIZER';
                const busy = updatingMemberId === member.user_id;
                return (
                  <li key={member.user_id} className="member-row">
                    <div className="member-info">
                      <span>
                        <strong>{member.name}</strong>
                        {member.user_id === currentUserId && ' (you)'}
                      </span>
                      <span
                        className={`role-badge role-${member.role.toLowerCase()}`}
                      >
                        {memberIsOrganizer ? 'Organizer' : 'Member'}
                      </span>
                    </div>
                    <button
                      type="button"
                      className="btn-secondary btn-compact"
                      disabled={busy}
                      onClick={() =>
                        handleSetRole(
                          member,
                          memberIsOrganizer ? 'MEMBER' : 'ORGANIZER'
                        )
                      }
                    >
                      {busy
                        ? 'Saving…'
                        : memberIsOrganizer
                          ? 'Remove organizer'
                          : 'Make organizer'}
                    </button>
                  </li>
                );
              })}
            </ul>
          )}
        </details>
      )}
    </li>
  );
}
