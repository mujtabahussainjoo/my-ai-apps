const { chromium } = require("playwright-core");
const path = require("path");

const EXT = path.resolve(__dirname, "../extension");
const APPLY_URL = "https://target.wd5.myworkdayjobs.com/en-US/targetcareers/job/Sr-Engineer_R0000477032/apply/autofillWithResume";

async function main() {
  const context = await chromium.launchPersistentContext("", {
    headless: false,
    args: [`--disable-extensions-except=${EXT}`, `--load-extension=${EXT}`],
  });
  let [sw] = context.serviceWorkers();
  if (!sw) sw = await context.waitForEvent("serviceworker", { timeout: 10000 });

  const page = await context.newPage();
  const events = [];
  page.on("response", (r) => {
    if (r.request().method() === "POST") events.push(`[POST←] ${r.status()} ${r.url().slice(-70)}`);
  });
  page.on("pageerror", (e) => events.push(`[pageerror] ${String(e).slice(0, 100)}`));

  await page.goto(APPLY_URL, { waitUntil: "domcontentloaded", timeout: 45000 });
  await page.waitForTimeout(12000);

  // click Create Account (account exists → 303 → /login)
  await page.evaluate(() => document.querySelector("div[data-automation-id='click_filter']")?.click());
  await page.waitForTimeout(8000);
  console.log("AFTER CREATE-CLICK URL:", page.url().slice(0, 110));

  // the /login page: wait for its sign-in form
  for (let i = 0; i < 8; i++) {
    await page.waitForTimeout(4000);
    const n = await page.locator("input[type='password']:visible").count();
    console.log(`login form after ${(i + 1) * 4}s:`, n, "password inputs");
    if (n) break;
  }
  const hasEmail = await page.locator("input[data-automation-id='email']:visible").count();
  console.log("email input:", hasEmail, "| url:", page.url().slice(0, 110));

  if (hasEmail) {
    const btns = await page.evaluate(() =>
      Array.from(document.querySelectorAll("button, div[role='button']"))
        .map((b) => ({ id: b.getAttribute("data-automation-id") || "", aria: b.getAttribute("aria-label") || "", t: (b.textContent || "").trim().slice(0, 30), vis: !!(b.offsetWidth || b.offsetHeight) }))
        .filter((b) => b.vis)
    );
    console.log("BUTTONS:", JSON.stringify(btns.slice(0, 15)));
    await page.getByLabel("Email Address").fill("mujtabahussainjookol01@gmail.com");
    await page.locator("input[type='password']").last().fill("Mujtaba#1989");
    events.length = 0;
    await page.locator("button[data-automation-id='signInSubmitButton']").nth(0).click();
    await page.waitForTimeout(10000);
    console.log("AFTER SIGN-IN URL:", page.url().slice(0, 110));
    const step = await page.evaluate(() => document.querySelector("label[class*='vv2f43']")?.textContent || "(no step label)");
    console.log("STEP:", step);
    console.log("EVENTS:", JSON.stringify(events.slice(0, 10), null, 1));
  } else {
    const body = (await page.inner_text ? "" : (await page.innerText("body"))).slice(0, 200);
    console.log("LOGIN BODY:", body.replace(/\n/g, " | "));
  }

  await context.close();
}

main().catch((e) => { console.error("FATAL:", e.message); process.exit(1); });
