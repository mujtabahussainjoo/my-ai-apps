/* AutoApply AI — content script: reads the open tab, classifies form fields,
 * and fills them from the profile learned from the user's resume.
 *
 * Guarantees:
 * - Never touches a field the user has typed into (trusted input events).
 * - Never overwrites a non-empty field in auto mode.
 * - Never re-ticks a checkbox the user unchecked; auto mode leaves all
 *   checkboxes alone (consent boxes only ticked on manual fill).
 * - Self-fill mutations don't re-trigger scans (suppression window).
 * - Auto-advance only when the current page has no empty required fields,
 *   and only once per URL. */

(() => {
  "use strict";

  if (window.__autoapplyInjected) return;
  window.__autoapplyInjected = true;

  let scanTimer = null;
  let suppressUntil = 0;
  let lastControlsSig = null;
  let lastPageUrl = location.href;
  let lastAutoAdvance = 0;
  const userEdited = new WeakSet();

  /* ---------- profile-key dictionaries ---------- */

  const WORKDAY_MAP = {
    legalnamesection_firstname: "firstName",
    legalnamesection_lastname: "lastName",
    legalnamesection_middlename: null,
    email: "email",
    phone: "phone",
    phonenumber: "phone",
    phone_devicetypeid: "phoneDeviceType",
    phonedevicetypeid: "phoneDeviceType",
    referralsource: "referral",
    howdidyouhearaboutus: "referral",
    location: "location",
    location_country: "country",
    location_city: "city",
    location_state: "state",
    location_postalcode: "zip",
    location_address1: "address",
    location_address2: "address2",
    linkedin: "linkedin",
    linkedinurl: "linkedin",
    website: "website",
    caregiverexperiences: "yearsExperience",
    countrycode: "countryCode",
    phonecountrycode: "countryCode",
    countrydialcode: "countryCode",
    phonenocountrycode: "countryCode",
    // Workday "My Experience" repeating entries
    experiencesection_companyname: "companyEntry",
    experiencesection_jobtitle: "titleEntry",
    companyname: "companyEntry",
    employername: "companyEntry",
    jobstartdate: "startDateEntry",
    jobenddate: "endDateEntry",
    monthvalue: "monthEntry",
    yearvalue: "yearEntry",
    password: "password",
    verifypassword: "passwordConfirm",
    passwordconfirm: "passwordConfirm",
    signupdetails_password: "password",
    signupdetails_confirmpassword: "passwordConfirm",
  };

  const KEYWORDS = [
    // specific full-question matches FIRST — they must beat the generic
    // company/country/phone regexes further down
    ["phoneDeviceType", /\b(phone[\s_-]?device[\s_-]?type|device[\s_-]?type)\b/i],
    ["workedWithCompany", /\b(currently\s+or\s+have\s+you\s+previously|have\s+you\s+previously\s+worked|previously\s+worked\s+with|worked\s+with\s+[\s\S]{0,60}?\s+in\s+any\s+of\s+the\s+following)\b/i],
    ["sponsorship", /\b((?:require|need)s?\s+(?:support|sponsorship)|support\s+to\s+(?:obtain|maintain)|maintain\s+(?:my\s+)?work\s+authorization)\b/i],
    ["workAuthorization", /\b(legally\s+authoriz|authoriz\w*\s+to\s+work|right\s+to\s+work|eligible\s+to\s+work|work\s+authorization)\b/i],
    ["referral", /\b(how\s+did\s+you\s+hear|hear\s+about\s+us)\b/i],
    ["noticePeriod", /\b(notice\s*period|serving\s*notice|notice\s*days)\b/i],
    ["firstName", /\b(first[\s_-]?name|given[\s_-]?name|fname)\b/i],
    ["lastName", /\b(last[\s_-]?name|surname|family[\s_-]?name|lname)\b/i],
    ["fullName", /\b(full[\s_-]?name|your[\s_-]?name|candidate[\s_-]?name)\b/i],
    ["email", /\b(e[\s_-]?mail)\b/i],
    ["phone", /\b(phone|mobile|cell|telephone|contact[\s_-]?number)\b/i],
    ["countryCode", /\b(country[\s_-]?(phone[\s_-]?)?(code|dial)|phone[\s_-]?country|calling[\s_-]?code|isd[\s_-]?code)\b/i],
    ["gender", /\bgender\b/i],
    ["companiesCount", /\bhow\s*many\s*(companies|employers|organizations|organisation)/i],
    ["companyEntry", /\b(employer|company|organization|organisation)[\s_-]?(name)?\b(?![\s_-]*(type|category))/i],
    ["startDateEntry", /\b(start[\s_-]?(date|from)|from[\s_-]?date|employed[\s_-]?from)\b/i],
    ["endDateEntry", /\b(end[\s_-]?date|to[\s_-]?date|employed[\s_-]?(to|until)|leaving[\s_-]?date)\b/i],
    ["address", /\b(address|street|address[\s_-]?line[\s_-]?1|address1)\b/i],
    ["address2", /\b(address[\s_-]?line[\s_-]?2|address2|apartment|apt)\b/i],
    ["city", /\b(city|town|municipality)\b/i],
    ["state", /\b(state|province|region)\b/i],
    ["zip", /\b(zip|postal|postcode|pin[\s_-]?code)\b/i],
    ["country", /\bcountry\b/i],
    ["linkedin", /\b(linked[\s_-]?in)\b/i],
    ["website", /\b(website|portfolio|github|blog|personal[\s_-]?site)\b/i],
    ["yearsExperience", /\b(years?[\s_-]?(of[\s_-]?)?(experience|exp)|total[\s_-]?experience)\b/i],
    ["currentTitle", /\b(current|most[\s_-]?recent|latest)[\s_-]?(job[\s_-]?|position[\s_-]?|)(title|position|role)\b/i],
    ["currentCompany", /\b(current|most[\s_-]?recent|latest)[\s_-]?(company|employer|organization)\b/i],
    ["currentCtc", /\b(current|present|existing)[\s_-]?(ctc|salary|compensation|package|pay|drawn)\b/i],
    ["currentTitle", /\b(job[\s_-]?title|position|designation)\b/i],
    ["currentCompany", /\b(company|employer)\b/i],
    ["salaryExpected", /\b(expected|desired|minimum)[\s_-]?(ctc|salary|compensation|pay|wage)\b/i],
    ["salaryExpected", /\b(expected[\s_-]?pay|pay[\s_-]?expectation)\b/i],
    ["workAuthorization", /\b(work[\s_-]?authoriz|legally[\s_-]?authoriz|right[\s_-]?to[\s_-]?work|eligible[\s_-]?to[\s_-]?work)\b/i],
    ["sponsorship", /\b(sponsor|visa[\s_-]?sponsor|require[\s_-]?sponsor)\b/i],
    ["startDate", /\b(start[\s_-]?date|available[\s_-]?(from|date)|earliest[\s_-]?start)\b/i],
    ["summary", /\b(cover[\s_-]?letter|why[\s_-]?(do|are|should)|tell[\s_-]?us[\s_-]?about|summary|objective|about[\s_-]?yourself|additional[\s_-]?information)\b/i],
    ["skills", /\b(skills?|technologies|competenc|tech[\s_-]?stack|tools)\b/i],
    ["referral", /\b(how[\s_-]?did[\s_-]?you[\s_-]?hear|referral|source)\b/i],
    ["referredBy", /\b(referred[\s_-]?by|employee[\s_-]?name)\b/i],
    ["passwordConfirm", /\b(verify[\s_-]?(new[\s_-]?)?password|confirm[\s_-]?password|reenter[\s_-]?password|re-type[\s_-]?password)\b/i],
    ["password", /\b(password|create[\s_-]?password)\b/i],
  ];

  const CHOICE_HINTS = {
    workAuthorization: /\b(authoriz|right to work|eligible|legally)/i,
    sponsorship: /\bsponsor/i,
    startDate: /\b(start|available|notice)/i,
    referral: /\b(hear|referral|source)/i,
    workedWithCompany: /\b(worked|previously|employee|candidate|alumni)/i,
  };

  // Yes/No-style questions whose profile answer is "Yes"/"No"
  const YES_NO_KEYS = new Set(["workAuthorization", "sponsorship", "workedWithCompany"]);
  // dropdown/radio questions whose choice the user can teach by picking once
  const CHOICE_KEYS = new Set([
    "referral", "phoneDeviceType", "workAuthorization", "sponsorship",
    "workedWithCompany", "gender", "country", "countryCode", "yearsExperience",
  ]);

  const SENSITIVE = /\b(race|ethnic|veteran|disabilit|orientation|pregnan|age\b|date of birth|birth[\s_-]?date|dob)\b/i;
  const CONSENT = /\b(consent|agree|accept|privacy|terms|policy|authoriz.*contact|allow)/i;
  const RESUME_HINT = /\b(resume|cv|curriculum)\b/i;

  /* ---------- helpers ---------- */

  const send = (msg) => chrome.runtime.sendMessage(msg).catch(() => {});

  function fieldSignature(el) {
    const label = (el.labels?.[0]?.textContent || el.getAttribute("aria-label") || "").trim().slice(0, 60);
    return [el.id, el.name, label].filter(Boolean).join("|") || el.tagName;
  }

  function labelText(el) {
    if (el.labels && el.labels[0]) return el.labels[0].textContent.trim();
    const byFor = el.id && document.querySelector(`label[for='${CSS.escape(el.id)}']`);
    if (byFor) return byFor.textContent.trim();
    const aria = el.getAttribute("aria-label");
    if (aria) return aria.trim();
    const wrap = el.closest("label");
    if (wrap) return wrap.textContent.trim();
    const parent = el.closest("div, section, li, p");
    if (parent) {
      const heading = parent.querySelector("h1,h2,h3,h4,h5,h6,label,span,p");
      if (heading && heading !== el) return heading.textContent.trim();
    }
    return "";
  }

  // Radios carry only "Yes"/"No" as their own label — the actual question text
  // lives in the surrounding container. Climb a few parent levels and test the
  // question text against KEYWORDS.
  function radioQuestionKey(el) {
    let node = el;
    for (let i = 0; i < 4 && node; i++) {
      node = node.parentElement;
      if (!node) break;
      const t = (node.textContent || "").replace(/\s+/g, " ").trim();
      if (t.length < 25) continue;
      if (t.length > 400) break;
      for (const [key, rx] of KEYWORDS) if (rx.test(t)) return key;
      break;
    }
    return undefined;
  }

  function classify(el) {
    const auto = (el.getAttribute("data-automation-id") || "").toLowerCase();
    const id = (el.id || "").toLowerCase();
    const name = (el.name || "").toLowerCase();
    const ph = (el.getAttribute("placeholder") || "").toLowerCase();
    const ac = (el.getAttribute("autocomplete") || "").toLowerCase();
    const label = labelText(el).toLowerCase();
    const blob = `${id} ${name} ${ph} ${label} ${auto}`;

    // honeypot anti-bot fields — NEVER fill these (silent submit rejection)
    if (/^beecatcher$/.test(id) || /^beecatcher$/.test(name) || /for robots|do not (enter|fill)/i.test(blob)) {
      return null;
    }

    const AC_MAP = {
      "given-name": "firstName", "family-name": "lastName", name: "fullName",
      email: "email", tel: "phone", "tel-national": "phone",
      "address-line1": "address", "address-line2": "address2",
      "address-level2": "city", "address-level1": "state",
      "postal-code": "zip", country: "country", url: "website",
      organization: "currentCompany", "organization-title": "currentTitle",
    };
    if (AC_MAP[ac]) return AC_MAP[ac];

    let wKey = WORKDAY_MAP[auto] || WORKDAY_MAP[id];
    if (wKey !== undefined) return wKey;
    if (auto || id) {
      const stripped = (auto || id).replace(/^[a-z0-9]+_/i, "").replace(/[_-]?input$/i, "").toLowerCase();
      if (stripped in WORKDAY_MAP) return WORKDAY_MAP[stripped];
      for (const [key, rx] of KEYWORDS) if (rx.test(stripped)) return key;
    }

    if (SENSITIVE.test(blob)) return null;

    for (const [key, rx] of KEYWORDS) if (rx.test(blob)) return key;
    return undefined;
  }

  function setNativeValue(el, value) {
    if (el.type === "file") return; // file inputs only accept the empty string
    suppressUntil = Date.now() + 1000; // our own mutation — don't rescan
    const proto = el.tagName === "TEXTAREA" ? HTMLTextAreaElement.prototype : HTMLInputElement.prototype;
    const setter = Object.getOwnPropertyDescriptor(proto, "value")?.set;
    if (setter) setter.call(el, value);
    else el.value = value;
    el.dispatchEvent(new Event("input", { bubbles: true }));
    el.dispatchEvent(new Event("change", { bubbles: true }));
  }

  function pickOption(select, key, value) {
    const options = Array.from(select.options).map((o) => ({ o, t: o.text.trim(), v: o.value.trim() }));
    const usable = options.filter((x) => x.v && !/select|choose|please|pick|--/i.test(x.t));

    if (key === "yearsExperience") {
      const yrs = parseInt(value, 10);
      if (!isNaN(yrs)) {
        for (const x of usable) {
          const nums = (x.t.match(/\d+/g) || []).map(Number);
          if (nums.length === 1 && (x.t.includes("+") || x.t.includes("more") ? yrs >= nums[0] : yrs === nums[0]))
            return x.o;
          if (nums.length >= 2 && yrs >= nums[0] && yrs <= nums[nums.length - 1]) return x.o;
        }
        const open = usable.filter((x) => x.t.includes("+"));
        if (open.length) return open[open.length - 1].o;
      }
      return null;
    }

    // Notice period: options like "Immediate", "15 days", "1 month", "60 days" —
    // normalize every option to days and match the requested number
    if (key === "noticePeriod") {
      const days = parseInt(value, 10);
      if (!isNaN(days)) {
        const optDays = (t) => {
          const m = t.match(/(\d+)\s*(day|month|week|year|yr)/i);
          if (!m) return /immediate|now/i.test(t) ? 0 : null;
          const n = Number(m[1]);
          const u = m[2].toLowerCase();
          if (u.startsWith("month")) return n * 30;
          if (u.startsWith("week")) return n * 7;
          if (u.startsWith("yr") || u.startsWith("year")) return n * 365;
          return n;
        };
        const norm = usable.map((x) => ({ o: x.o, t: x.t, d: optDays(x.t.toLowerCase()) })).filter((x) => x.d !== null);
        const exact = norm.find((x) => x.d === days && !/less|more|over|under/i.test(x.t)) ||
                      norm.find((x) => x.d === days);
        if (exact) return exact.o;
        const close = norm.filter((x) => x.d >= days).sort((a, b) => a.d - b.d)[0];
        if (close) return close.o;
        const open = norm.filter((x) => x.d < days).sort((a, b) => b.d - a.d)[0];
        if (open) return open.o;
      }
      const lower = (value || "").toLowerCase();
      const partial = usable.find((x) => x.t.toLowerCase().includes(lower) || lower.includes(x.t.toLowerCase()));
      return partial ? partial.o : null;
    }

    // exact / partial text match first — learned & profile answers are option
    // texts (e.g. "Social Media : LinkedIn", "Mobile", "Yes", "No")
    const lower = (value || "").toLowerCase();
    if (lower) {
      const exact = usable.find((x) => x.t.toLowerCase() === lower);
      if (exact) return exact.o;
      // prefer the most specific option: one that contains the full value,
      // else the longest option contained in the value
      const containing = usable.find((x) => x.t.toLowerCase().includes(lower));
      if (containing) return containing.o;
      const contained = usable.filter((x) => lower.includes(x.t.toLowerCase()));
      if (contained.length) return contained.reduce((a, b) => (b.t.length > a.t.length ? b : a)).o;
    }
    // yes/no fallback for questions whose answer is a plain Yes/No
    const hint = CHOICE_HINTS[key];
    if (hint) {
      const yes = /^y/i.test(value || "");
      const yesOpt = usable.find((x) => /^(yes|y)\b/i.test(x.t));
      const noOpt = usable.find((x) => /^(no|n)\b/i.test(x.t));
      if (yes && yesOpt) return yesOpt.o;
      if (!yes && noOpt) return noOpt.o;
      const kw = usable.find((x) => hint.test(x.t));
      if (kw) return kw.o;
    }
    return null;
  }

  const MONTH_NAMES = { 1: "January", 2: "February", 3: "March", 4: "April", 5: "May", 6: "June", 7: "July", 8: "August", 9: "September", 10: "October", 11: "November", 12: "December" };
  const MONTH_NAMES_NUM = { January: 1, February: 2, March: 3, April: 4, May: 5, June: 6, July: 7, August: 8, September: 9, October: 10, November: 11, December: 12 };

  function pickOptionByName(select, text) {
    const t = text.toLowerCase();
    return (
      Array.from(select.options).find((o) => o.text.trim().toLowerCase() === t) ||
      Array.from(select.options).find((o) => o.text.trim().toLowerCase().startsWith(t)) ||
      null
    );
  }

  // Yes/No radio groups: pick the radio whose label matches the answer.
  // Auto mode never overrides a group that already has a selection.
  function fillRadioGroup(anyRadio, value, report, isAuto) {
    const group = anyRadio.name
      ? Array.from(document.querySelectorAll(`input[type='radio'][name='${CSS.escape(anyRadio.name)}']`))
      : [anyRadio];
    if (group.some((r) => r.checked) && isAuto) return;
    const yes = /^y/i.test(value);
    const target = group.find((r) => {
      const lab = (
        (r.labels?.[0]?.textContent || labelText(r) || r.getAttribute("aria-label") || "") + " " + r.value
      ).trim().toLowerCase();
      return yes ? /^(yes|y)\b/i.test(lab) : /^(no|n)\b/i.test(lab);
    });
    if (target && !target.checked) {
      suppressUntil = Date.now() + 1000;
      target.click();
      report.filled.push(target === anyRadio ? anyRadio.getAttribute("data-automation-id") || "radio" : "radio-group");
      mark(target);
    }
  }

  function mark(el) {
    el.classList.add("autoapply-filled");
    setTimeout(() => el.classList.remove("autoapply-filled"), 2500);
  }

  function fillText(el, str, report, label) {
    if (el.type === "file" || el.disabled || el.readOnly || !str || el.value === str) return false;
    setNativeValue(el, str);
    report.filled.push(label);
    mark(el);
    return true;
  }

  async function attachResume(fileInput, report) {
    try {
      if (fileInput.dataset.autoapplyAttached) return true;
      const { resumeFile } = await chrome.storage.local.get("resumeFile");
      if (!resumeFile?.dataBase64) return false;
      const bytes = Uint8Array.from(atob(resumeFile.dataBase64), (c) => c.charCodeAt(0));
      const file = new File([bytes], resumeFile.name || "resume.pdf", { type: resumeFile.type || "application/pdf" });
      const dt = new DataTransfer();
      dt.items.add(file);
      fileInput.files = dt.files;
      suppressUntil = Date.now() + 1000;
      // The page's own widget handler often resets `input.value` after a file
      // is chosen — that throws on file inputs ("accepts a filename...").
      // Neuter the setter from the MAIN world (content-script-world patches
      // are invisible to the page) before dispatching the change event.
      await send({ type: "PATCH_FILE_INPUTS" });
      try {
        fileInput.dispatchEvent(new Event("change", { bubbles: true }));
      } catch (e) {
        report.errors.push("attach: " + e.message);
      }
      fileInput.dataset.autoapplyAttached = "1";
      report.uploaded = resumeFile.name;
      mark(fileInput);
      // Some widgets need an explicit Upload/Save click after choosing a file.
      const section = fileInput.closest("form, fieldset, section, div[data-automation-id], li");
      const uploadBtn = section
        ? Array.from(section.querySelectorAll("button")).find(
            (b) => /^(upload|save|add|done|attach)$/i.test((b.textContent || "").trim()) && b.offsetParent !== null && !b.disabled
          )
        : null;
      if (uploadBtn) {
        setTimeout(() => {
          suppressUntil = Date.now() + 1000;
          uploadBtn.click();
        }, 800);
      }
      return true;
    } catch (e) {
      report.errors.push("resume upload: " + e.message);
      return false;
    }
  }

  function isBlank(el) {
    return !el.value || (typeof el.value === "string" && !el.value.trim());
  }

  function requiredControlsEmpty() {
    const els = document.querySelectorAll("input, textarea, select");
    for (const el of els) {
      if (!el.required && !el.getAttribute("aria-required")) continue;
      if (["hidden", "submit", "button", "checkbox", "radio", "file"].includes((el.type || "").toLowerCase())) continue;
      if (el.offsetParent === null) continue; // hidden
      if (isBlank(el)) return true;
    }
    return false;
  }

  /* ---------- main scan & fill ---------- */

  const ENTRY_KEYS = {
    companyEntry: "company",
    titleEntry: "title",
    startDateEntry: "startDate",
    endDateEntry: "endDate",
  };

  // Index of this field among all identical fields on the page — stable
  // across rescans (per-scan counters would refill everything with entry #1).
  function indexOfAmong(el) {
    const autoId = el.getAttribute("data-automation-id");
    if (!autoId) return null;
    const all = Array.from(document.querySelectorAll(`[data-automation-id='${autoId}']`));
    return all.indexOf(el);
  }

  async function runFill(trigger) {
    const { profile = {}, settings = {}, learnedMappings = {}, overrides = {}, learnedChoices = {} } =
      await chrome.storage.local.get(["profile", "settings", "learnedMappings", "overrides", "learnedChoices"]);
    const enabled = settings.enabled !== false;
    const report = { trigger, filled: [], uploaded: null, errors: [], advanced: false, submitted: false };
    const experience = Array.isArray(profile.experience) ? profile.experience : [];

    if (!enabled && trigger !== "manual") return;

    // user is actively working on the form — back off completely
    const active = document.activeElement;
    if (trigger === "auto" && active && active.matches?.("input, textarea, select") &&
        (active.type || "").toLowerCase() !== "file") {
      return;
    }

    if (location.href !== lastPageUrl) {
      lastPageUrl = location.href;
      lastControlsSig = null;
    }

    let controls;
    try {
      controls = Array.from(document.querySelectorAll("input, textarea, select")).filter(
        (el) => !["hidden", "submit", "button", "image"].includes((el.type || "").toLowerCase())
      );
    } catch {
      return;
    }
    const isAuto = trigger === "auto";

    // classify every control ONCE — entry fields are then indexed by their
    // position among same-classified fields (stable across rescans)
    const keyOf = new Map();
    for (const el of controls) {
      let k = classify(el);
      if (k === undefined) k = learnedMappings[fieldSignature(el)];
      keyOf.set(el, k);
    }
    // Repeated company/title/date fields = experience-entry blocks (e.g. HPE/
    // Workday "My experience" with several identical blocks). Single
    // occurrences keep their regular profile key.
    const REPEAT_TO_ENTRY = {
      currentCompany: "companyEntry",
      currentTitle: "titleEntry",
      startDate: "startDateEntry",
      endDate: "endDateEntry",
    };
    for (const [single, entry] of Object.entries(REPEAT_TO_ENTRY)) {
      const matches = controls.filter((c) => keyOf.get(c) === single);
      if (matches.length > 1) for (const c of matches) keyOf.set(c, entry);
    }
    const sameKeyIndex = (el, key) => {
      let idx = 0;
      for (const c of controls) {
        if (c === el) break;
        if (keyOf.get(c) === key) idx++;
      }
      return idx;
    };

    for (const el of controls) {
      try {
        // 1. never touch anything the user typed into
        if (userEdited.has(el)) continue;

        // anti-bot honeypot — filling it makes Workday silently reject the form
        const autoId = (el.getAttribute("data-automation-id") || "").toLowerCase();
        if (autoId === "beecatcher" || /for robots|do not (enter|fill)/i.test(fieldSignature(el))) {
          continue;
        }

        const sig = fieldSignature(el);

        // 2. resume file inputs — attach the saved resume automatically
        if (el.type === "file") {
          const accept = (el.getAttribute("accept") || "").toLowerCase();
          const meta = `${sig} ${el.getAttribute("data-automation-id") || ""} ${el.name || ""} ${accept}`.toLowerCase();
          const looksLikeResume =
            RESUME_HINT.test(meta) ||
            /upload|attach|document|\bfile\b/.test(meta) ||
            /\.pdf|\.doc|application\/pdf/.test(accept);
          const fileInputs = document.querySelectorAll("input[type='file']");
          const onlyFileInput = fileInputs.length === 1;
          if (looksLikeResume || onlyFileInput) {
            await attachResume(el, report);
          }
          continue;
        }

        // 3. checkboxes: consent-like boxes are ticked on manual fill, and in
        //    auto mode only when required (they gate submission)
        if (el.type === "checkbox") {
          const isConsent = !SENSITIVE.test(sig) && CONSENT.test(sig);
          const gated = el.required || el.getAttribute("aria-required") === "true";
          if (!el.checked && !SENSITIVE.test(sig) && isConsent && (!isAuto || gated)) {
            suppressUntil = Date.now() + 1000;
            el.click();
            report.filled.push("consent");
            mark(el);
          }
          continue;
        }
        if (el.type === "radio") {
          // Yes/No-style radio groups (legal authorization, sponsorship,
          // "worked with company before") — fill from learned choice/profile
          const rKey = radioQuestionKey(el) ?? keyOf.get(el);
          if (rKey && (YES_NO_KEYS.has(rKey) || CHOICE_KEYS.has(rKey))) {
            const value = String(learnedChoices[rKey] ?? profile[rKey] ?? "").trim();
            if (value) fillRadioGroup(el, value, report, isAuto);
          }
          continue;
        }

        const key = keyOf.get(el);

        // 4. user-corrected exact values win — but only when this signature is
        // unique on the page (repeated entry fields must use entry data)
        const isEntryKey = key && ENTRY_KEYS[key];
        if (
          !isEntryKey &&
          (el.tagName === "INPUT" || el.tagName === "TEXTAREA") &&
          el.type !== "file" &&
          overrides[sig] &&
          controls.filter((c) => fieldSignature(c) === sig).length === 1
        ) {
          if (isBlank(el)) {
            fillText(el, overrides[sig], report, "override");
          }
          continue;
        }

        if (!key) continue;

        // 5. in auto mode only fill EMPTY fields; in manual mode also allow
        //    overwriting fields that still hold the previously auto-filled value
        const hasValue = !isBlank(el);
        if (hasValue && (isAuto || !el.classList.contains("autoapply-filled"))) continue;
        if (userEdited.has(el)) continue;

        if (el.tagName === "SELECT") {
          // month/year dropdown pairs of the Workday experience section:
          // DOM order alternates start/end — Nth pair belongs to entry N
          if (key === "monthEntry" || key === "yearEntry") {
            const wrap = el.closest("div, section, li");
            if (wrap && wrap.querySelector("input[readonly]")) continue; // picker branch handles it
            const idx = sameKeyIndex(el, key);
            const part = idx % 2 === 0 ? "startDate" : "endDate";
            const entry = experience[Math.floor(idx / 2)] || {};
            const raw = entry[part] || "";
            let value = raw;
            if (key === "monthEntry") {
              const mm = raw.match(/^(\d{2})\//);
              value = mm ? MONTH_NAMES[Number(mm[1])] : "";
            } else {
              value = raw.match(/(\d{4})/)?.[1] || (/present/i.test(raw) ? "" : raw);
            }
            const opt = value ? pickOptionByName(el, value) : null;
            if (opt && !opt.selected && (isBlank(el) || !isAuto)) {
              suppressUntil = Date.now() + 1000;
              el.value = opt.value;
              el.dispatchEvent(new Event("input", { bubbles: true }));
              el.dispatchEvent(new Event("change", { bubbles: true }));
              report.filled.push(`${key}${Math.floor(idx / 2) + 1}`);
              mark(el);
            }
            continue;
          }
          const opt = pickOption(el, key, learnedChoices[key] ?? profile[key] ?? "");
          if (opt && !opt.selected && (isBlank(el) || !isAuto)) {
            suppressUntil = Date.now() + 1000;
            el.value = opt.value;
            el.dispatchEvent(new Event("input", { bubbles: true }));
            el.dispatchEvent(new Event("change", { bubbles: true }));
            report.filled.push(key);
            mark(el);
          }
          continue;
        }

        // "How many companies have you worked for?" → from parsed resume
        if (key === "companiesCount") {
          const count = experience.length || profile.yearsExperience || null;
          if (count && isBlank(el)) {
            fillText(el, String(count), report, "companiesCount");
          }
          continue;
        }

        // repeating employer/title/date entries — the Nth field in DOM order
        // gets the Nth parsed entry
        if (ENTRY_KEYS[key]) {
          const idx = sameKeyIndex(el, key);
          const entry = experience[idx] || {};
          const val = entry[ENTRY_KEYS[key]] || "";
          if (!val) continue;

          // readonly datepicker inputs: fill sibling month/year selects instead
          if (el.readOnly) {
            const container = el.closest("[data-automation-id^='experienceSection'], .formField, fieldset, section") || el.parentElement;
            if (container) {
              const selects = Array.from(container.querySelectorAll("select")).filter((s) => s.offsetParent !== null);
              for (const sel of selects) {
                const opts = Array.from(sel.options).map((o) => o.text.trim());
                const isMonth = opts.some((t) => MONTH_NAMES_NUM[t] !== undefined);
                const isYear = opts.some((t) => /^20\d{2}$/.test(t));
                const raw = entry[ENTRY_KEYS[key]] || "";
                let want = null;
                if (isMonth) {
                  const mm = raw.match(/^(\d{2})\//);
                  want = mm ? MONTH_NAMES[Number(mm[1])] : null;
                } else if (isYear) {
                  want = raw.match(/(\d{4})/)?.[1] || null;
                }
                if (!want) continue;
                const optObj = Array.from(sel.options).find(
                  (o) => o.text.trim().toLowerCase() === want.toLowerCase()
                );
                if (optObj && sel.value !== optObj.value) {
                  suppressUntil = Date.now() + 1000;
                  sel.value = optObj.value;
                  sel.dispatchEvent(new Event("input", { bubbles: true }));
                  sel.dispatchEvent(new Event("change", { bubbles: true }));
                  report.filled.push(`${key}-picker`);
                  mark(sel);
                }
              }
            }
            continue;
          }

          if (isBlank(el) || !isAuto) {
            fillText(el, val, report, `${key}${idx + 1}`);
          }
          continue;
        }

        if (key === "fullName" && !profile.fullName) {
          const composed = [profile.firstName, profile.lastName].filter(Boolean).join(" ");
          if (composed) fillText(el, composed, report, "fullName");
          continue;
        }

        if (key === "skills" && Array.isArray(profile[key])) {
          const skills = [...new Map(profile[key].map((s) => [s.toLowerCase(), s])).values()].slice(0, 25);
          const isChipInput = /type to add|add skill|press enter/i.test(
            (el.getAttribute("placeholder") || "") + labelText(el)
          );
          if (isChipInput && !isBlank(el)) continue; // already has chips — leave alone
          if (isChipInput) {
            // chip/token inputs need one Enter per token
            for (const skill of skills) {
              setNativeValue(el, skill);
              el.dispatchEvent(
                new KeyboardEvent("keydown", { key: "Enter", code: "Enter", keyCode: 13, bubbles: true })
              );
              el.dispatchEvent(
                new KeyboardEvent("keyup", { key: "Enter", code: "Enter", keyCode: 13, bubbles: true })
              );
            }
            report.filled.push("skills");
            mark(el);
          } else {
            fillText(el, skills.join(", "), report, key);
          }
          continue;
        }
        const str = String(profile[key] ?? "");
        fillText(el, str, report, key);
      } catch (e) {
        report.errors.push(e.message);
      }
    }

    // Password reconciliation: browser password-generators/autofill often fill
    // password & verify fields with DIFFERENT values, and Workday silently
    // refuses account creation on a mismatch. Force-sync to profile password.
    if (profile.password) {
      const pwFields = controls.filter((el) => {
        if (el.type !== "password") return false;
        const aid = (el.getAttribute("data-automation-id") || "").toLowerCase();
        const ac = (el.getAttribute("autocomplete") || "").toLowerCase();
        return aid.includes("password") || ac === "new-password";
      });
      for (const el of pwFields) {
        if (el.value !== profile.password) {
          userEdited.delete(el);
          setNativeValue(el, profile.password);
          report.filled.push("password-sync");
          mark(el);
        }
      }
    }

    // "I currently work here" checkboxes — tick for entries whose end is Present
    const presentCount = experience.filter((e) => /present/i.test(e.endDate || "")).length;
    if (presentCount) {
      const currentBoxes = Array.from(document.querySelectorAll("input[type='checkbox']")).filter((b) => {
        if (b.checked || b.disabled) return false;
        const label =
          (b.labels?.[0]?.textContent || "").trim() ||
          (b.getAttribute("aria-label") || "").trim() ||
          (b.closest("div, li, section")?.querySelector("label, span, h6, p")?.textContent || "").trim();
        return /current(ly)?\s*(work|i\s*work)|work(ing)?\s*here|present/i.test(label);
      });
      for (const b of currentBoxes.slice(0, presentCount)) {
        if (b.dataset.autoapplyCurrent) continue;
        b.dataset.autoapplyCurrent = "1";
        suppressUntil = Date.now() + 1000;
        b.click();
        report.filled.push("currently-working");
        mark(b);
      }
    }

    const didSomething = report.filled.length || report.uploaded;

    if (didSomething && trigger !== "auto") {
      // manual fill: advance/submit per settings
      maybeAdvance(settings, report, true);
    } else if (didSomething && settings.autoAdvance !== false) {
      // auto mode: advance only when every required field is filled, at most
      // once per 15s (SPA wizard steps often share the same URL)
      if (!requiredControlsEmpty() && Date.now() - lastAutoAdvance > 15_000) {
        lastAutoAdvance = Date.now();
        maybeAdvance(settings, report, false);
      }
    }

    if (didSomething || trigger === "manual") send({ type: "fillReport", report });
    if (didSomething || trigger === "manual") {
      try { showPanel(report); } catch { /* ignore */ }
    }
  }

  // Workday renders an invisible overlay (div[data-automation-id=click_filter],
  // role=button) over its primary buttons and routes clicks through it — the
  // real <button> beneath is aria-hidden. Click the overlay when present.
  function realClickTarget(btn) {
    if (!btn || !btn.parentElement) return btn;
    const overlay = btn.parentElement.querySelector("div[data-automation-id='click_filter']");
    return overlay || btn;
  }

  function submitViaForm(btn) {
    // React forms listen to the form's submit event — requestSubmit runs the
    // full native pipeline (validation + submit handler) with the submitter.
    try {
      const form = btn.closest("form");
      if (form) {
        form.requestSubmit(btn);
        return true;
      }
    } catch { /* fall through to click */ }
    return false;
  }

  function maybeAdvance(settings, report, allowSubmit) {
    const visible = (el) => el && el.offsetParent !== null && !el.disabled;

    const textButton = (rx) =>
      Array.from(document.querySelectorAll("button")).find((b) => {
        const t = (b.textContent || "").trim().toLowerCase();
        return rx.test(t) && visible(b);
      });

    const nextBtn =
      document.querySelector("button[data-automation-id='formSubmit'], button[data-automation-id='signInSubmitButton']") ||
      textButton(/^(next|continue|save and continue|save & continue|sign in)$/);

    const submitBtn =
      document.querySelector("button[data-automation-id='submit']") ||
      textButton(/^submit( application)?$/);

    if (visible(nextBtn) && nextBtn !== submitBtn) {
      if (!submitViaForm(nextBtn)) realClickTarget(nextBtn).click();
      report.advanced = true;
    } else if (allowSubmit && settings.autoSubmit && visible(submitBtn)) {
      if (!submitViaForm(submitBtn)) realClickTarget(submitBtn).click();
      report.submitted = true;
    } else if (allowSubmit && visible(nextBtn)) {
      if (!submitViaForm(nextBtn)) realClickTarget(nextBtn).click();
      report.advanced = true;
    }
  }

  /* ---------- learn from user corrections (trusted events only) ---------- */

  document.addEventListener(
    "input",
    (e) => {
      if (!e.isTrusted) return;
      const el = e.target;
      if (!el || !el.matches || !["INPUT", "TEXTAREA", "SELECT"].includes(el.tagName)) return;
      userEdited.add(el);
    },
    true
  );

  document.addEventListener(
    "change",
    (e) => {
      if (!e.isTrusted) return;
      const el = e.target;
      if (!el || !el.matches || !["INPUT", "TEXTAREA", "SELECT"].includes(el.tagName)) return;
      userEdited.add(el);
      if (el.type === "file") return; // never store fakepath values as overrides
      const sig = fieldSignature(el);

      // capture the human-readable answer (option text / radio label), not the
      // raw value — option values are unstable across job portals
      let value = (el.value || "").trim();
      if (el.tagName === "SELECT") value = el.selectedOptions?.[0]?.textContent.trim() || value;
      if (el.type === "radio") {
        if (!el.checked) return; // only the newly selected radio
        value = (el.labels?.[0]?.textContent || labelText(el) || "").trim() || value;
      }

      // learn which option the user chose for known choice questions — reused
      // on every future form, regardless of field signature
      const key = el.type === "radio" ? radioQuestionKey(el) : classify(el);
      if (key && CHOICE_KEYS.has(key) && value) {
        chrome.storage.local.get(["learnedChoices"], ({ learnedChoices = {} }) => {
          learnedChoices[key] = value;
          chrome.storage.local.set({ learnedChoices });
        });
        if (sig && !/^(input|textarea|select)$/i.test(sig)) {
          chrome.storage.local.get(["learnedMappings"], ({ learnedMappings = {} }) => {
            learnedMappings[sig] = key;
            chrome.storage.local.set({ learnedMappings });
          });
        }
      }

      if (!el.id && !el.name) return; // ambiguous repeated field — can't override safely
      if (!sig || !value) return;
      // skip if multiple fields share this signature (repeated entry blocks)
      if (el.name) {
        const same = document.querySelectorAll(`input[name='${el.name}'], textarea[name='${el.name}']`).length;
        if (same > 1) return;
      }
      chrome.storage.local.get(["overrides", "learnedMappings", "profile"], ({ overrides = {}, learnedMappings = {}, profile = {} }) => {
        for (const [key, val] of Object.entries(profile)) {
          const vals = Array.isArray(val) ? val.map(String) : val != null ? [String(val)] : [];
          if (vals.some((v) => v.toLowerCase() === value.toLowerCase())) {
            learnedMappings[sig] = key;
            break;
          }
        }
        overrides[sig] = value;
        chrome.storage.local.set({ overrides, learnedMappings });
      });
    },
    true
  );

  /* ---------- on-page status panel ---------- */

  function missingRequired() {
    const missing = [];
    for (const el of document.querySelectorAll("input, textarea, select")) {
      const type = (el.type || "").toLowerCase();
      if (["hidden", "submit", "button", "image"].includes(type)) continue;
      if (!el.required && el.getAttribute("aria-required") !== "true") continue;
      if (el.offsetParent === null || el.disabled || el.readOnly) continue;
      if (type === "checkbox" || type === "radio") {
        if (!el.checked) missing.push(el.getAttribute("aria-label") || labelText(el) || "a checkbox");
        continue;
      }
      if (type === "file") {
        if (!el.files?.length) missing.push("resume/file upload");
        continue;
      }
      if (isBlank(el)) missing.push(labelText(el) || el.getAttribute("aria-label") || el.name || "a field");
    }
    return [...new Set(missing)].slice(0, 12);
  }

  function showPanel(report) {
    document.getElementById("autoapply-panel")?.remove();
    const missing = missingRequired();
    const panel = document.createElement("div");
    panel.id = "autoapply-panel";
    const filledList = [...new Set(report.filled || [])].join(", ") || "nothing new";
    panel.innerHTML = `
      <div class="aa-head">
        <strong>AutoApply AI</strong>
        <span class="aa-close" title="close">✕</span>
      </div>
      <div class="aa-row aa-ok">✓ Filled: ${filledList.replace(/</g, "&lt;")}</div>
      ${report.uploaded ? `<div class="aa-row aa-ok">📎 Attached: ${report.uploaded.replace(/</g, "&lt;")}</div>` : ""}
      ${missing.length
        ? `<div class="aa-row aa-warn">⛔ Still required (${missing.length}):<br>${missing.map((m) => "• " + m.replace(/</g, "&lt;")).join("<br>")}</div>`
        : `<div class="aa-row aa-ok">✅ All required fields filled — you can submit.</div>`}
      <div class="aa-actions">
        <button class="aa-btn" data-act="fill">⚡ Fill again</button>
        <button class="aa-btn" data-act="next">Next ▶</button>
      </div>`;
    document.documentElement.appendChild(panel);
    panel.querySelector(".aa-close").addEventListener("click", () => panel.remove());
    panel.querySelector('[data-act="fill"]').addEventListener("click", () => {
      runFill("manual");
      setTimeout(() => showPanel({ filled: [] }), 2500);
    });
    panel.querySelector('[data-act="next"]').addEventListener("click", () => {
      const btns = Array.from(document.querySelectorAll("button")).filter(
        (b) => /^(next|continue|save and continue|submit( application)?)$/i.test((b.textContent || "").trim()) &&
               b.offsetParent !== null && !b.disabled
      );
      const formSubmit = document.querySelector("button[data-automation-id='formSubmit'], button[data-automation-id='submit'], button[data-automation-id='createAccountSubmitButton']");
      const chosen = formSubmit || btns[0];
      if (chosen) {
        if (!submitViaForm(chosen)) realClickTarget(chosen).click();
        // surface any validation error the page shows after the attempt
        setTimeout(() => {
          const alerts = Array.from(document.querySelectorAll("[role='alert'], [class*='error'], [data-automation-id*='error']"))
            .map((e) => e.textContent.trim()).filter((t) => t && t.length < 200).slice(0, 4);
          if (alerts.length) {
            const row = panel.querySelector(".aa-warn") || document.createElement("div");
            row.className = "aa-row aa-warn";
            row.textContent = "Page says: " + alerts.join(" | ");
            if (!row.isConnected) panel.insertBefore(row, panel.querySelector(".aa-actions"));
          } else {
            setTimeout(() => panel.remove(), 400);
          }
        }, 2500);
      }
    });
    // dismiss as soon as the user interacts anywhere else on the page
    const dismiss = (e) => {
      if (!panel.contains(e.target)) {
        panel.remove();
        document.removeEventListener("pointerdown", dismiss, true);
      }
    };
    setTimeout(() => document.addEventListener("pointerdown", dismiss, true), 500);
    setTimeout(() => panel.remove(), 30000);
  }

  /* ---------- entry points ---------- */

  chrome.runtime.onMessage.addListener((msg, _sender, respond) => {
    if (msg.type === "PING") { respond({ ok: true }); return; }
    if (msg.type === "FILL_NOW") {
      runFill("manual").catch((e) => console.error("AutoApply:", e?.message || e));
      respond({ ok: true });
      return; // channel closed immediately — no dangling async response
    }
  });

  function controlsSignature() {
    const els = document.querySelectorAll("input, textarea, select");
    let s = els.length + ":";
    for (const el of els) s += `${el.id}${el.name}${el.type};`;
    return s;
  }

  function scheduleScan() {
    if (Date.now() < suppressUntil) return; // our own mutation — ignore
    clearTimeout(scanTimer);
    scanTimer = setTimeout(() => {
      if (Date.now() < suppressUntil) return;
      const sig = controlsSignature();
      if (sig === lastControlsSig) return; // nothing new appeared
      lastControlsSig = sig;
      runFill("auto");
    }, 1200);
  }

  const observer = new MutationObserver(scheduleScan);
  const startObserver = () =>
    chrome.storage.local.get("settings", ({ settings = {} }) => {
      if (settings.enabled !== false && settings.autoFillOnLoad !== false) {
        observer.observe(document.documentElement, { childList: true, subtree: true });
        runFill("auto");
      }
    });
  startObserver();
})();
