/* Live test against the real Target page: load extension, fill, click Create Account, observe. */
const { chromium } = require("playwright-core");
const path = require("path");

const EXT = path.resolve(__dirname, "../extension");
const URL = "https://target.wd5.myworkdayjobs.com/en-US/targetcareers/job/Sr-Engineer_R0000477032/apply/autofillWithResume";

async function main() {
  const context = await chromium.launchPersistentContext("", {
    headless: false,
    args: [`--disable-extensions-except=${EXT}`, `--load-extension=${EXT}`],
  });
  let [sw] = context.serviceWorkers();
  if (!sw) sw = await context.waitForEvent("serviceworker", { timeout: 10000 });

  const page = await context.newPage();
  const events = [];
  page.on("console", (m) => {
    if (m.type() === "error" || m.type() === "warning") events.push(`[${m.type()}] ${m.text().slice(0, 140)}`);
  });
  page.on("pageerror", (e) => events.push(`[pageerror] ${String(e).slice(0, 140)}`));
  page.on("request", (r) => {
    if (r.method() === "POST") events.push(`[POST→] ${r.url().slice(-90)}`);
  });
  page.on("response", (r) => {
    if (r.request().method() === "POST") events.push(`[POST←] ${r.status()} ${r.url().slice(-90)}`);
  });

  await page.goto(URL, { waitUntil: "domcontentloaded", timeout: 45000 });
  await page.waitForTimeout(12000);
  console.log("URL:", page.url().slice(0, 100));

  // seed profile into extension storage via the options page
  const options = await context.newPage();
  await options.goto(`chrome-extension://${sw.url().split("/")[2]}/options/options.html`);
  await options.evaluate(async () => {
    await chrome.storage.local.set({
      profile: {
        firstName: "Mujtaba", lastName: "Hussain Joo",
        email: "mujtabahussainjookol01@gmail.com",
        password: "Mujtaba#1989", passwordConfirm: "Mujtaba#1989",
      },
      settings: { enabled: true, autoFillOnLoad: false, autoAdvance: false, autoSubmit: false },
    });
  });
  await options.close();

  // fill via the extension
  await sw.evaluate(() =>
    chrome.tabs.query({ url: "*://target.wd5.myworkdayjobs.com/*" }).then(([tab]) =>
      chrome.tabs.sendMessage(tab.id, { type: "FILL_NOW" }).catch((e) => console.log("SEND ERR:", e.message))
    )
  );
  await page.waitForTimeout(4000);

  const state = await page.evaluate(() => {
    const g = (id) => document.querySelector(`input[data-automation-id='${id}']`)?.value || "(none)";
    return {
      email: g("email"), pw: g("password"), pwc: g("verifyPassword"),
      checked: document.querySelector("input[data-automation-id='createAccountCheckbox']")?.checked,
      honeypot: document.querySelector("input[data-automation-id='beecatcher']")?.value || "(empty)",
      panel: !!document.getElementById("autoapply-panel"),
    };
  });
  console.log("STATE:", JSON.stringify(state));

  // click Create Account like a real user (the click_filter overlay)
  events.length = 0;
  const clicked = await page.evaluate(() => {
    const overlay = document.querySelector("div[data-automation-id='click_filter']");
    if (overlay) { overlay.click(); return "overlay.click()"; }
    const btn = document.querySelector("button[data-automation-id='createAccountSubmitButton']");
    if (btn) { btn.click(); return "button.click()"; }
    return "no button found";
  });
  console.log("CLICKED:", clicked);
  await page.waitForTimeout(10000);

  console.log("URL AFTER:", page.url().slice(0, 100));
  const step = await page.evaluate(() => document.querySelector("label[class*='vv2f43']")?.textContent || "(none)");
  console.log("STEP:", step);
  console.log("EVENTS:", JSON.stringify(events.slice(0, 20), null, 1));
  const alerts = await page.evaluate(() =>
    Array.from(document.querySelectorAll("[role='alert'], [class*='error']"))
      .map((e) => e.textContent.trim().slice(0, 120)).filter(Boolean).slice(0, 5)
  );
  console.log("ALERTS:", JSON.stringify(alerts));

  await context.close();
}

main().catch((e) => { console.error("FATAL:", e.message, "\n", (e.stack||"").split("\n").slice(0,4).join("\n")); process.exit(1); });
