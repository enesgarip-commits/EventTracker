import { randomUUID } from 'node:crypto';
import { expect } from '@playwright/test';

const PASSWORD = 'secret123';

// Accounts, groups and events that a test only needs as a starting point are
// created through the API. What the test is about happens in the browser.
async function post(request, path, data, token) {
  const response = await request.post(`/api${path}`, {
    data,
    headers: token ? { Authorization: `Bearer ${token}` } : {},
  });
  expect(response.ok(), `POST ${path}: ${await response.text()}`).toBe(true);
  return response.json();
}

// Every test makes its own accounts, so tests can run at the same time.
export function newAccount(name) {
  return { name, email: `${randomUUID()}@uni.edu`, password: PASSWORD };
}

export async function signUp(request, name) {
  const account = newAccount(name);
  const { access_token: token } = await post(request, '/auth/signup', account);
  return { ...account, token };
}

export function createGroup(request, organizer, name) {
  return post(request, '/groups', { name }, organizer.token);
}

export function joinGroup(request, member, group) {
  const { passcode } = group;
  return post(request, '/groups/join', { passcode }, member.token);
}

export function createEvent(request, organizer, group, event = {}) {
  return post(
    request,
    `/groups/${group.id}/events`,
    {
      title: 'Chess practice',
      location: 'Room 204',
      start_at: `${dateIn(2)}T18:00:00+03:00`,
      end_at: `${dateIn(2)}T20:00:00+03:00`,
      ...event,
    },
    organizer.token
  );
}

// A day from now as YYYY-MM-DD in Turkey, the time zone of the tests.
export function dateIn(days) {
  const day = new Date(Date.now() + days * 24 * 60 * 60 * 1000);
  return day.toLocaleDateString('sv-SE', { timeZone: 'Europe/Istanbul' });
}

export async function fillLogin(page, { email, password }) {
  await page.getByLabel('Email').fill(email);
  await page.getByLabel('Password', { exact: true }).fill(password);
  await page.getByRole('button', { name: 'Log in' }).click();
}

export async function logIn(page, account) {
  await page.goto('/login');
  await fillLogin(page, account);
  await expect(page.getByRole('heading', { name: 'My Events' })).toBeVisible();
}

// The event's cards in My Events.
export function eventCard(page, title) {
  return page.getByRole('listitem').filter({
    has: page.getByRole('link', { name: title }),
  });
}
