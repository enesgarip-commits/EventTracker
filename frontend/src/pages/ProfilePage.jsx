import { useEffect, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import {
  deleteAccountRequest,
  getMeRequest,
  updateProfileRequest,
} from '../api/client';
import ActionButton from '../components/ActionButton';
import AppHeader from '../components/AppHeader';
import StatusMessage from '../components/StatusMessage';
import { useAuth } from '../context/AuthContext';
import { usePanelFocus } from '../utils/usePanelFocus';

// US-02, FR-3, FR-4, NFR-4: edit name, SMS opt-in/out, and account deletion.
export default function ProfilePage() {
  const { user, setUser, logout } = useAuth();
  const navigate = useNavigate();

  const [loading, setLoading] = useState(true);
  const [loadError, setLoadError] = useState('');

  // Name form state
  const [name, setName] = useState(user?.name ?? '');
  const [nameError, setNameError] = useState('');
  const [nameNotice, setNameNotice] = useState('');
  const [savingName, setSavingName] = useState(false);

  // SMS opt-in state
  const [smsOn, setSmsOn] = useState(Boolean(user?.sms_opt_in));
  const [phone, setPhone] = useState(user?.phone ?? '');
  const [editingPhone, setEditingPhone] = useState(false);
  const phonePanel = usePanelFocus(editingPhone);
  const [smsError, setSmsError] = useState('');
  const [smsNotice, setSmsNotice] = useState('');
  const [savingSms, setSavingSms] = useState(false);

  // Delete account state
  const [confirmDelete, setConfirmDelete] = useState(false);
  const deletePanel = usePanelFocus(confirmDelete);
  const [deleteError, setDeleteError] = useState('');
  const [deleting, setDeleting] = useState(false);

  useEffect(() => {
    let cancelled = false;
    getMeRequest()
      .then((me) => {
        if (!cancelled) {
          setUser(me);
          setName(me.name);
          setSmsOn(Boolean(me.sms_opt_in));
          setPhone(me.phone ?? '');
          setEditingPhone(false);
        }
      })
      .catch((err) => {
        if (!cancelled) {
          setLoadError(err.message || 'Unable to load your profile.');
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
  }, [setUser]);

  async function handleSaveName(event) {
    event.preventDefault();
    setNameError('');
    setNameNotice('');
    const trimmed = name.trim();
    if (!trimmed) {
      setNameError('Name cannot be empty.');
      return;
    }
    setSavingName(true);
    try {
      const updated = await updateProfileRequest({ name: trimmed });
      setUser(updated);
      setName(updated.name);
      setNameNotice('Name updated.');
    } catch (err) {
      setNameError(err.message || 'Unable to update your name.');
    } finally {
      setSavingName(false);
    }
  }

  async function handleToggleSms() {
    setSmsError('');
    setSmsNotice('');

    if (smsOn) {
      // Turning SMS off immediately removes the stored phone number (FR-3).
      setSmsOn(false);
      setPhone('');
      setEditingPhone(false);
      if (user?.sms_opt_in) {
        setSavingSms(true);
        try {
          const updated = await updateProfileRequest({ sms_opt_in: false });
          setUser(updated);
          setSmsOn(false);
          setSmsNotice(
            'SMS alerts turned off and your phone number was removed.'
          );
        } catch (err) {
          setSmsOn(true);
          setPhone(user?.phone ?? '');
          setSmsError(err.message || 'Unable to turn off SMS alerts.');
        } finally {
          setSavingSms(false);
        }
      }
    } else {
      setSmsOn(true);
      setEditingPhone(true);
    }
  }

  async function handleSaveSms(event) {
    event.preventDefault();
    setSmsError('');
    setSmsNotice('');
    const trimmedPhone = phone.trim();
    if (!trimmedPhone) {
      setSmsError('Enter a phone number to turn SMS alerts on.');
      return;
    }
    setSavingSms(true);
    try {
      const updated = await updateProfileRequest({
        sms_opt_in: true,
        phone: trimmedPhone,
      });
      setUser(updated);
      setSmsOn(Boolean(updated.sms_opt_in));
      setPhone(updated.phone ?? trimmedPhone);
      setEditingPhone(false);
      setSmsNotice('SMS alerts saved.');
    } catch (err) {
      setSmsError(err.message || 'Unable to save SMS settings.');
    } finally {
      setSavingSms(false);
    }
  }

  async function handleDeleteAccount() {
    setDeleteError('');
    setDeleting(true);
    try {
      await deleteAccountRequest();
      logout();
      navigate('/', { replace: true });
    } catch (err) {
      setDeleteError(err.message || 'Unable to delete your account.');
      setDeleting(false);
    }
  }

  return (
    <main className="events-page">
      <AppHeader
        title="Account"
        actions={
          <button type="button" className="btn-secondary" onClick={logout}>
            Log out
          </button>
        }
      />

      {loading && <p className="events-empty">Loading…</p>}
      {loadError && (
        <p className="form-error" role="alert">
          {loadError}
        </p>
      )}

      {!loading && !loadError && (
        <>
          <section className="card" aria-labelledby="account-heading">
            <h2 id="account-heading" className="card-title">
              Account
            </h2>
            <p className="profile-email">
              Signed in as <strong>{user?.email}</strong>
            </p>
            {nameError && (
              <p className="form-error" role="alert">
                {nameError}
              </p>
            )}
            <StatusMessage>{nameNotice}</StatusMessage>
            <form onSubmit={handleSaveName} className="inline-form">
              <label className="field inline-field">
                <span>Name</span>
                <input
                  type="text"
                  required
                  maxLength={100}
                  autoComplete="name"
                  value={name}
                  onChange={(e) => setName(e.target.value)}
                />
              </label>
              <ActionButton
                type="submit"
                className="btn-primary"
                inactive={savingName || name.trim() === (user?.name ?? '')}
              >
                {savingName ? 'Saving…' : 'Save name'}
              </ActionButton>
            </form>
          </section>

          <section className="card" aria-labelledby="sms-heading">
            <div className="switch-row">
              <div>
                <h2 id="sms-heading" className="card-title switch-title">
                  SMS alerts
                </h2>
                <p className="events-empty switch-desc">
                  Receive a text message when an event starting within 24 hours
                  changes or is canceled.
                </p>
              </div>
              <ActionButton
                type="button"
                role="switch"
                aria-checked={smsOn}
                aria-labelledby="sms-heading"
                className={`switch-control${smsOn ? ' switch-on' : ''}`}
                inactive={savingSms}
                onClick={handleToggleSms}
              >
                <span className="switch-thumb" aria-hidden="true" />
              </ActionButton>
            </div>

            {smsError && (
              <p className="form-error group-feedback" role="alert">
                {smsError}
              </p>
            )}
            <StatusMessage className="form-success group-feedback">
              {smsNotice}
            </StatusMessage>

            {smsOn && user?.phone && !editingPhone && (
              <div className="saved-phone-row">
                <div>
                  <span className="saved-phone-label">Phone number</span>
                  <strong className="saved-phone-value">{user.phone}</strong>
                </div>
                <button
                  ref={phonePanel.buttonRef}
                  type="button"
                  className="btn-secondary"
                  onClick={() => {
                    setSmsError('');
                    setSmsNotice('');
                    setPhone(user.phone);
                    setEditingPhone(true);
                  }}
                >
                  Change number
                </button>
              </div>
            )}

            {smsOn && (!user?.phone || editingPhone) && (
              <form
                onSubmit={handleSaveSms}
                className="inline-form sms-phone-form"
              >
                <label className="field inline-field">
                  <span>Phone number</span>
                  <input
                    ref={phonePanel.panelRef}
                    type="tel"
                    required
                    maxLength={30}
                    autoComplete="tel"
                    value={phone}
                    onChange={(e) => setPhone(e.target.value)}
                    placeholder="+90 555 123 4567"
                  />
                </label>
                <ActionButton
                  type="submit"
                  className="btn-primary"
                  inactive={savingSms}
                >
                  {savingSms ? 'Saving…' : 'Save number'}
                </ActionButton>
                {user?.phone && (
                  <button
                    type="button"
                    className="btn-secondary"
                    disabled={savingSms}
                    onClick={() => {
                      setSmsError('');
                      setPhone(user.phone);
                      setEditingPhone(false);
                    }}
                  >
                    Cancel
                  </button>
                )}
              </form>
            )}

            <p className="profile-privacy">
              Your phone number is never shown to other users and is only stored
              while SMS alerts are on.
            </p>
          </section>

          <section
            className="card danger-zone"
            aria-labelledby="delete-heading"
          >
            <h2 id="delete-heading" className="card-title">
              Delete account
            </h2>
            <p className="events-empty">
              Permanently delete your account, personal data, and group
              memberships. Groups where you are the only member are deleted with
              all their events. This cannot be undone.
            </p>
            {deleteError && (
              <p className="form-error" role="alert">
                {deleteError}
              </p>
            )}
            {!confirmDelete ? (
              <button
                ref={deletePanel.buttonRef}
                type="button"
                className="btn-danger-outline"
                onClick={() => {
                  setDeleteError('');
                  setConfirmDelete(true);
                }}
              >
                Delete my account
              </button>
            ) : (
              <div className="inline-confirm">
                <p ref={deletePanel.panelRef} tabIndex={-1}>
                  Are you sure you want to permanently delete{' '}
                  <strong>{user?.email}</strong>?
                </p>
                <div className="form-actions">
                  <ActionButton
                    type="button"
                    className="btn-danger"
                    inactive={deleting}
                    onClick={handleDeleteAccount}
                  >
                    {deleting ? 'Deleting…' : 'Yes, delete my account'}
                  </ActionButton>
                  <button
                    type="button"
                    className="btn-secondary"
                    disabled={deleting}
                    onClick={() => setConfirmDelete(false)}
                  >
                    Cancel
                  </button>
                </div>
              </div>
            )}
          </section>
        </>
      )}
    </main>
  );
}
