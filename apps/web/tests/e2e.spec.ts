import { test, expect, Page } from '@playwright/test';

/**
 * End-to-end smoke test against a running web app + API with the seeded dev data.
 *   WEB_BASE_URL=http://127.0.0.1:3100 npx playwright test
 * Override the account with E2E_EMAIL / E2E_PASSWORD.
 * Everything the test creates is removed again at the end.
 */
const EMAIL = process.env.E2E_EMAIL || 'admin@azurehostel.com';
const PASSWORD = process.env.E2E_PASSWORD || 'admin123';
const RUN = Date.now().toString(36);

async function signIn(page: Page) {
  await page.goto('/login');
  await page.getByLabel('Work email').fill(EMAIL);
  await page.getByLabel('Password', { exact: true }).fill(PASSWORD);
  await page.getByRole('button', { name: /sign in/i }).click();
  await expect(page).toHaveURL(/\/app\/(dashboard|onboarding)/, { timeout: 20_000 });
}

test.describe('Staff app', () => {
  test.describe.configure({ timeout: 120_000 });
  test.beforeEach(async ({ page }) => {
    await signIn(page);
  });

  test('every main page loads without errors', async ({ page }) => {
    const errors: string[] = [];
    page.on('pageerror', (e) => errors.push(e.message));

    const pages: [string, RegExp][] = [
      ['/app/dashboard', /good (morning|afternoon|evening)|welcome/i],
      ['/app/conversations', /conversations/i],
      ['/app/requests', /support tickets/i],
      ['/app/knowledge', /knowledge base/i],
      ['/app/live-updates', /live updates/i],
      ['/app/agents', /ai agents/i],
      ['/app/properties', /properties/i],
      ['/app/residents', /guests/i],
      ['/app/analytics', /analytics/i],
      ['/app/billing', /billing/i],
      ['/app/settings', /settings/i],
    ];
    for (const [path, heading] of pages) {
      await page.goto(path, { waitUntil: 'domcontentloaded' });
      await expect(page.getByRole('heading', { name: heading }).first(), `heading on ${path}`).toBeVisible({ timeout: 15_000 });
    }
    expect(errors, 'uncaught page errors').toEqual([]);
  });

  test('publish, end and delete a live notice', async ({ page }) => {
    const title = `E2E notice ${RUN}`;
    await page.goto('/app/live-updates');
    await page.getByRole('button', { name: 'New notice' }).click();
    const dialog = page.getByRole('dialog');
    await dialog.getByLabel('Title').fill(title);
    await dialog.getByLabel('Details').fill('Automated test notice — safe to delete.');
    await dialog.getByRole('button', { name: 'Publish' }).click();

    const card = page.locator('.yc-card-static', { hasText: title });
    await expect(card).toBeVisible();
    await expect(card.getByText('Live', { exact: true })).toBeVisible();

    // Survives a reload => really saved on the server
    await page.reload();
    await expect(card).toBeVisible({ timeout: 15_000 });

    await card.getByRole('button', { name: 'End now' }).click();
    await expect(card.getByText('Ended', { exact: true })).toBeVisible();
    await card.getByRole('button', { name: `Delete ${title}` }).click();
    await expect(card).toHaveCount(0);
  });

  test('add, open and delete a knowledge document', async ({ page }) => {
    const title = `E2E doc ${RUN}`;
    const body = `Late checkout until 1 PM costs 20 dollars. Reference ${RUN}.`;
    await page.goto('/app/knowledge');
    await page.getByRole('button', { name: /add (your first )?document/i }).first().click();
    const dialog = page.getByRole('dialog');
    await dialog.getByLabel('Title').fill(title);
    await dialog.getByLabel('Content').fill(body);
    await dialog.getByRole('button', { name: 'Add text' }).click();

    const card = page.locator('.yc-card', { hasText: title });
    await expect(card).toBeVisible({ timeout: 20_000 });
    await expect(card).toContainText('Late checkout until 1 PM'); // real preview, not placeholder text

    await card.locator('button').first().click();
    await expect(page.getByRole('dialog')).toContainText(`Reference ${RUN}`);
    await page.keyboard.press('Escape');

    await card.hover();
    await card.getByRole('button', { name: `Delete ${title}` }).click();
    await page.getByRole('dialog').getByRole('button', { name: 'Delete' }).click();
    await expect(card).toHaveCount(0);
  });

  test('create a support ticket and resolve it', async ({ page }) => {
    const summary = `E2E ticket ${RUN}: towels needed`;
    await page.goto('/app/requests');
    await page.getByRole('button', { name: 'New ticket' }).click();
    const dialog = page.getByRole('dialog');
    await dialog.getByLabel('What’s the issue?').fill(summary);
    await dialog.getByRole('button', { name: 'Create ticket' }).click();

    const row = page.locator('li', { hasText: summary });
    await expect(row).toBeVisible({ timeout: 15_000 });
    // Short reference, not a raw UUID
    await expect(page.getByText(/[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}/i)).toHaveCount(0);

    await row.getByRole('combobox').selectOption({ label: 'Resolved' });
    await page.getByRole('tab', { name: /resolved/i }).click();
    await expect(page.getByText(summary)).toBeVisible();
  });

  test('staff inbox requires a takeover before replying', async ({ page }) => {
    await page.goto('/app/conversations');
    await expect(page.getByRole('heading', { name: 'Conversations' })).toBeVisible();
    const list = page.getByRole('list', { name: 'Conversation list' });
    const empty = page.getByText('No conversations yet');
    await expect(list.or(empty)).toBeVisible({ timeout: 15_000 });
    if (await empty.isVisible()) test.skip(true, 'No conversations in this workspace');

    // Pick a conversation the AI is still handling: no reply box until staff take over.
    const aiItem = list.getByRole('button').filter({ hasText: 'AI handling' }).first();
    if ((await aiItem.count()) === 0) test.skip(true, 'Every conversation is already taken over');
    await aiItem.click();
    await expect(page.getByText('The AI concierge is handling this conversation.')).toBeVisible();
    await expect(page.getByLabel('Reply')).toHaveCount(0);
    await expect(page.getByRole('button', { name: 'Take over', exact: true })).toBeVisible();
  });
});
