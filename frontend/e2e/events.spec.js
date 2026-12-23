import { readFile } from 'node:fs/promises';
import { expect, test as base } from '@playwright/test';
import {
  createEvent,
  createGroup,
  dateIn,
  eventCard,
  joinGroup,
  logIn,
  signUp,
} from './helpers';

// A group with one organizer and one student, each logged in on a page of
// their own.
const test = base.extend({
  club: async ({ request }, use) => {
    const organizer = await signUp(request, 'Olivia Organizer');
    const student = await signUp(request, 'Sam Student');
    const group = await createGroup(request, organizer, 'Chess Club');
    await joinGroup(request, student, group);
    await use({
      organizer,
      student,
      addEvent: (event) => createEvent(request, organizer, group, event),
    });
  },
  organizerPage: async ({ page, club }, use) => {
    await logIn(page, club.organizer);
    await use(page);
  },
  studentPage: async ({ browser, club }, use) => {
    const context = await browser.newContext();
    const page = await context.newPage();
    await logIn(page, club.student);
    await use(page);
    await context.close();
  },
});

// After "Create event" the organizer sees the new event's own page.
async function openMyEvents(page) {
  await expect(
    page.getByRole('heading', { name: 'Event details' })
  ).toBeVisible();
  await page.getByRole('link', { name: 'My Events', exact: true }).click();
}

test('a new event appears in the student list', async ({
  organizerPage,
  studentPage,
}) => {
  await organizerPage.getByRole('link', { name: 'New event' }).click();
  await organizerPage.getByLabel('Title').fill('Spring tournament');
  await organizerPage.getByLabel('Date').fill(dateIn(2));
  await organizerPage.getByLabel('Starts').fill('14:00');
  await organizerPage.getByLabel('Ends').fill('18:00');
  await organizerPage.getByLabel('Location').fill('Library, Hall B');
  await organizerPage.getByRole('button', { name: 'Create event' }).click();
  await openMyEvents(organizerPage);
  await expect(eventCard(organizerPage, 'Spring tournament')).toBeVisible();

  await studentPage.reload();
  const card = eventCard(studentPage, 'Spring tournament');
  await expect(card).toContainText('14:00 – 18:00');
  await expect(card).toContainText('Library, Hall B');
  await expect(card).toContainText('Chess Club');
  await expect(card).toContainText('On Time');
});

test('an event can end after midnight', async ({ organizerPage }) => {
  await organizerPage.getByRole('link', { name: 'New event' }).click();
  await organizerPage.getByLabel('Title').fill('Movie night');
  await organizerPage.getByLabel('Date').fill(dateIn(2));
  await organizerPage.getByLabel('Starts').fill('21:00');
  await organizerPage.getByLabel('Ends', { exact: true }).fill('00:30');
  await organizerPage.getByLabel('Location').fill('Hall A');
  const create = organizerPage.getByRole('button', { name: 'Create event' });
  await expect(create).toBeDisabled();
  await organizerPage.getByLabel('Ends the next day').check();
  await create.click();
  await openMyEvents(organizerPage);

  const card = eventCard(organizerPage, 'Movie night');
  await expect(card).toContainText(/21:00 – .+ 00:30/);

  // Changing only the start keeps the end after midnight.
  await card.getByRole('link', { name: 'Edit or cancel' }).click();
  await expect(organizerPage.getByLabel('Ends the next day')).toBeChecked();
  await organizerPage.getByLabel('Starts').fill('22:00');
  await organizerPage.getByRole('button', { name: 'Save changes' }).click();
  await expect(card).toContainText(/22:00 – .+ 00:30/);
});

test('a student sees what changed and why', async ({
  club,
  organizerPage,
  studentPage,
}) => {
  await club.addEvent();
  await organizerPage.reload();
  await eventCard(organizerPage, 'Chess practice')
    .getByRole('link', { name: 'Edit or cancel' })
    .click();
  await organizerPage.getByLabel('Location').fill('Room 101');
  await organizerPage
    .getByLabel('Reason for the change')
    .fill('The projector is broken');
  await expect(
    organizerPage.getByText('Saving will notify 2 members.')
  ).toBeVisible();
  await organizerPage.getByRole('button', { name: 'Save changes' }).click();
  await expect(eventCard(organizerPage, 'Chess practice')).toContainText(
    'Moved'
  );

  await studentPage.reload();
  const card = eventCard(studentPage, 'Chess practice');
  await expect(card).toContainText('Moved');
  await expect(card.getByRole('deletion')).toHaveText('Room 204');
  await expect(card).toContainText('Room 101');
  await expect(card).toContainText('The projector is broken');
  await expect(card).toContainText('Olivia Organizer');
});

test('a slow answer from the server does not erase typed changes', async ({
  club,
  organizerPage,
}) => {
  const event = await club.addEvent();
  // In development React loads the event twice. Hold back the first answer
  // until the organizer has typed something.
  let sendFirstAnswer;
  const typed = new Promise((resolve) => (sendFirstAnswer = resolve));
  let requests = 0;
  await organizerPage.route(`**/api/events/${event.id}`, async (route) => {
    requests += 1;
    if (requests === 1) {
      await typed;
    }
    await route.continue();
  });

  await organizerPage.goto(`/events/${event.id}/edit`);
  await organizerPage.getByLabel('Location').fill('Room 101');
  const firstAnswer = organizerPage.waitForResponse(
    `**/api/events/${event.id}`
  );
  sendFirstAnswer();
  await (await firstAnswer).finished();

  await expect(
    organizerPage.getByText('Saving will notify 2 members.')
  ).toBeVisible();
  await expect(organizerPage.getByLabel('Location')).toHaveValue('Room 101');
});

test('an event far in the future can be found', async ({ organizerPage }) => {
  await organizerPage.getByRole('link', { name: 'New event' }).click();
  await organizerPage.getByLabel('Title').fill('Graduation party');
  await organizerPage.getByLabel('Date').fill(dateIn(100));
  await organizerPage.getByLabel('Starts').fill('14:00');
  await organizerPage.getByLabel('Ends').fill('18:00');
  await organizerPage.getByLabel('Location').fill('Garden');
  await organizerPage.getByRole('button', { name: 'Create event' }).click();
  await expect(
    organizerPage.getByRole('heading', { name: 'Graduation party' })
  ).toBeVisible();

  await organizerPage
    .getByRole('link', { name: 'My Events', exact: true })
    .click();
  await organizerPage.getByLabel('Period').selectOption('All upcoming');
  await expect(eventCard(organizerPage, 'Graduation party')).toBeVisible();
});

test('a page shows changes when the student comes back to it', async ({
  club,
  studentPage,
}) => {
  await studentPage.getByLabel('Period').selectOption('2 weeks');
  await expect(studentPage.getByText('No upcoming events')).toBeVisible();
  await club.addEvent();
  await studentPage.evaluate(() => window.dispatchEvent(new Event('focus')));
  await expect(eventCard(studentPage, 'Chess practice')).toBeVisible();
});

test('a group joined elsewhere appears when the student comes back', async ({
  page,
  request,
}) => {
  const organizer = await signUp(request, 'Organizer');
  const student = await signUp(request, 'Student');
  const group = await createGroup(request, organizer, 'Book Club');
  await createEvent(request, organizer, group);
  await logIn(page, student);
  await expect(page.getByText('You are not in any group yet')).toBeVisible();

  await joinGroup(request, student, group);
  await page.evaluate(() => window.dispatchEvent(new Event('focus')));
  await expect(eventCard(page, 'Chess practice')).toBeVisible();

  // Coming back without a connection keeps the list and shows no error.
  await page.route('**/api/**', (route) => route.abort());
  const failed = page.waitForEvent('requestfailed');
  await page.evaluate(() => window.dispatchEvent(new Event('focus')));
  await failed;
  await expect(page.getByRole('alert')).toBeHidden();
  await expect(eventCard(page, 'Chess practice')).toBeVisible();
});

test('a wrong event link says that there is no such event', async ({
  studentPage,
}) => {
  await studentPage.goto('/events/abc');
  await expect(studentPage.getByRole('alert')).toHaveText('Event not found');
});

test('a canceled event stays in the list, crossed out', async ({
  club,
  organizerPage,
  studentPage,
}) => {
  await club.addEvent();
  await organizerPage.reload();
  await eventCard(organizerPage, 'Chess practice')
    .getByRole('link', { name: 'Edit or cancel' })
    .click();
  await organizerPage
    .getByRole('button', { name: 'Cancel this event' })
    .click();
  await organizerPage
    .getByRole('button', { name: 'Yes, cancel the event' })
    .click();
  await expect(eventCard(organizerPage, 'Chess practice')).toContainText(
    'Canceled'
  );

  await studentPage.reload();
  const card = eventCard(studentPage, 'Chess practice');
  await expect(card).toContainText('Canceled');
  await expect(card.getByText('Chess practice')).toHaveCSS(
    'text-decoration-line',
    'line-through'
  );
});

test('canceling one week leaves the other weeks alone', async ({
  organizerPage,
  studentPage,
}) => {
  await organizerPage.getByRole('link', { name: 'New event' }).click();
  await organizerPage.getByLabel('Title').fill('Weekly lecture');
  await organizerPage.getByLabel('Date').fill(dateIn(2));
  await organizerPage.getByLabel('Starts').fill('09:00');
  await organizerPage.getByLabel('Ends').fill('11:00');
  await organizerPage.getByLabel('Location').fill('Hall A');
  await organizerPage.getByLabel('Repeat weekly').check();
  await organizerPage.getByLabel('Last event on').fill(dateIn(16));
  await organizerPage.getByRole('button', { name: 'Create event' }).click();
  await openMyEvents(organizerPage);

  await eventCard(organizerPage, 'Weekly lecture')
    .getByRole('link', { name: 'Edit or cancel' })
    .click();
  await organizerPage
    .getByRole('button', { name: 'Cancel this event' })
    .click();
  await organizerPage
    .getByRole('button', { name: 'Yes, cancel the event' })
    .click();
  await expect(
    organizerPage.getByRole('heading', { name: 'My Events' })
  ).toBeVisible();

  await studentPage.getByLabel('Period').selectOption('1 month');
  const cards = eventCard(studentPage, 'Weekly lecture');
  await expect(cards).toHaveCount(3);
  await expect(cards.nth(0)).toContainText('Canceled');
  await expect(cards.nth(1)).toContainText('On Time');
  await expect(cards.nth(2)).toContainText('On Time');
});

test('one moved week can be copied to all later weeks', async ({
  club,
  organizerPage,
  studentPage,
}) => {
  await club.addEvent({
    title: 'Weekly lecture',
    repeat_weekly_until: dateIn(16),
  });
  await organizerPage.reload();
  const edit = async () => {
    await eventCard(organizerPage, 'Weekly lecture')
      .getByRole('link', { name: 'Edit or cancel' })
      .click();
  };
  const save = organizerPage.getByRole('button', { name: 'Save changes' });

  await edit();
  await organizerPage.getByLabel('Location').fill('Hall A');
  await save.click();
  await edit();
  await expect(save).toBeDisabled();
  await organizerPage.getByLabel('This and all future events').check();
  await save.click();
  await expect(
    organizerPage.getByRole('heading', { name: 'My Events' })
  ).toBeVisible();

  await studentPage.getByLabel('Period').selectOption('1 month');
  const cards = eventCard(studentPage, 'Weekly lecture');
  await expect(cards).toHaveCount(3);
  for (const card of await cards.all()) {
    await expect(card).toContainText('Room 204→Hall A');
  }
});

test('a student cannot change events', async ({ club, studentPage }) => {
  const event = await club.addEvent();
  await studentPage.reload();
  const card = eventCard(studentPage, 'Chess practice');
  await expect(card).toBeVisible();
  await expect(card.getByRole('link', { name: 'Edit or cancel' })).toBeHidden();
  await expect(
    studentPage.getByRole('link', { name: 'New event' })
  ).toBeHidden();

  await studentPage.goto(`/events/${event.id}/edit`);
  await expect(
    studentPage.getByText("Only the group's organizers can change an event")
  ).toBeVisible();
});

test('"Add to calendar" downloads the event', async ({ club, studentPage }) => {
  await club.addEvent();
  await studentPage.reload();
  const downloading = studentPage.waitForEvent('download');
  await eventCard(studentPage, 'Chess practice')
    .getByRole('button', { name: 'Add to calendar' })
    .click();
  const download = await downloading;

  expect(download.suggestedFilename()).toMatch(/\.ics$/);
  const calendar = await readFile(await download.path(), 'utf8');
  expect(calendar).toContain('SUMMARY:Chess practice');
  // 18:00 in Turkey is 15:00 UTC.
  const day = dateIn(2).replaceAll('-', '');
  expect(calendar).toContain(`DTSTART:${day}T150000Z`);
});
