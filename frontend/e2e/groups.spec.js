import { expect, test } from '@playwright/test';
import {
  createEvent,
  createGroup,
  eventCard,
  fillLogin,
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
  const created = page.getByRole('status');
  await expect(created).toContainText('Chess Club is ready');
  const passcode = await created.getByText(/^[A-Z0-9]{6}$/).textContent();

  const studentPage = await (await browser.newContext()).newPage();
  await logIn(studentPage, await signUp(request, 'Student'));
  await studentPage.getByRole('link', { name: 'Join a group' }).click();
  await studentPage.getByLabel('Passcode').fill(passcode.toLowerCase());
  await studentPage.getByRole('button', { name: 'Join', exact: true }).click();

  await expect(studentPage.getByRole('status')).toHaveText(
    'You joined Chess Club.'
  );
});

test('a wrong passcode shows an error', async ({ page, request }) => {
  await logIn(page, await signUp(request, 'Student'));
  await page.getByRole('link', { name: 'Join a group' }).click();
  await page.getByLabel('Passcode').fill('WRONG1');
  await page.getByRole('button', { name: 'Join', exact: true }).click();

  await expect(page.getByRole('alert')).toContainText('Passcode not found');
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
  await expect(page.getByRole('status')).toContainText(
    'You are now a member of Chess Club'
  );

  await page.getByRole('link', { name: 'My Events' }).click();
  await expect(eventCard(page, 'Chess practice')).toBeVisible();
});
