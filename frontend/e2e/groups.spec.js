import { expect, test } from '@playwright/test';
import {
  createEvent,
  createGroup,
  eventCard,
  fillLogin,
  joinGroup,
  logIn,
  signUp,
} from './helpers';

test('a student joins with the passcode the organizer sees', async ({
  browser,
  page,
  request,
}) => {
  await logIn(page, await signUp(request, 'Organizer'));
  await page.getByRole('link', { name: 'Groups', exact: true }).click();
  await page.getByLabel('Group name').fill('Chess Club');
  await page.getByRole('button', { name: 'Create', exact: true }).click();
  const created = page.getByRole('region', { name: 'Create a group' });
  await expect(created).toContainText('Chess Club is ready');
  const passcode = await created.getByText(/^[A-Z0-9]{6}$/).textContent();

  const studentPage = await (await browser.newContext()).newPage();
  await logIn(studentPage, await signUp(request, 'Student'));
  await studentPage.getByRole('link', { name: 'Join a group' }).click();
  await studentPage.getByLabel('Passcode').fill(passcode.toLowerCase());
  await studentPage.getByRole('button', { name: 'Join', exact: true }).click();

  await expect(
    studentPage.getByRole('region', { name: 'Join a group' })
  ).toContainText('You joined Chess Club.');
});

test('an organizer sees who joined and is asked before stepping down', async ({
  page,
  request,
}) => {
  const organizer = await signUp(request, 'Olivia Organizer');
  const group = await createGroup(request, organizer, 'Chess Club');
  await logIn(page, organizer);
  await page.getByRole('link', { name: 'Groups', exact: true }).click();
  const members = page.getByText('Members and organizers');
  await members.click();
  await expect(page.getByText('Olivia Organizer (you)')).toBeVisible();

  await joinGroup(request, await signUp(request, 'Sam Student'), group);
  await members.click();
  await members.click();
  await expect(page.getByText('Sam Student')).toBeVisible();
  await page.getByRole('button', { name: 'Make organizer' }).click();
  await expect(
    page.getByText('Sam Student is now an organizer.')
  ).toBeVisible();

  const own = page.getByRole('listitem').filter({ hasText: '(you)' }).last();
  await own.getByRole('button', { name: 'Remove organizer' }).click();
  await expect(page.getByText('Stop being an organizer?')).toBeFocused();
  await own.getByRole('button', { name: 'Cancel' }).click();
  await own.getByRole('button', { name: 'Remove organizer' }).click();
  await own.getByRole('button', { name: 'Yes, step down' }).click();
  await expect(
    page.getByText('Olivia Organizer is now a member.')
  ).toBeVisible();
  await expect(members).toBeHidden();
});

test('a wrong passcode shows an error', async ({ page, request }) => {
  await logIn(page, await signUp(request, 'Student'));
  await page.getByRole('link', { name: 'Join a group' }).click();
  await page.getByLabel('Passcode').fill('WRONG1');
  await page.getByRole('button', { name: 'Join', exact: true }).click();

  await expect(page.getByRole('alert')).toContainText('Passcode not found');
});

test('the group filter does not hide a group joined later', async ({
  page,
  request,
}) => {
  const organizer = await signUp(request, 'Organizer');
  const student = await signUp(request, 'Student');
  const join = async (name) => {
    const group = await createGroup(request, organizer, name);
    await createEvent(request, organizer, group, { title: `${name} meeting` });
    await joinGroup(request, student, group);
  };
  await join('Chess Club');
  await join('Book Club');
  await logIn(page, student);
  await page.locator('[aria-labelledby^="group-filter-label"]').click();
  await page.getByRole('checkbox', { name: 'Book Club' }).uncheck();
  await expect(eventCard(page, 'Book Club meeting')).toBeHidden();

  await join('Film Club');
  await page.reload();

  await expect(eventCard(page, 'Film Club meeting')).toBeVisible();
  await expect(eventCard(page, 'Chess Club meeting')).toBeVisible();
  await expect(eventCard(page, 'Book Club meeting')).toBeHidden();
});

test('an invite link still works after logging in first', async ({
  page,
  request,
}) => {
  const organizer = await signUp(request, 'Organizer');
  const group = await createGroup(request, organizer, 'Chess Club');
  await createEvent(request, organizer, group);
  const student = await signUp(request, 'Student');

  await page.goto(`/invite/${group.invite_token}`);
  await fillLogin(page, student);
  await expect(
    page.getByText('You are now a member of Chess Club')
  ).toBeVisible();

  await page.getByRole('link', { name: 'My Events' }).click();
  await expect(eventCard(page, 'Chess practice')).toBeVisible();
});
