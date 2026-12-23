import { expect, test } from '@playwright/test';
import { fillLogin, logIn, newAccount, signUp } from './helpers';

test('a new user signs up, logs out and logs in again', async ({ page }) => {
  const account = newAccount('Ayşe Yılmaz');
  await page.goto('/');
  await page.getByRole('link', { name: 'Sign up' }).click();
  await page.getByLabel('Name').fill(account.name);
  await page.getByLabel('Email').fill(account.email);
  await page.getByLabel('Password', { exact: true }).fill(account.password);
  await page.getByRole('button', { name: 'Sign up' }).click();

  await expect(page.getByRole('heading', { name: 'My Events' })).toBeVisible();
  await expect(page.getByRole('link', { name: 'Join a group' })).toBeVisible();

  await page.getByRole('link', { name: account.name }).click();
  await page.getByRole('button', { name: 'Log out' }).click();
  await page.goto('/events');
  await expect(page.getByRole('heading', { name: 'Log in' })).toBeVisible();

  await fillLogin(page, account);
  await expect(page.getByRole('heading', { name: 'My Events' })).toBeVisible();
});

test('logging out in one tab also ends the other tab', async ({
  context,
  page,
  request,
}) => {
  const account = await signUp(request, 'Ayşe');
  await logIn(page, account);
  const otherTab = await context.newPage();
  await otherTab.goto('/events');
  await expect(
    otherTab.getByRole('heading', { name: 'My Events' })
  ).toBeVisible();

  await page.getByRole('link', { name: account.name }).click();
  await page.getByRole('button', { name: 'Log out' }).click();
  await otherTab.getByRole('link', { name: 'Groups', exact: true }).click();
  await expect(otherTab.getByRole('heading', { name: 'Log in' })).toBeVisible();
});

test('a wrong password does not log in', async ({ page, request }) => {
  const account = await signUp(request, 'Ayşe');
  await page.goto('/login');
  await fillLogin(page, { ...account, password: 'wrong-password1' });

  await expect(page.getByRole('alert')).toHaveText('Wrong email or password');
  await page.goto('/events');
  await expect(page.getByRole('heading', { name: 'Log in' })).toBeVisible();
});

test('SMS alerts need a real phone number', async ({ page, request }) => {
  const account = await signUp(request, 'Ayşe');
  await logIn(page, account);
  await page.getByRole('link', { name: account.name }).click();
  await page.getByRole('switch', { name: 'SMS alerts' }).click();
  const save = page.getByRole('button', { name: 'Save number' });

  await page.getByLabel('Phone number').fill('not a phone');
  await save.click();
  await expect(page.getByRole('alert')).toContainText('valid phone number');

  await page.getByLabel('Phone number').fill('0555 000 00 01');
  await save.click();
  await expect(page.getByText('SMS alerts saved.')).toBeVisible();
  await page.reload();
  await expect(page.getByText('+905550000001')).toBeVisible();
});

test('a deleted account can no longer log in', async ({ page, request }) => {
  const account = await signUp(request, 'Ayşe');
  await logIn(page, account);
  await page.getByRole('link', { name: account.name }).click();
  await page.getByRole('button', { name: 'Delete my account' }).click();
  await page.getByRole('button', { name: 'Yes, delete my account' }).click();
  await expect(page.getByRole('link', { name: 'Sign up' })).toBeVisible();

  await page.goto('/login');
  await fillLogin(page, account);
  await expect(page.getByRole('alert')).toHaveText('Wrong email or password');
});

for (const [problem, answer] of [
  ['the server has an error', (route) => route.fulfill({ status: 500 })],
  ['there is no connection', (route) => route.abort()],
]) {
  test(`you stay logged in when ${problem}`, async ({ page, request }) => {
    await logIn(page, await signUp(request, 'Ayşe'));
    await page.route('**/api/auth/me', answer);
    await page.reload();
    await expect(
      page.getByRole('heading', { name: "Can't connect" })
    ).toBeVisible();

    await page.unroute('**/api/auth/me');
    await page.getByRole('button', { name: 'Try again' }).click();
    await expect(
      page.getByRole('heading', { name: 'My Events' })
    ).toBeVisible();
  });
}
