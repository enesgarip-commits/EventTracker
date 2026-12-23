import { useEffect, useRef, useState } from 'react';
import { Link, useLocation } from 'react-router-dom';
import {
  createGroupRequest,
  downloadGroupIcsRequest,
  joinGroupRequest,
  leaveGroupRequest,
  listGroupMembersRequest,
  listGroupsRequest,
  regeneratePasscodeRequest,
  setGroupCalendarSyncRequest,
  setGroupMutedRequest,
  setMemberRoleRequest,
} from '../api/client';
import ActionButton from '../components/ActionButton';
import AppHeader from '../components/AppHeader';
import CopyField from '../components/CopyField';
import {
  BellIcon,
  BellOffIcon,
  CalendarIcon,
  ChevronDownIcon,
  PlusIcon,
  RefreshIcon,
} from '../components/Icons';
import StatusMessage from '../components/StatusMessage';
import { useAuth } from '../context/AuthContext';
import { inviteLink } from '../utils/inviteLink';
import { usePanelFocus } from '../utils/usePanelFocus';

const PASSCODE_LENGTH = 6;

export default function GroupsPage() {
  const { user } = useAuth();
  const location = useLocation();
  const [groups, setGroups] = useState([]);
  const [loading, setLoading] = useState(true);
  const [loadError, setLoadError] = useState('');

  const [passcode, setPasscode] = useState('');
  const [joinError, setJoinError] = useState('');
  const [joining, setJoining] = useState(false);
  const [joined, setJoined] = useState(null);

  const [name, setName] = useState('');
  const [createError, setCreateError] = useState('');
  const [submitting, setSubmitting] = useState(false);
  const [created, setCreated] = useState(null);
  const groupsHeading = useRef(null);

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

  useEffect(() => {
    if (!loading && location.hash) {
      const target = document.getElementById(location.hash.slice(1));
      const lessMotion = window.matchMedia('(prefers-reduced-motion: reduce)');
      target?.focus({ preventScroll: true });
      target?.scrollIntoView({
        behavior: lessMotion.matches ? 'auto' : 'smooth',
        block: 'start',
      });
    }
  }, [loading, location.hash]);

  async function handleJoin(event) {
    event.preventDefault();
    setJoinError('');
    setJoined(null);
    setJoining(true);
    try {
      const group = await joinGroupRequest({ passcode: passcode.trim() });
      setGroups((current) =>
        current.some((g) => g.id === group.id)
          ? current.map((g) => (g.id === group.id ? group : g))
          : [...current, group]
      );
      setJoined(group);
      setPasscode('');
    } catch (err) {
      setJoinError(err.message || 'Unable to join the group.');
    } finally {
      setJoining(false);
    }
  }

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
    groupsHeading.current.focus();
    if (created?.id === groupId) {
      setCreated(null);
    }
  }

  return (
    <main className="events-page">
      <AppHeader title="Groups" />

      <section aria-labelledby="mine-heading">
        <h2
          id="mine-heading"
          ref={groupsHeading}
          tabIndex={-1}
          className="card-title"
        >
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
            You are not in any group yet. Join with a passcode or create one
            below.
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

      <section
        id="join-group"
        tabIndex={-1}
        className="card action-card section-card"
        aria-labelledby="join-heading"
      >
        <form onSubmit={handleJoin} className="action-card-row">
          <h2 id="join-heading" className="action-card-title">
            Join a group
          </h2>
          <input
            required
            aria-label="Passcode"
            minLength={PASSCODE_LENGTH}
            maxLength={PASSCODE_LENGTH}
            autoComplete="off"
            autoCapitalize="characters"
            spellCheck={false}
            className="action-input passcode-input"
            value={passcode}
            onChange={(e) => setPasscode(e.target.value.toUpperCase())}
            placeholder="Passcode (e.g. ABC123)"
          />
          <ActionButton
            type="submit"
            className="btn-primary"
            inactive={joining}
          >
            {joining ? 'Joining…' : 'Join'}
          </ActionButton>
        </form>
        <p className="action-card-hint">
          Ask the group's organizer for the 6-character passcode.
        </p>
        {joinError && (
          <p className="form-error action-card-feedback" role="alert">
            {joinError}
          </p>
        )}
        <StatusMessage className="form-success action-card-feedback">
          {joined && (
            <>
              You joined <strong>{joined.name}</strong>.
            </>
          )}
        </StatusMessage>
      </section>

      <section
        id="create-group"
        tabIndex={-1}
        className="card action-card"
        aria-labelledby="create-heading"
      >
        <form onSubmit={handleCreate} className="action-card-row">
          <h2 id="create-heading" className="action-card-title">
            Create a group
          </h2>
          <input
            required
            aria-label="Group name"
            maxLength={100}
            className="action-input"
            value={name}
            onChange={(e) => setName(e.target.value)}
            placeholder="Group name (e.g. Chess Club)"
          />
          <ActionButton
            type="submit"
            className="btn-primary"
            inactive={submitting}
          >
            {submitting ? 'Creating…' : 'Create'}
          </ActionButton>
        </form>
        {createError && (
          <p className="form-error action-card-feedback" role="alert">
            {createError}
          </p>
        )}
        <div className={created ? 'form-success action-card-feedback' : ''}>
          <StatusMessage className="">
            {created && (
              <>
                <strong>{created.name}</strong> is ready. Share the passcode or
                the invite link with your members.
              </>
            )}
          </StatusMessage>
          {created && (
            <>
              <CopyField label="Passcode" value={created.passcode} />
              <CopyField
                label="Invite link"
                value={inviteLink(created.invite_token)}
              />
            </>
          )}
        </div>
      </section>
    </main>
  );
}

function GroupCard({ group, currentUserId, onUpdated, onLeft }) {
  const [error, setError] = useState('');
  const [notice, setNotice] = useState('');
  const [muting, setMuting] = useState(false);
  const [syncingCalendar, setSyncingCalendar] = useState(false);
  const [downloadingIcs, setDownloadingIcs] = useState(false);
  const [confirmLeave, setConfirmLeave] = useState(false);
  const [leaving, setLeaving] = useState(false);
  const leavePanel = usePanelFocus(confirmLeave);
  const [confirmRegen, setConfirmRegen] = useState(false);
  const [regenerating, setRegenerating] = useState(false);
  const regenPanel = usePanelFocus(confirmRegen);

  const [members, setMembers] = useState(null);
  const [loadingMembers, setLoadingMembers] = useState(false);
  const [updatingMemberId, setUpdatingMemberId] = useState(null);
  const [confirmStepDown, setConfirmStepDown] = useState(false);
  const stepDownPanel = usePanelFocus(confirmStepDown);

  const nameRef = useRef(null);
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

  async function handleToggleCalendarSync() {
    setError('');
    setNotice('');
    setSyncingCalendar(true);
    const nextEnabled = !group.calendar_sync;
    try {
      const updated = await setGroupCalendarSyncRequest(group.id, nextEnabled);
      onUpdated(updated);
      if (nextEnabled) {
        await downloadGroupIcsRequest(group.id);
        setNotice(
          'Calendar sync enabled and upcoming events downloaded (.ics). New events in this group will also be emailed to you as .ics invites.'
        );
      } else {
        setNotice(
          'Calendar sync turned off. New events in this group will not be emailed as .ics invites.'
        );
      }
    } catch (err) {
      setError(err.message || 'Unable to update calendar sync.');
    } finally {
      setSyncingCalendar(false);
    }
  }

  async function handleDownloadGroupIcs() {
    setError('');
    setNotice('');
    setDownloadingIcs(true);
    try {
      await downloadGroupIcsRequest(group.id);
    } catch (err) {
      setError(err.message || 'Unable to download group calendar.');
    } finally {
      setDownloadingIcs(false);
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
    if (!event.currentTarget.open || loadingMembers) {
      return;
    }
    setError('');
    setMembers(null);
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
        current?.map((m) =>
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
        // The member list, with the pressed button, is gone now.
        nameRef.current.focus();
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
      if (member.user_id === currentUserId) {
        setConfirmStepDown(false);
      }
    }
  }

  return (
    <li className="card">
      <div className="group-row">
        <strong ref={nameRef} tabIndex={-1} className="group-name">
          {group.name}
        </strong>
        <span
          className={`role-badge group-role role-${group.role.toLowerCase()}`}
        >
          {isOrganizer ? 'Organizer' : 'Member'}
        </span>
        <ActionButton
          type="button"
          className={`mute-toggle${group.muted ? ' mute-toggle-muted' : ''}`}
          title={
            group.muted ? 'Click to unmute alerts' : 'Click to mute alerts'
          }
          inactive={muting}
          onClick={handleToggleMute}
        >
          {group.muted ? <BellOffIcon size={15} /> : <BellIcon size={15} />}
          <span>
            {muting ? 'Saving…' : group.muted ? 'Muted' : 'Alerts on'}
          </span>
        </ActionButton>
      </div>

      {isOrganizer && (
        <div className="group-actions">
          <Link to={`/events/new?group=${group.id}`} className="btn-secondary">
            <PlusIcon size={16} />
            New event
          </Link>
        </div>
      )}

      {group.passcode && (
        <details className="group-codes">
          <summary>
            <span>Passcode and invite link</span>
            <ChevronDownIcon size={18} />
          </summary>
          <CopyField label="Passcode" value={group.passcode} />
          <CopyField
            label="Invite link"
            value={inviteLink(group.invite_token)}
          />
          <div className="regen-section">
            {!confirmRegen ? (
              <button
                ref={regenPanel.buttonRef}
                type="button"
                className="btn-secondary"
                onClick={() => setConfirmRegen(true)}
              >
                <RefreshIcon size={16} />
                Regenerate passcode
              </button>
            ) : (
              <div className="inline-confirm">
                <p ref={regenPanel.panelRef} tabIndex={-1}>
                  Generate a new passcode and invite link? The old ones will
                  stop working immediately; existing members stay in the group.
                </p>
                <div className="form-actions">
                  <ActionButton
                    type="button"
                    className="btn-primary"
                    inactive={regenerating}
                    onClick={handleRegeneratePasscode}
                  >
                    {regenerating ? 'Regenerating…' : 'Yes, regenerate'}
                  </ActionButton>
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
          <summary>
            <span>Members and organizers</span>
            <ChevronDownIcon size={18} />
          </summary>
          {loadingMembers && <p className="events-empty">Loading members…</p>}
          {members && (
            <ul className="member-list">
              {[...members]
                .sort((a, b) => {
                  const roleDiff =
                    (b.role === 'ORGANIZER') - (a.role === 'ORGANIZER');
                  if (roleDiff !== 0) {
                    return roleDiff;
                  }
                  const selfDiff =
                    (b.user_id === currentUserId) -
                    (a.user_id === currentUserId);
                  if (selfDiff !== 0) {
                    return selfDiff;
                  }
                  return a.name.localeCompare(b.name);
                })
                .map((member) => {
                  const memberIsOrganizer = member.role === 'ORGANIZER';
                  const busy = updatingMemberId === member.user_id;
                  const steppingDown =
                    memberIsOrganizer && member.user_id === currentUserId;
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
                      {steppingDown && confirmStepDown ? (
                        <div className="inline-confirm">
                          <p ref={stepDownPanel.panelRef} tabIndex={-1}>
                            Stop being an organizer? You can no longer change
                            events here, and only another organizer can make you
                            one again.
                          </p>
                          <div className="form-actions">
                            <ActionButton
                              type="button"
                              className="btn-danger"
                              inactive={busy}
                              onClick={() => handleSetRole(member, 'MEMBER')}
                            >
                              {busy ? 'Saving…' : 'Yes, step down'}
                            </ActionButton>
                            <button
                              type="button"
                              className="btn-secondary"
                              disabled={busy}
                              onClick={() => setConfirmStepDown(false)}
                            >
                              Cancel
                            </button>
                          </div>
                        </div>
                      ) : (
                        <button
                          ref={steppingDown ? stepDownPanel.buttonRef : null}
                          type="button"
                          className={`${memberIsOrganizer ? 'btn-danger-muted' : 'btn-secondary'} btn-compact`}
                          aria-disabled={busy}
                          onClick={() => {
                            if (busy) {
                              return;
                            }
                            if (steppingDown) {
                              setConfirmStepDown(true);
                            } else {
                              handleSetRole(
                                member,
                                memberIsOrganizer ? 'MEMBER' : 'ORGANIZER'
                              );
                            }
                          }}
                        >
                          {busy
                            ? 'Saving…'
                            : memberIsOrganizer
                              ? 'Remove organizer'
                              : 'Make organizer'}
                        </button>
                      )}
                    </li>
                  );
                })}
            </ul>
          )}
        </details>
      )}

      <div className="group-footer">
        {!confirmLeave ? (
          <>
            <div className="group-footer-calendar">
              <ActionButton
                type="button"
                className={`btn-secondary btn-compact${group.calendar_sync ? ' calendar-sync-active' : ''}`}
                title={
                  group.calendar_sync
                    ? 'Click to turn off calendar sync for new events'
                    : 'Download upcoming events (.ics) and receive new events by email'
                }
                inactive={syncingCalendar}
                onClick={handleToggleCalendarSync}
              >
                <CalendarIcon size={15} />
                {syncingCalendar
                  ? 'Saving…'
                  : group.calendar_sync
                    ? 'Calendar sync on'
                    : 'Add to calendar'}
              </ActionButton>
              {group.calendar_sync && (
                <ActionButton
                  type="button"
                  className="btn-secondary btn-compact"
                  inactive={downloadingIcs}
                  onClick={handleDownloadGroupIcs}
                >
                  {downloadingIcs ? 'Downloading…' : 'Download .ics'}
                </ActionButton>
              )}
            </div>
            <button
              ref={leavePanel.buttonRef}
              type="button"
              className="btn-danger-outline btn-compact"
              onClick={() => {
                setError('');
                setConfirmLeave(true);
              }}
            >
              Leave group
            </button>
          </>
        ) : (
          <div
            className="inline-confirm group-leave-confirm"
            role="region"
            aria-label="Leave group"
          >
            <p ref={leavePanel.panelRef} tabIndex={-1}>
              Leave <strong>{group.name}</strong>? Its events will disappear
              from My Events and you will stop receiving alerts. If you are its
              last member, the group and all its events are deleted.
            </p>
            <div className="form-actions">
              <ActionButton
                type="button"
                className="btn-danger"
                inactive={leaving}
                onClick={handleLeave}
              >
                {leaving ? 'Leaving…' : 'Yes, leave group'}
              </ActionButton>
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
      </div>

      {error && (
        <p className="form-error group-feedback" role="alert">
          {error}
        </p>
      )}
      <StatusMessage className="form-success group-feedback">
        {notice}
      </StatusMessage>
    </li>
  );
}
