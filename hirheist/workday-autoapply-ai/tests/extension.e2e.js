/* E2E test: load the extension in Chromium, seed the profile via the options
 * page, then verify it fills a mock job application form. */
const { chromium } = require("playwright-core");
const path = require("path");
const http = require("http");

const EXT = path.resolve(__dirname, "../extension");

const MOCK_HTML = `
<html><body>
<h1>Apply — Senior Engineer (Test)</h1>
<form>
  <label for="fn">First Name</label><input id="fn" name="firstName"/>
  <label for="ln">Last Name</label><input id="ln" name="lastName"/>
  <label for="em">Email Address</label><input id="em" name="email" type="email"/>
  <label for="ph">Phone Number</label><input id="ph" name="phone" type="tel"/>
  <label for="city">City</label><input id="city" name="city"/>
  <label for="li">LinkedIn Profile</label><input id="li" name="linkedin"/>
  <label for="hp">Enter website. This input is for robots only, do not enter if you're human.</label>
  <input id="hp" data-automation-id="beecatcher" name="beecatcher"/>
  <div class="createAccount">
    <input type="password" data-automation-id="password" id="pw" autocomplete="new-password"/>
    <input type="password" data-automation-id="verifyPassword" id="pwv" autocomplete="new-password"/>
    <label><input type="checkbox" id="privacy" required aria-required="true"/> By continuing, you agree to the Career Privacy Notice</label>
    <div data-automation-id="click_filter" role="button" aria-label="Create Account" id="clickfilter"></div>
    <button type="submit" data-automation-id="createAccountSubmitButton" id="createBtn" aria-hidden="true">Create Account</button>
  </div>
  <div id="signinPanel" style="display:none">
    <input type="text" data-automation-id="email" id="siEmail" aria-label="Email Address"/>
    <input type="password" data-automation-id="password" id="siPw" aria-label="Password"/>
    <button type="submit" data-automation-id="signInSubmitButton" id="siBtn">Sign In</button>
  </div>
  <script>
    document.getElementById("clickfilter").addEventListener("click", function () {
      // account exists → the flow swaps to the sign-in panel
      document.querySelector(".createAccount").style.display = "none";
      document.getElementById("signinPanel").style.display = "block";
    });
  </script>
  <label for="yrs">Years of Experience</label>
  <select id="yrs" name="experience">
    <option value="">Select</option>
    <option>0-2</option><option>3-5</option><option>5-8</option><option>8+</option>
  </select>
  <label for="sk">Skills</label><textarea id="sk" name="skills"></textarea>
  <label for="ab">Tell us about yourself</label><textarea id="ab" name="about"></textarea>
  <label for="gd">Please select your gender<span>*</span></label>
  <select id="gd" name="gender" required>
    <option value="">Select</option><option>Male</option><option>Female</option><option>Prefer not to say</option>
  </select>
  <label><input type="checkbox" id="consent" name="consent"/> I accept the privacy policy</label>
  <input type="file" id="cv" name="resume" accept=".pdf,.docx"/>
  <script>
    document.querySelector("#cv").addEventListener("change", function () {
      // Workday-style widget code resets the input after handling the file
      this.value = this.value; // throws on file inputs unless patched
    });
  </script>
  <label for="cc">How many companies have you worked for?</label><input id="cc" name="companiesCount" type="number"/>
  <label for="c1">Company Name</label><input id="c1" data-automation-id="experienceSection_companyName"/>
  <label for="t1">Job Title</label><input id="t1" data-automation-id="experienceSection_jobTitle"/>
  <label for="c2">Company Name</label><input id="c2" data-automation-id="experienceSection_companyName"/>
  <div class="formField">
    <input id="dp" data-automation-id="jobStartDate" readonly placeholder="Enter start date"/>
    <select id="dpm" data-automation-id="monthValue">
      <option value="">Month</option><option value="1">January</option><option value="2">February</option>
      <option value="3">March</option><option value="7">July</option><option value="12">December</option>
    </select>
    <select id="dpy" data-automation-id="yearValue">
      <option value="">Year</option><option>2020</option><option>2021</option><option>2022</option><option>2023</option><option>2024</option>
    </select>
  </div>
  <label for="t2">Job Title</label><input id="t2" data-automation-id="experienceSection_jobTitle"/>
  <label><input type="checkbox" id="cur1" name="current"/> I currently work here</label>

  <label for="c3">Company Name</label><input id="c3" data-automation-id="experienceSection_companyName"/>
  <label for="t3">Job Title</label><input id="t3" data-automation-id="experienceSection_jobTitle"/>
</form>
</body></html>`;

const HPE_HTML = `
<html><body>
<h1>My Experience</h1>
<form>
  <div class="exp">
    <label>Job title<span>*</span></label><input aria-label="Job title"/>
    <label>Company<span>*</span></label><input aria-label="Company"/>
    <label>From<span>*</span></label><input aria-label="From" name="fromDate"/>
  </div>
  <div class="exp">
    <label>Job title<span>*</span></label><input aria-label="Job title"/>
    <label>Company<span>*</span></label><input aria-label="Company"/>
    <label>From<span>*</span></label><input aria-label="From" name="fromDate"/>
  </div>
</form>
</body></html>`;

async function startServer() {
  const server = http.createServer((req, res) => {
    res.writeHead(200, { "Content-Type": "text/html" });
    res.end(req.url === "/hpe" ? HPE_HTML : MOCK_HTML);
  });
  await new Promise((r) => server.listen(8891, r));
  return server;
}

async function main() {
  const server = await startServer();
  const context = await chromium.launchPersistentContext("", {
    headless: false, // required for extensions
    args: [
      `--disable-extensions-except=${EXT}`,
      `--load-extension=${EXT}`,
    ],
  });

  // find the extension's service worker
  let [sw] = context.serviceWorkers();
  if (!sw) sw = await context.waitForEvent("serviceworker", { timeout: 10000 });
  const extId = new URL(sw.url()).host;
  console.log("extension id:", extId);
  await sw.evaluate(() => {
    chrome.runtime.onMessage.addListener((msg) => {
      if (msg.type === "fillReport") {
        self.__lastReport = JSON.stringify({ filled: msg.report?.filled, errors: msg.report?.errors });
      }
    });
  });

  // 1. seed profile + resume through the options page (same storage the popup uses)
  const options = await context.newPage();
  await options.goto(`chrome-extension://${extId}/options/options.html`);
  await options.evaluate(async () => {
    const dataUrl = "data:application/pdf;base64," + btoa("%PDF-1.4 fake resume bytes");
    await chrome.storage.local.set({
      profile: {
        firstName: "Mujtaba", lastName: "Hussain Joo",
        email: "mujtabahussainjookol01@gmail.com", phone: "+91 7032714738",
        city: "Hyderabad", country: "India", linkedin: "https://linkedin.com/in/test",
        yearsExperience: 9, skills: ["python", "aws", "fastapi"],
        summary: "AI engineer with 9 years building ML systems.",
        workAuthorization: "Yes", sponsorship: "No",
        password: "Mujtaba#1989", passwordConfirm: "Mujtaba#1989", gender: "Male",
        experience: [
          { title: "Senior AI Engineer", company: "TechCorp Solutions", startDate: "01/2020", endDate: "03/2022" },
          { title: "Software Engineer", company: "Innovate Labs", startDate: "06/2022", endDate: "Present" },
        ],
      },
      resumeFile: {
        name: "Mujtaba_Resume.pdf", type: "application/pdf",
        dataBase64: btoa("%PDF-1.4 fake resume bytes"),
      },
      settings: { enabled: true, autoFillOnLoad: false, autoAdvance: false, autoSubmit: false },
    });
  });
  await options.close();

  // 2. open the mock form
  const page = await context.newPage();
  const consoleErrors = [];
  page.on("console", (m) => {
    if (m.type() === "error") consoleErrors.push(m.text().slice(0, 120));
  });
  page.on("pageerror", (e) => consoleErrors.push("pageerror: " + String(e).slice(0, 120)));
  await page.goto("http://localhost:8891/");
  await page.waitForTimeout(2500); // content script runs + scheduled scan (autoFillOnLoad off → no auto)

  // 3. trigger manual fill via the background (like the popup button does)
  await sw.evaluate(() =>
    chrome.tabs.query({ url: "http://localhost:8891/*" }).then(([tab]) =>
      chrome.tabs.sendMessage(tab.id, { type: "FILL_NOW" })
    )
  );
  await page.waitForTimeout(1500);

  // 4. assert
  const got = await page.evaluate(() => ({
    fn: document.querySelector("#fn").value,
    ln: document.querySelector("#ln").value,
    em: document.querySelector("#em").value,
    ph: document.querySelector("#ph").value,
    city: document.querySelector("#city").value,
    li: document.querySelector("#li").value,
    yrs: document.querySelector("#yrs").value,
    sk: document.querySelector("#sk").value,
    ab: document.querySelector("#ab").value,
    consent: document.querySelector("#consent").checked,
    resume: document.querySelector("#cv").files?.[0]?.name,
    cc: document.querySelector("#cc").value,
    c1: document.querySelector("#c1").value,
    t1: document.querySelector("#t1").value,
    c2: document.querySelector("#c2").value,
    t2: document.querySelector("#t2").value,
    c3: document.querySelector("#c3").value,
    cur1: document.querySelector("#cur1").checked,
    honeypot: document.querySelector("#hp").value,
    privacy: document.querySelector("#privacy").checked,
    pw: document.querySelector("#pw").value,
    pwv: document.querySelector("#pwv").value,
    gd: document.querySelector("#gd").value,
    siEmail: document.querySelector("#siEmail").value,
    siPw: document.querySelector("#siPw").value,
    dpm: document.querySelector("#dpm").value,
    dpy: document.querySelector("#dpy").value,
  }));
  console.log("FILLED:", JSON.stringify(got, null, 2));

  // 4b. experience parser: paste a realistic resume, expect 4 companies learned
  const options2 = await context.newPage();
  await options2.goto(`chrome-extension://${extId}/options/options.html`);
  const resumeTxt = await require("fs").promises.readFile("/tmp/opencode/resume_text.txt", "utf8");
  await options2.click("details summary"); // expand the resume-text editor
  await options2.fill("#resumeText", resumeTxt);
  await options2.click("#learnFromText");
  await options2.waitForTimeout(500);
  // 4a2. backup & restore: export to a temp file, wipe storage, import back
  const [download] = await Promise.all([
    options2.waitForEvent("download"),
    options2.click("#exportData"),
  ]);
  const backupPath = "/tmp/opencode/autoapply-backup.json";
  await download.saveAs(backupPath);
  await options2.evaluate(() => chrome.storage.local.clear());
  const [picker] = await Promise.all([
    options2.waitForEvent("filechooser"),
    options2.click("#importBtn"),
  ]);
  await picker.setFiles(backupPath);
  await options2.waitForTimeout(800);
  const restored = await options2.evaluate(() => chrome.storage.local.get(["profile", "resumeFile"]));
  console.log("RESTORED:", restored.profile?.firstName, "| resume:", restored.resumeFile?.name || "MISSING",
              "| experience:", (restored.profile?.experience || []).length);

  const expCount = await options2.locator(".exp-entry").count();
  const firstCompany = await options2.locator(".exp-entry").first().locator("[data-exp-key='company']").inputValue();
  console.log("EXPERIENCE LEARNED:", expCount, "companies; first:", firstCompany);

  // 4b2. a file-input override (e.g. learned from a manual pick) must not crash
  await options2.evaluate(async () => {
    const { overrides = {} } = await chrome.storage.local.get("overrides");
    const fileInput = document.createElement("input"); // just to build a sig-like key
    overrides["cv|resume|"] = "C:\\fakepath\\old-resume.pdf";
    await chrome.storage.local.set({ overrides });
  });
  await page.reload();
  await page.waitForTimeout(2500);
  await sw.evaluate(() =>
    chrome.tabs.query({ url: "http://localhost:8891/*" }).then(([tab]) =>
      chrome.tabs.sendMessage(tab.id, { type: "FILL_NOW" })
    )
  );
  await page.waitForTimeout(1500);
  const storageState = await options2.evaluate(() => chrome.storage.local.get(["resumeFile", "profile", "overrides"]));
  console.log("STORAGE: resumeFile =", storageState.resumeFile?.name || "MISSING",
              "| experience =", (storageState.profile?.experience || []).length,
              "| overrides =", JSON.stringify(storageState.overrides || {}).slice(0, 120));
  console.log("CONSOLE ERRORS:", JSON.stringify(consoleErrors));
  console.log("REPORT:", await sw.evaluate(() => self.__lastReport || "none"));
  console.log("FILE-OVERRIDE SAFE: resume still", await page.locator("#cv").evaluate((el) => el.files?.[0]?.name || "none"));

  // 4c. add + delete buttons work
  await options2.click("text=+ Add company");
  const afterAdd = await options2.locator(".exp-entry").count();
  await options2.locator(".exp-entry").last().locator("button.danger").click();
  const afterDelete = await options2.locator(".exp-entry").count();
  console.log("ADD/DELETE:", afterAdd, "→", afterDelete);
  const buttonsOk = afterAdd === expCount + 1 && afterDelete === expCount;

  // 5. manual editing must be respected — type custom values, wait through
  //    several auto-scan cycles, verify they are NOT overwritten
  await page.locator("#em").click();
  await page.locator("#em").fill("my-own-edit@gmail.com");
  await page.locator("#city").click();
  await page.locator("#city").fill("My Own City");
  await page.waitForTimeout(6000); // multiple SPA-scan cycles
  const manual = await page.evaluate(() => ({
    em: document.querySelector("#em").value,
    city: document.querySelector("#city").value,
  }));
  console.log("MANUAL EDIT KEPT:", JSON.stringify(manual));

  // 6. HPE-style page: repeated label-only fields must map to entries in order
  await page.goto("http://localhost:8891/hpe");
  await page.waitForTimeout(2000);
  await sw.evaluate(() =>
    chrome.tabs.query({ url: "http://localhost:8891/hpe" }).then(([tab]) =>
      chrome.tabs.sendMessage(tab.id, { type: "FILL_NOW" })
    )
  );
  await page.waitForTimeout(1500);
  const hpe = await page.evaluate(() => ({
    c1: document.querySelectorAll('.exp input[aria-label="Company"]')[0].value,
    t1: document.querySelectorAll('.exp input[aria-label="Job title"]')[0].value,
    c2: document.querySelectorAll('.exp input[aria-label="Company"]')[1].value,
    t2: document.querySelectorAll('.exp input[aria-label="Job title"]')[1].value,
  }));
  console.log("CONSOLE ERRORS:", JSON.stringify(consoleErrors));
  console.log("REPORT:", await sw.evaluate(() => self.__lastReport || "none"));
  console.log("HPE STYLE:", JSON.stringify(hpe));
  // the learning step (4b) replaced the seed with the real resume's experience:
  // entry1 = Infogain Technologies | Consultant, entry2 = Jazeera | Sr Backend Developer
  const hpeOk =
    hpe.c1 === "Infogain Technologies" && hpe.t1 === "Consultant" &&
    hpe.c2 === "Jazeera Technologies" && hpe.t2 === "Sr Backend Developer";
  const manualOk = manual.em === "my-own-edit@gmail.com" && manual.city === "My Own City";

  const pass =
    (typeof buttonsOk === "undefined" || buttonsOk) && (typeof hpeOk === "undefined" || hpeOk) &&
    manualOk &&
    got.fn === "Mujtaba" && got.ln === "Hussain Joo" &&
    got.em === "mujtabahussainjookol01@gmail.com" && got.ph.includes("7032714738") &&
    got.city === "Hyderabad" && got.li.includes("linkedin.com") &&
    got.sk.includes("fastapi") && got.ab.length > 10 && got.consent && got.resume === "Mujtaba_Resume.pdf" &&
    got.cc === "2" && got.c1 === "TechCorp Solutions" && got.t1 === "Senior AI Engineer" &&
    got.c2 === "Innovate Labs" && got.t2 === "Software Engineer" &&
    got.c3 === "" && got.cur1 === true && got.dpm === "1" && got.dpy === "2020" &&
    got.honeypot === "" && got.privacy === true &&
    got.pw === "Mujtaba#1989" && got.pwv === "Mujtaba#1989" &&
    got.gd === "Male" &&
    got.siEmail === "mujtabahussainjookol01@gmail.com" && got.siPw === "Mujtaba#1989";

  const fileErr = consoleErrors.filter((e) => /accepts a filename/i.test(e));
  console.log("FILE-INPUT ERRORS:", fileErr.length ? fileErr : "none");
  console.log(pass && fileErr.length === 0 ? "E2E TEST PASSED ✓" : "E2E TEST FAILED ✗");
  await context.close();
  server.close();
  process.exit(pass ? 0 : 1);
}

main().catch((e) => {
  console.error("TEST ERROR:", e);
  process.exit(1);
});
