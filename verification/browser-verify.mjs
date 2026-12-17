/**
 * Optional real-browser verification against the Docker-served app.
 * Not a production dependency.
 *
 * Setup and run: see verification/README.md
 * Override the target with APP_URL (default http://localhost:8000).
 */
import { createRequire } from "node:module";
import { mkdirSync, writeFileSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";

const HERE = dirname(fileURLToPath(import.meta.url));
const require = createRequire(join(HERE, "playwright-runner", "package.json"));
const { chromium, devices } = require("playwright");

const OUT = join(HERE, "screenshots");
const BASE = process.env.APP_URL ?? "http://localhost:8000";

mkdirSync(OUT, { recursive: true });

const results = [];
function record(name, ok, detail = "") {
  results.push({ name, ok, detail });
  const mark = ok ? "PASS" : "FAIL";
  console.log(`${mark}  ${name}${detail ? ` — ${detail}` : ""}`);
}

async function shot(page, name, { fullPage = true } = {}) {
  const path = join(OUT, `${name}.png`);
  await page.screenshot({ path, fullPage });
  return path;
}

async function waitForMeetings(page) {
  await page.getByRole("heading", { name: "Meetings", exact: true }).waitFor({ timeout: 15000 });
  await page.locator(".summary-value").first().waitFor({ timeout: 15000 });
}

async function resetFilters(page) {
  // Prefer the control inside the filter form; an empty-state duplicate may also exist.
  const inForm = page.locator('form[aria-label="Filter meetings"]').getByRole("button", { name: "Reset filters" });
  const reset = (await inForm.count()) > 0 ? inForm.first() : page.getByRole("button", { name: "Reset filters" }).first();
  if (await reset.isEnabled()) await reset.click();
  await page.waitForTimeout(300);
}

async function main() {
  const browser = await chromium.launch({ headless: true });
  const context = await browser.newContext({ viewport: { width: 1280, height: 900 } });
  const page = await context.newPage();
  const consoleErrors = [];
  let ignoreNetworkFailures = false;
  page.on("console", (msg) => {
    if (msg.type() === "error") consoleErrors.push(msg.text());
  });
  page.on("pageerror", (err) => consoleErrors.push(String(err)));
  page.on("requestfailed", (req) => {
    if (ignoreNetworkFailures) return;
    consoleErrors.push(`requestfailed ${req.url()} ${req.failure()?.errorText ?? ""}`);
  });

  try {
    await page.goto(BASE, { waitUntil: "networkidle" });
    await waitForMeetings(page);

    // 1. Dashboard summary statistics
    const summaryText = await page.locator(".summary").innerText();
    const hasUnified = /Unified meetings[\s\S]*?\b27\b/.test(summaryText) ||
      (await page.getByRole("button", { name: /Unified meetings: 27/i }).count()) > 0;
    record("1. Dashboard loads actual summary statistics", hasUnified, summaryText.match(/Unified meetings[\s\S]{0,40}/)?.[0] ?? "");
    await shot(page, "01-desktop-dashboard");

    // Timezone / connection
    const header = await page.locator("header.app-header").innerText();
    record("1b. Backend connection + timezone", /Connected/.test(header) && /America\/New_York/.test(header), header.split("\n").slice(0, 4).join(" | "));

    // 2. All 27 meetings accessible (paginate)
    await resetFilters(page);
    await page.getByLabel("Per page").selectOption("10");
    await page.waitForTimeout(400);
    const ids = new Set();
    for (let guard = 0; guard < 5; guard++) {
      const buttons = page.locator("button[data-meeting-id]");
      const count = await buttons.count();
      for (let i = 0; i < count; i++) {
        ids.add(await buttons.nth(i).getAttribute("data-meeting-id"));
      }
      const next = page.getByRole("button", { name: "Next" });
      if (await next.isDisabled()) break;
      await next.click();
      await page.waitForTimeout(350);
    }
    record("2. All 27 unified meetings accessible", ids.size === 27, `unique ids=${ids.size}`);
    record("16. Pagination without losing/repeating meetings", ids.size === 27, `collected ${ids.size} unique ids across pages`);

    // Helper: apply a filter and read result count
    async function filterCount(selectId, value) {
      await resetFilters(page);
      await page.locator(`#${selectId}`).selectOption(value);
      await page.waitForTimeout(450);
      const text = await page.locator(".result-count").innerText();
      const match = text.match(/(\d+) of (\d+) meetings/);
      return match ? Number(match[1]) : -1;
    }

    const matched = await filterCount("filter-composition", "matched");
    record("3. Matched filter returns 15", matched === 15, `got ${matched}`);

    const crmOnly = await filterCount("filter-composition", "crm_only");
    record("4. CRM-only filter returns 5", crmOnly === 5, `got ${crmOnly}`);

    const calOnly = await filterCount("filter-composition", "calendar_only");
    record("5. Calendar-only filter returns 7", calOnly === 7, `got ${calOnly}`);

    const conflicts = await filterCount("filter-conflicts", "true");
    record("6. Conflict filter returns 4", conflicts === 4, `got ${conflicts}`);
    await shot(page, "02-conflict-filtered-list");

    // 7–8 Board Prep disputed
    await resetFilters(page);
    await page.locator("#filter-status").selectOption("disputed");
    await page.waitForTimeout(450);
    const disputedTitle = page.getByRole("button", { name: /Open details for .*Board Prep/i });
    const disputedVisible = (await disputedTitle.count()) > 0;
    record("7. Disputed status filter exposes Board Prep", disputedVisible);
    if (disputedVisible) {
      await disputedTitle.first().click();
      await page.getByRole("heading", { name: /Board Prep/i }).waitFor();
      const detail = await page.locator("article.detail").innerText();
      const hasDispute = /Disputed — review required/.test(detail);
      const hasCancelled = /Cancelled/i.test(detail);
      const hasConfirmed = /confirmed/i.test(detail);
      const hasReason = /cancelled/i.test(detail) && /confirmed/i.test(detail);
      record("8. Board Prep shows Cancelled vs Confirmed and dispute reason",
        hasDispute && hasCancelled && hasConfirmed && hasReason,
        detail.match(/Disputed[\s\S]{0,120}/)?.[0]?.replace(/\s+/g, " "));
      await shot(page, "03-disputed-cancellation-detail");

      // Provenance
      await page.getByRole("heading", { name: "Field provenance" }).scrollIntoViewIfNeeded();
      await page.waitForTimeout(200);
      await shot(page, "04-field-level-provenance", { fullPage: false });
      const provenance = await page.locator("section", { has: page.getByRole("heading", { name: "Field provenance" }) }).innerText();
      record("18. Original and normalized values accessible", /Original and normalized/.test(provenance));

      // Matching evidence
      await page.getByRole("heading", { name: /Why these records were matched/i }).scrollIntoViewIfNeeded();
      await page.waitForTimeout(200);
      await shot(page, "05-matching-evidence", { fullPage: false });
      const evidence = await page.locator("section", { has: page.getByRole("heading", { name: /Why these records were matched/i }) }).innerText();
      record("8b. Matching evidence visible on Board Prep", /Score|confidence|Signal/i.test(evidence));

      await page.getByRole("button", { name: /Back to meetings/i }).click();
      await waitForMeetings(page);
    } else {
      record("8. Board Prep shows Cancelled vs Confirmed and dispute reason", false, "Board Prep not found");
      record("18. Original and normalized values accessible", false, "skipped");
      record("8b. Matching evidence visible on Board Prep", false, "skipped");
    }

    // 9 Summit Advisors location conflict
    await resetFilters(page);
    await page.getByLabel("Search").fill("Summit");
    await page.waitForTimeout(500);
    const summitBtn = page.getByRole("button", { name: /Open details for .*Summit/i }).first();
    await summitBtn.click();
    await page.waitForTimeout(500);
    const summitText = await page.locator("article.detail").innerText();
    record("9. Summit Advisors exposes location conflict",
      /conflict/i.test(summitText) && (/Zoom/i.test(summitText) || /In-Person|in person|NYC/i.test(summitText)),
      summitText.match(/Location[\s\S]{0,80}/)?.[0]?.replace(/\s+/g, " "));
    await page.getByRole("button", { name: /Back to meetings/i }).click();

    // 10 Crestview time discrepancy
    await resetFilters(page);
    await page.getByLabel("Search").fill("Crestview");
    await page.waitForTimeout(500);
    // Prefer the due diligence / DD meeting (one-hour gap)
    const crest = page.getByRole("button", { name: /Open details for .*(Due Diligence|DD|Crestview)/i }).first();
    await crest.click();
    await page.waitForTimeout(500);
    const crestText = await page.locator("article.detail").innerText();
    record("10. Crestview exposes one-hour time discrepancy",
      /conflict/i.test(crestText) && (/14:00|15:00|1 hour|60 min|timezone/i.test(crestText)),
      crestText.match(/Start[\s\S]{0,100}/)?.[0]?.replace(/\s+/g, " "));
    await page.getByRole("button", { name: /Back to meetings/i }).click();

    // 11 ESG two-hour discrepancy
    await resetFilters(page);
    await page.getByLabel("Search").fill("ESG");
    await page.waitForTimeout(500);
    await page.getByRole("button", { name: /Open details for .*ESG/i }).first().click();
    await page.waitForTimeout(500);
    const esgText = await page.locator("article.detail").innerText();
    record("11. ESG exposes two-hour time discrepancy",
      /conflict/i.test(esgText) && (/13:00|15:00|2 hour|120 min/i.test(esgText)),
      esgText.match(/Start[\s\S]{0,100}/)?.[0]?.replace(/\s+/g, " "));
    await page.getByRole("button", { name: /Back to meetings/i }).click();

    // 12–13 Pinnacle relationships
    await resetFilters(page);
    await page.getByLabel("Search").fill("Pinnacle");
    await page.waitForTimeout(500);
    const pinnacleCountText = await page.locator(".result-count").innerText();
    const pinnacleCount = Number(pinnacleCountText.match(/(\d+) of/)?.[1] ?? -1);
    record("14. Searching Pinnacle returns three meetings", pinnacleCount === 3, pinnacleCountText.trim());

    // Open a matched Pinnacle meeting that has relationships
    await page.locator("details.advanced").evaluate((el) => { el.open = true; }).catch(() => {});
    await page.locator("#filter-possible").selectOption("true");
    await page.waitForTimeout(450);
    const relatedListCount = await page.locator("button[data-meeting-id]").count();
    if (relatedListCount > 0) {
      await page.locator("button[data-meeting-id]").first().click();
      await page.waitForTimeout(500);
      const relText = await page.locator("article.detail").innerText();
      const hasPm = /Possible match/i.test(relText);
      const hasDup = /Possible duplicate|Identical copies/i.test(relText);
      record("12. Pinnacle meetings expose possible-match and duplicate relationships",
        hasPm && hasDup, `pm=${hasPm} dup=${hasDup}`);
      await page.getByRole("heading", { name: "Related meetings" }).scrollIntoViewIfNeeded();
      await shot(page, "06-possible-match-and-duplicate");
      const relatedBtn = page.locator("section", { has: page.getByRole("heading", { name: "Related meetings" }) })
        .getByRole("button").first();
      if (await relatedBtn.count()) {
        const before = page.url();
        await relatedBtn.click();
        await page.waitForTimeout(600);
        record("13. Related-meeting navigation works", page.url() !== before || (await page.locator("article.detail h2").count()) > 0,
          `url=${page.url()}`);
      } else {
        record("13. Related-meeting navigation works", false, "no related meeting button");
      }
      await page.getByRole("button", { name: /Back to meetings/i }).click().catch(() => {});
    } else {
      // Fallback: open Investor Update from search
      await resetFilters(page);
      await page.getByLabel("Search").fill("Pinnacle");
      await page.waitForTimeout(500);
      await page.getByRole("button", { name: /Open details for .*Pinnacle|Investor Update/i }).first().click();
      await page.waitForTimeout(500);
      const relText = await page.locator("article.detail").innerText();
      record("12. Pinnacle meetings expose possible-match and duplicate relationships",
        /Possible match/i.test(relText) && /duplicate/i.test(relText), "fallback open");
      record("13. Related-meeting navigation works", false, "fallback path incomplete");
    }

    // 15 empty search
    await page.goto(`${BASE}/#/meetings`, { waitUntil: "networkidle" });
    await waitForMeetings(page);
    await resetFilters(page);
    await page.getByLabel("Search").fill("zzznomatch999");
    await page.waitForTimeout(500);
    record("15. Nonexistent search shows empty state",
      (await page.getByText(/No meetings match the current search and filters/i).count()) > 0);

    // 17 data-quality diagnostics
    await page.getByRole("link", { name: "Data quality" }).click();
    await page.getByRole("heading", { name: "Data-quality diagnostics" }).waitFor();
    await page.waitForTimeout(500);
    const issuesText = await page.locator("section.issues").innerText();
    const warningRows = await page.locator(".issues-table tbody tr").count();
    record("17. Data-quality diagnostics expose all eight warnings",
      warningRows === 8 || /8 of 8 issues/.test(issuesText),
      `rows=${warningRows}; ${issuesText.match(/\d+ of \d+ issues/)?.[0] ?? ""}`);
    await shot(page, "07-data-quality-diagnostics");

    // 20 accessible labels + keyboard
    await page.goto(`${BASE}/#/meetings`, { waitUntil: "networkidle" });
    await waitForMeetings(page);
    const search = page.locator("#filter-q");
    await search.focus();
    const focused = await page.evaluate(() => document.activeElement?.id);
    const labelOk =
      (await page.locator('label[for="filter-q"]').count()) === 1 &&
      (await page.locator('label[for="filter-composition"]').count()) === 1 &&
      (await page.locator('label[for="filter-status"]').count()) === 1 &&
      (await page.locator('label[for="filter-conflicts"]').count()) === 1;
    record("20. Keyboard focus + accessible filter labels",
      focused === "filter-q" && labelOk,
      `activeElement=${focused}`);

    // 22 favicon + classification
    const favicon = await page.locator('link[rel="icon"]').getAttribute("href");
    record("22. Favicon present (inline SVG)", !!favicon && favicon.startsWith("data:image/svg+xml"));

    // Filter survival: apply a filter, open a meeting, return — filter still applied.
    await page.goto(`${BASE}/#/meetings`, { waitUntil: "networkidle" });
    await waitForMeetings(page);
    await resetFilters(page);
    await page.locator("#filter-composition").selectOption("matched");
    await page.waitForTimeout(450);
    const beforeOpen = await page.locator(".result-count").innerText();
    await page.locator("button[data-meeting-id]").first().click();
    await page.waitForTimeout(500);
    await page.getByRole("button", { name: /Back to meetings/i }).click();
    await waitForMeetings(page);
    const afterReturn = await page.locator(".result-count").innerText();
    const compositionStillMatched = (await page.locator("#filter-composition").inputValue()) === "matched";
    record("24. Filter state survives opening a meeting and returning",
      compositionStillMatched && beforeOpen === afterReturn,
      `composition matched; counts "${beforeOpen.trim()}" → "${afterReturn.trim()}"`);

    // Invalid meeting id via direct hash navigation.
    // The API 404 is expected; drop only that probe's console noise afterward.
    const errorsBeforeInvalidId = consoleErrors.length;
    await page.goto(`${BASE}/#/meetings/mtg_does_not_exist`, { waitUntil: "networkidle" });
    await page.waitForTimeout(800);
    const invalidOk = (await page.getByRole("alert").count()) > 0 &&
      (await page.getByText(/This meeting could not be loaded|not found/i).count()) > 0;
    record("25. Invalid meeting id shows a recoverable error", invalidOk);
    await page.getByRole("button", { name: /Back to meetings/i }).click().catch(() => {});
    const afterInvalid = consoleErrors.splice(errorsBeforeInvalidId);
    const unexpectedDuringInvalid = afterInvalid.filter((e) =>
      !/favicon/i.test(e) &&
      !(/404/.test(e) && /mtg_does_not_exist|Failed to load resource/i.test(e)));
    consoleErrors.push(...unexpectedDuringInvalid);

    // Classification label sanity on an internal meeting
    await page.goto(`${BASE}/#/meetings`, { waitUntil: "networkidle" });
    await waitForMeetings(page);
    await resetFilters(page);
    await page.locator("details.advanced").evaluate((el) => { el.open = true; }).catch(() => {});
    await page.locator("#filter-classification").selectOption("internal");
    await page.waitForTimeout(450);
    if ((await page.locator("button[data-meeting-id]").count()) > 0) {
      await page.locator("button[data-meeting-id]").first().click();
      await page.waitForTimeout(500);
      const cls = await page.locator("article.detail").innerText();
      record("22b. Classification label renders readable text",
        /Internal|Client|Multi-client|Unknown/.test(cls) && !/classification\.value/.test(cls));
      await page.getByRole("button", { name: /Back to meetings/i }).click().catch(() => {});
    } else {
      record("22b. Classification label renders readable text", false, "no internal meetings listed after filter");
    }

    // 19 backend failure recovery: abort API requests, then restore and retry.
    // Only suppress network-failure noise for this intentional window — do not
    // globally ignore ERR_FAILED for the rest of the run.
    ignoreNetworkFailures = true;
    const errorsBeforeFailureTest = consoleErrors.length;
    await page.route("**/api/**", (route) => route.abort());
    await page.reload({ waitUntil: "domcontentloaded" });
    await page.waitForTimeout(800);
    const errVisible = (await page.getByRole("alert").count()) > 0 ||
      (await page.getByText(/Backend unavailable|Cannot reach the backend|Could not reach/i).count()) > 0;
    await page.unroute("**/api/**");
    if (errVisible) {
      const retries = page.getByRole("button", { name: "Try again" });
      const n = await retries.count();
      for (let i = 0; i < n; i++) {
        await retries.nth(i).click().catch(() => {});
      }
      await page.waitForTimeout(1200);
      // If still offline-looking, hard-reload now that routes are restored.
      if ((await page.locator(".summary-value").count()) === 0) {
        await page.goto(BASE, { waitUntil: "networkidle" });
        await waitForMeetings(page);
      }
      const recovered = (await page.getByText(/Connected/i).count()) > 0 &&
        (await page.locator(".summary-value").count()) > 0;
      record("19. Backend failure error state and recovery", recovered, `errorShown=${errVisible} recovered=${recovered}`);
    } else {
      record("19. Backend failure error state and recovery", false, "error UI not shown after abort");
      await page.goto(BASE, { waitUntil: "networkidle" });
    }
    // Discard only the console entries collected during the intentional abort window.
    consoleErrors.splice(errorsBeforeFailureTest);
    ignoreNetworkFailures = false;

    // 21 mobile layout
    const mobile = await browser.newContext({
      ...devices["iPhone 12"],
    });
    const mpage = await mobile.newPage();
    const mobileConsole = [];
    mpage.on("console", (msg) => { if (msg.type() === "error") mobileConsole.push(msg.text()); });
    mpage.on("pageerror", (err) => mobileConsole.push(String(err)));
    await mpage.goto(BASE, { waitUntil: "networkidle" });
    await mpage.getByRole("heading", { name: "Meetings", exact: true }).waitFor({ timeout: 15000 });
    await mpage.screenshot({ path: join(OUT, "08-mobile-layout.png"), fullPage: true });
    const mobileUsable = (await mpage.locator(".summary-card").count()) > 0 &&
      (await mpage.getByLabel("Search").count()) === 1;
    record("21. Usable at mobile viewport", mobileUsable);
    consoleErrors.push(...mobileConsole);
    await mobile.close();

    // 23 console errors: only ignore favicon leftovers. Intentional abort noise was
    // already removed above; unrelated Failed-to-load / ERR_FAILED still fail the check.
    const unexpected = consoleErrors.filter((e) => !/favicon/i.test(e));
    record("23. No unexpected browser console errors", unexpected.length === 0,
      unexpected.slice(0, 5).join(" | ") || "none");
  } finally {
    await browser.close();
  }

  const reportPath = join(OUT, "..", "browser-verify-report.json");
  writeFileSync(reportPath, JSON.stringify({ base: BASE, results, consoleErrors }, null, 2));
  const failed = results.filter((r) => !r.ok);
  console.log("\n---");
  console.log(`Passed ${results.filter((r) => r.ok).length}/${results.length}`);
  console.log(`Screenshots: ${OUT}`);
  console.log(`Report: ${reportPath}`);
  if (failed.length) {
    console.log("Failed:");
    for (const f of failed) console.log(` - ${f.name}: ${f.detail}`);
    process.exitCode = 1;
  }
}

main().catch((err) => {
  console.error(err);
  process.exit(1);
});
