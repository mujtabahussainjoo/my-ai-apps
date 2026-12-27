/* AutoApply AI — options page: resume upload/parsing + profile management */

const $ = (id) => document.getElementById(id);

const PROFILE_FIELDS = [
  ["fullName", "Full Name", "text", "full"],
  ["firstName", "First Name"],
  ["lastName", "Last Name"],
  ["email", "Email", "email"],
  ["phone", "Phone", "tel"],
  ["countryCode", "Country Phone Code (e.g. +91)"],
  ["address", "Street Address", "text", "full"],
  ["address2", "Address Line 2", "text"],
  ["city", "City"],
  ["state", "State / Province"],
  ["zip", "ZIP / Postal Code"],
  ["country", "Country"],
  ["linkedin", "LinkedIn URL", "url"],
  ["website", "Website / GitHub", "url"],
  ["yearsExperience", "Years of Experience", "number"],
  ["currentTitle", "Current Job Title"],
  ["currentCompany", "Current Company"],
  ["currentCtc", "Current CTC / Salary"],
  ["salaryExpected", "Expected Salary (e.g. Yes/No answers use dropdowns)", "text"],
  ["workAuthorization", "Legally authorized to work? (e.g. Yes)", "text"],
  ["sponsorship", "Need support/sponsorship for work authorization? (e.g. No)", "text"],
  ["workedWithCompany", "Currently/previously worked with this company? (e.g. No)", "text"],
  ["referral", "How Did You Hear About Us (e.g. Social Media : LinkedIn)", "text", "full"],
  ["phoneDeviceType", "Phone Device Type (e.g. Mobile)", "text"],
  ["noticePeriod", "Notice Period in days (e.g. 30)", "number"],
  ["gender", "Gender (voluntary disclosure — e.g. Male)", "text"],
  ["startDate", "Available Start (e.g. Immediate)", "text"],
  ["skills", "Skills (comma-separated)", "text", "full"],
  ["password", "Password (for account creation on job portals)", "password", "full"],
  ["passwordConfirm", "Verify New Password (auto-synced if left empty)", "password", "full"],
  ["summary", "Summary / About (used for 'Tell us about yourself' boxes)", "text", "full"],
  ["coverLetter", "Cover Letter Template (used for cover-letter boxes)", "text", "full"],
];

/* ---------- profile UI ---------- */

function renderProfile(profile = {}) {
  const grid = $("profileGrid");
  grid.innerHTML = "";
  for (const [key, label, type = "text", extra] of PROFILE_FIELDS) {
    const wrap = document.createElement("label");
    wrap.className = "field" + (extra === "full" ? " full" : "");
    wrap.textContent = label;
    let input;
    if (key === "summary" || key === "coverLetter") {
      input = document.createElement("textarea");
      input.style.minHeight = "60px";
    } else {
      input = document.createElement("input");
      input.type = type;
    }
    input.dataset.key = key;
    const val = profile[key];
    input.value = Array.isArray(val) ? val.join(", ") : (val ?? "");
    wrap.appendChild(input);
    grid.appendChild(wrap);
  }
}

function readProfileForm() {
  const profile = readProfileFormRaw();
  // keep verify-password in sync with password
  if (!profile.passwordConfirm) profile.passwordConfirm = profile.password;
  if (profile.password && profile.passwordConfirm !== profile.password) {
    // mismatch: user edited one side — trust the password field
    profile.passwordConfirm = profile.password;
  }
  // keep name fields consistent: fill gaps from whichever the user edited
  if (!profile.fullName && (profile.firstName || profile.lastName)) {
    profile.fullName = [profile.firstName, profile.lastName].filter(Boolean).join(" ");
  }
  if ((!profile.firstName || !profile.lastName) && profile.fullName) {
    const parts = profile.fullName.trim().split(/\s+/);
    if (!profile.firstName) profile.firstName = parts[0] || null;
    if (!profile.lastName) profile.lastName = parts.slice(1).join(" ") || null;
  }
  return profile;
}

function readProfileFormRaw() {
  const profile = {};
  for (const input of document.querySelectorAll("#profileGrid [data-key]")) {
    const key = input.dataset.key;
    let val = input.value.trim();
    if (key === "skills") {
      const list = val ? val.split(",").map((s) => s.trim()).filter(Boolean) : [];
      profile[key] = [
        ...new Map(list.map((s) => [s.toLowerCase(), s])).values(),
      ].slice(0, 25);
    } else if (key === "yearsExperience") {
      profile[key] = val ? Number(val) : null;
    } else {
      profile[key] = val || null;
    }
  }
  // include the experience editor so delete/add keep existing entries
  const entries = {};
  for (const input of document.querySelectorAll("#experienceGrid [data-exp-key]")) {
    const i = Number(input.dataset.expIndex);
    entries[i] = entries[i] || { title: "", company: "", startDate: "", endDate: "" };
    entries[i][input.dataset.expKey] = input.value.trim() || null;
  }
  profile.experience = Object.keys(entries)
    .sort((a, b) => a - b)
    .map((k) => entries[k]);
  return profile;
}

$("saveProfile").addEventListener("click", () => {
  const profile = readExperienceForm(readProfileForm());
  chrome.storage.local.set({ profile }, () => {
    $("saveMsg").textContent = "Saved ✓";
    setTimeout(() => ($("saveMsg").textContent = ""), 2500);
  });
});

/* ---------- resume upload + parsing ---------- */

function fileToBase64(file) {
  return new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () => resolve(reader.result.split(",")[1]);
    reader.onerror = reject;
    reader.readAsDataURL(file);
  });
}

async function parsePdf(file) {
  pdfjsLib.GlobalWorkerOptions.workerSrc = chrome.runtime.getURL("lib/pdf.worker.min.js");
  const data = await fileToBase64(file);
  const doc = await pdfjsLib.getDocument({ data: Uint8Array.from(atob(data), (c) => c.charCodeAt(0)) }).promise;
  let text = "";
  for (let i = 1; i <= doc.numPages; i++) {
    const page = await doc.getPage(i);
    const content = await page.getTextContent();
    // preserve line structure: newline on hasEOL or when the y-position jumps
    let lastY = null;
    let pageText = "";
    for (const it of content.items) {
      const y = it.transform ? it.transform[5] : null;
      if (y !== null && lastY !== null && Math.abs(y - lastY) > 2 && !pageText.endsWith("\n")) {
        pageText += "\n";
      }
      pageText += it.str;
      if (it.hasEOL) pageText += "\n";
      if (y !== null) lastY = y;
    }
    text += pageText + "\n\n";
  }
  return text;
}

async function parseDocx(file) {
  const zipData = await fileToBase64(file);
  const bytes = Uint8Array.from(atob(zipData), (c) => c.charCodeAt(0));
  // DOCX is a ZIP; extract word/document.xml via a minimal local-file parser
  const dec = new TextDecoder();
  let xml = "";
  let i = 0;
  while (i < bytes.length - 4) {
    if (bytes[i] === 0x50 && bytes[i + 1] === 0x4b) {
      // PK header
      const method = bytes[i + 8] | (bytes[i + 9] << 8);
      const compSize = bytes[i + 18] | (bytes[i + 19] << 8) | (bytes[i + 20] << 16) | (bytes[i + 21] << 24);
      const nameLen = bytes[i + 26] | (bytes[i + 27] << 8);
      const extraLen = bytes[i + 28] | (bytes[i + 29] << 8);
      const name = dec.decode(bytes.slice(i + 30, i + 30 + nameLen));
      const dataStart = i + 30 + nameLen + extraLen;
      if (name === "word/document.xml" && method === 0) {
        xml = dec.decode(bytes.slice(dataStart, dataStart + compSize));
        break;
      }
      i = dataStart + compSize;
    } else {
      i++;
    }
  }
  if (!xml) throw new Error("Unsupported DOCX (compressed or invalid)");
  const paras = xml
    .split(/<\/w:p>/)
    .map((p) => (p.match(/<w:t[^>]*>([^<]*)<\/w:t>/g) || []).map((t) => t.replace(/<[^>]+>/g, "")).join(""))
    .filter(Boolean);
  return paras.join("\n");
}

async function handleResumeUpload(file) {
  const status = $("resumeStatus");
  status.className = "status warn";
  status.textContent = "Parsing…";
  try {
    // Workday-style uploaders reject files with active contents
    // (macros / embedded scripts). Validate before accepting.
    const name = file.name.toLowerCase();
    if (/\.(docm|xlsm|pptm|dotm|xlam)$/i.test(name)) {
      throw new Error(
        `${file.name} contains macros (active contents) — job portals like Workday reject it. Save it as a plain .docx or PDF and re-upload.`
      );
    }
    const bytes = new Uint8Array(await file.arrayBuffer());
    if (/\.pdf$/i.test(name)) {
      const raw = new TextDecoder("latin1").decode(bytes.slice(0, Math.min(bytes.length, 200000)));
      const activeMarkers = ["/JavaScript", "/JS ", "/OpenAction", "/Launch", "/EmbeddedFile"].filter((m) =>
        raw.includes(m)
      );
      if (activeMarkers.length) {
        throw new Error(
          `This PDF contains active content (${activeMarkers.join(", ")}) — Workday rejects such files. Re-export/flatten it to a plain PDF (e.g. print → save as PDF) and re-upload.`
        );
      }
    }
    if (/\.doc$/i.test(name)) {
      throw new Error(
        "Legacy .doc files are often rejected as active contents. Save it as PDF or .docx and re-upload."
      );
    }

    let text = "";
    if (name.endsWith(".pdf")) {
      text = await parsePdf(file);
    } else if (name.endsWith(".docx")) {
      text = await parseDocx(file);
    } else if (name.endsWith(".txt")) {
      text = await file.text();
    } else {
      throw new Error("Unsupported file type — use PDF, DOCX or TXT");
    }
    const base64 = await fileToBase64(file);
    await chrome.storage.local.set({
      resumeFile: { name: file.name, type: file.type, dataBase64: base64 },
      resumeText: text,
    });
    $("resumeText").value = text;
    await learnFromText(text);
    status.className = "status";
    status.textContent = `✓ ${file.name} parsed, learned and ready for auto-upload`;
    refreshLearned();
  } catch (e) {
    status.className = "status warn";
    status.textContent = "✗ " + e.message + " — you can paste the text manually below.";
  }
}

$("resumeInput").addEventListener("change", (e) => {
  const file = e.target.files?.[0];
  if (file) handleResumeUpload(file);
});

/* ---------- "training": learn profile details from resume text ---------- */

const MONTHS = { jan: 1, feb: 2, mar: 3, apr: 4, may: 5, jun: 6, jul: 7, aug: 8, sep: 9, oct: 10, nov: 11, dec: 12 };
const STRONG_COMPANY_RX = /\b(inc|corp(oration)?|llc|ltd|limited|pvt|private|gmbh|infotech|holdings?|associates|partners|group)\b/i;
const WEAK_COMPANY_RX = /(technolog|solution|system|labs|software|consult|service|industr|enterprise|analytics|networks?|communications|media|digital|studio|bank|infotech|works)/i;
const ALL_CAPS_RX = /^[A-Z0-9 .&,\'-]{3,40}$/;
const ROLE_RX = /\b(engineer|develop\w*|manager|analyst|consultant|lead|senior|sr\.?|junior|jr\.?|intern|architect|scientist|administrator|specialist|associate|executive|officer|director|president|founder|designer|recruiter|programmer)\b/i;

function looksCompany(line) {
  if (STRONG_COMPANY_RX.test(line)) return true;
  if (ROLE_RX.test(line)) return false; // role words dominate the line
  return WEAK_COMPANY_RX.test(line) || ALL_CAPS_RX.test(line);
}
function looksTitle(line) {
  return ROLE_RX.test(line);
}

function normalizeDate(raw) {
  if (!raw) return null;
  const t = raw.trim();
  if (/present|current|now|till/i.test(t)) return "Present";
  const mon = t.toLowerCase().match(/^(jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)/i);
  const yr = t.match(/(\d{2,4})\s*$/)?.[1];
  if (mon && yr) {
    const year = yr.length === 2 ? 2000 + Number(yr) : Number(yr);
    return `${String(MONTHS[mon[1].toLowerCase()]).padStart(2, "0")}/${year}`;
  }
  if (yr) return yr.length === 2 ? `20${yr}` : yr;
  return t;
}

function parseExperience(text) {
  const headingRx = /(?:^|\n)\s*[^\n:a-z0-9]*\s*((?:professional\s+|work\s+|employment\s+|career\s+)?(?:experience|employment|work\s+history|career\s+history|professional\s+background))\s*:?\s*\n/i;
  const m = headingRx.exec(text);
  if (!m) return [];
  let section = text.slice(m.index + m[0].length);
  const endRx = /\n\s*[^a-z]*(education|skills?|projects?|certifications?|summary|languages|awards|publications|achievements|courses?)\b/i;
  const em = endRx.exec(section);
  if (em) section = section.slice(0, em.index);

  const dateRx =
    /((?:jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\.?,?\s*'?\d{2,4}|\d{1,2}\/\d{2,4}|\d{4})\s*(?:[–\-—|]+\s*|\bto\b\s*)?((?:jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\.?,?\s*'?\d{2,4}|\d{1,2}\/\d{2,4}|\d{4}|present|currently|current|now|till\s*date)/gi;

  const entries = [];
  let match;
  while ((match = dateRx.exec(section)) !== null) {
    const before = section.slice(0, match.index);
    const lines = before
      .split(/\n+/)
      .map((l) => l.trim().replace(/^[-•*\s]+/, ""))
      .filter((l) => l && l.length > 2)
      .filter((l) => !/^(jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)/i.test(l) || !/\d{4}/.test(l))
      .slice(-2);

    let company = null;
    let title = null;
    // standard layouts put the company on the line closest to the dates
    const lastLine = lines[lines.length - 1];
    const prevLine = lines[lines.length - 2];
    if (lastLine && looksCompany(lastLine)) {
      company = lastLine;
      if (prevLine && looksTitle(prevLine)) title = prevLine;
    } else if (lastLine && looksTitle(lastLine)) {
      title = lastLine;
      if (prevLine && looksCompany(prevLine)) company = prevLine;
    } else if (lastLine && prevLine && looksTitle(prevLine)) {
      // proper-case company (e.g. Deloitte) under a role line
      company = lastLine;
      title = prevLine;
    } else if (lines.length === 1) {
      const at = lines[0].split(/\s+at\s+|\s*@\s*|\s+[|–-]\s+/i);
      if (at.length === 2) { title = at[0].trim(); company = at[1].trim(); }
    }
    const startDate = normalizeDate(match[1]);
    const endDate = normalizeDate(match[2]);
    // dedupe consecutive matches that resolve to the same entry
    const last = entries[entries.length - 1];
    if (!last || last.startDate !== startDate || last.endDate !== endDate) {
      entries.push({
        title: title || null,
        company: company || null,
        startDate,
        endDate,
      });
    }
  }
  return entries.filter((e) => e.company || e.title);
}

function learnFromText(text) {
  const profile = readProfileForm();

  const email = text.match(/[\w.+-]+@[\w-]+\.[\w.]+/)?.[0];
  if (email) profile.email = email;

  const phone = text.match(/(\+?\d[\d\s().-]{8,}\d)/)?.[0]?.trim();
  if (phone) profile.phone = phone;

  const linkedin = text.match(/https?:\/\/(www\.)?linkedin\.com\/in\/[\w-]+/i)?.[0];
  if (linkedin) profile.linkedin = linkedin;

  const github = text.match(/https?:\/\/github\.com\/[\w-]+/i)?.[0];
  if (github) profile.website = github;

  // name: first non-empty line with 2-4 words, letters only
  if (!profile.firstName) {
    const lines = text.split("\n").map((l) => l.trim()).filter(Boolean).slice(0, 5);
    for (const line of lines) {
      const words = line.split(/\s+/);
      if (words.length >= 2 && words.length <= 4 && line.length < 40 && /^[A-Za-z .'-]+$/.test(line)) {
        profile.firstName = words[0];
        profile.lastName = words.slice(1).join(" ");
        break;
      }
    }
  }

  // skills: look for a "Skills" section or a comma list of known tech
  const SKILL_RX = /\b(python|java(script)?|typescript|c\+\+|c#|go|rust|sql|react|angular|vue|next\.?js|node\.?js|express|django|flask|fastapi|spring|aws|azure|gcp|docker|kubernetes|terraform|postgresql|mysql|mongodb|redis|kafka|spark|airflow|machine learning|deep learning|pytorch|tensorflow|pandas|numpy|git|jira|rest|graphql|microservices|linux|html|css|tailwind|bootstrap|figma|agile|scrum)\b/gi;
  const skillsMatch = new Set();
  for (const m of text.matchAll(SKILL_RX)) skillsMatch.add(m[0].toLowerCase());
  if (skillsMatch.size) profile.skills = [...skillsMatch];

  // years of experience
  const years = text.match(/(\d+)\+?\s*(?:years|yrs)\b/i)?.[1];
  if (years) profile.yearsExperience = Number(years);

  // work experience: companies, titles, dates
  const experience = parseExperience(text);
  if (experience.length) profile.experience = experience;

  // summary: first paragraph with 20+ words
  if (!profile.summary) {
    const paras = text.split(/\n\s*\n/).map((p) => p.trim().replace(/\s+/g, " "));
    const summary = paras.find((p) => p.split(" ").length >= 15 && !/^skills/i.test(p));
    if (summary) profile.summary = summary.slice(0, 500);
  }

  chrome.storage.local.set({ profile });
  renderProfile(profile);
  renderExperience(profile.experience || []);
  return profile;
}

$("learnFromText").addEventListener("click", () => {
  const text = $("resumeText").value;
  if (text.trim()) {
    learnFromText(text);
    chrome.storage.local.set({ resumeText: text });
    $("resumeStatus").className = "status";
    $("resumeStatus").textContent = "✓ Learned from pasted text";
  }
});

/* ---------- work experience editor ---------- */

const EXP_FIELDS = [
  ["title", "Job Title"],
  ["company", "Company"],
  ["startDate", "Start (MM/YYYY)"],
  ["endDate", "End (MM/YYYY or Present)"],
];

function renderExperience(experience = []) {
  const box = $("experienceGrid");
  box.innerHTML = "";
  const count = document.createElement("p");
  count.className = "hint";
  count.textContent = `${experience.length} company(s) detected — these fill Workday "My Experience" entries in order.`;
  box.appendChild(count);
  experience.forEach((entry, i) => {
    const wrap = document.createElement("div");
    wrap.className = "exp-entry";
    const head = document.createElement("h3");
    head.textContent = `Company ${i + 1}`;
    const del = document.createElement("button");
    del.textContent = "✕";
    del.className = "danger mini";
    del.addEventListener("click", () => {
      const profile = readProfileFormRaw();
      profile.experience = profile.experience.filter((_, j) => j !== i);
      chrome.storage.local.set({ profile }, () => {
        renderExperience(profile.experience || []);
      });
    });
    head.appendChild(del);
    wrap.appendChild(head);
    const grid = document.createElement("div");
    grid.className = "grid";
    for (const [key, label] of EXP_FIELDS) {
      const lab = document.createElement("label");
      lab.className = "field";
      lab.textContent = label;
      const input = document.createElement("input");
      input.type = "text";
      input.dataset.expKey = key;
      input.dataset.expIndex = i;
      input.value = entry[key] || "";
      lab.appendChild(input);
      grid.appendChild(lab);
    }
    wrap.appendChild(grid);
    box.appendChild(wrap);
  });
  const add = document.createElement("button");
  add.textContent = "+ Add company";
  add.className = "secondary";
  add.addEventListener("click", () => {
    const profile = readProfileFormRaw();
    profile.experience = profile.experience || [];
    profile.experience.push({ title: "", company: "", startDate: "", endDate: "Present" });
    chrome.storage.local.set({ profile }, () => renderExperience(profile.experience));
  });
  box.appendChild(add);
}

function readExperienceForm(profile) {
  const entries = {};
  for (const input of document.querySelectorAll("#experienceGrid [data-exp-key]")) {
    const i = Number(input.dataset.expIndex);
    entries[i] = entries[i] || { title: "", company: "", startDate: "", endDate: "" };
    entries[i][input.dataset.expKey] = input.value.trim() || null;
  }
  profile.experience = Object.keys(entries)
    .sort((a, b) => a - b)
    .map((k) => entries[k]);
  return profile;
}

/* ---------- learned mappings view ---------- */

async function refreshLearned() {
  const { learnedMappings = {} } = await chrome.storage.local.get("learnedMappings");
  const entries = Object.entries(learnedMappings);
  const box = $("learned");
  box.innerHTML = entries.length
    ? entries.map(([sig, key]) => `<div><code>${key}</code> ← ${sig.replace(/</g, "&lt;")}</div>`).join("")
    : "<div>Nothing learned yet — correct a filled field once and it will be remembered.</div>";
}

$("saveProfile2").addEventListener("click", () => {
  const profile = readExperienceForm(readProfileFormRaw());
  chrome.storage.local.set({ profile }, () => {
    $("saveMsg2").textContent = "Saved ✓";
    setTimeout(() => ($("saveMsg2").textContent = ""), 2500);
  });
});

$("clearLearned").addEventListener("click", () => {
  chrome.storage.local.set({ learnedMappings: {}, overrides: {} }, refreshLearned);
});

/* ---------- backup & restore ---------- */

$("exportData").addEventListener("click", async () => {
  const data = await chrome.storage.local.get(null);
  const blob = new Blob([JSON.stringify(data, null, 2)], { type: "application/json" });
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  const d = new Date().toISOString().slice(0, 10);
  a.href = url;
  a.download = `autoapply-backup-${d}.json`;
  a.click();
  setTimeout(() => URL.revokeObjectURL(url), 2000);
  $("backupMsg").textContent = "✓ Exported";
  setTimeout(() => ($("backupMsg").textContent = ""), 2500);
});

$("importBtn").addEventListener("click", () => $("importData").click());
$("importData").addEventListener("change", async (e) => {
  const file = e.target.files?.[0];
  if (!file) return;
  const msg = $("backupMsg");
  try {
    const text = await file.text();
    const data = JSON.parse(text);
    if (!data.profile || typeof data.profile !== "object") {
      throw new Error("not a valid AutoApply backup file");
    }
    await chrome.storage.local.set(data);
    renderProfile(data.profile);
    renderExperience(data.profile.experience || []);
    if (data.resumeText) $("resumeText").value = data.resumeText;
    if (data.resumeFile?.name) {
      msg.textContent = `✓ Restored — resume: ${data.resumeFile.name}`;
    } else {
      msg.textContent = "✓ Restored";
    }
    refreshLearned();
  } catch (err) {
    msg.className = "status warn";
    msg.textContent = "✗ " + err.message;
  }
});

/* ---------- init ---------- */

(async () => {
  const { profile = {}, resumeText = "", resumeFile } = await chrome.storage.local.get([
    "profile", "resumeText", "resumeFile",
  ]);
  let changed = false;
  if (!profile.password) {
    profile.password = "Mujtaba#1989";
    profile.passwordConfirm = "Mujtaba#1989";
    changed = true;
  }
  if (!profile.countryCode) {
    profile.countryCode = "+91";
    changed = true;
  }
  if (!profile.gender) {
    profile.gender = "Male";
    changed = true;
  }
  if (!profile.referral) {
    profile.referral = "Social Media : LinkedIn";
    changed = true;
  }
  if (!profile.phoneDeviceType) {
    profile.phoneDeviceType = "Mobile";
    changed = true;
  }
  if (!profile.noticePeriod) {
    profile.noticePeriod = 30;
    changed = true;
  }
  if (!profile.workAuthorization) {
    profile.workAuthorization = "Yes";
    changed = true;
  }
  if (!profile.sponsorship) {
    profile.sponsorship = "No";
    changed = true;
  }
  if (!profile.workedWithCompany) {
    profile.workedWithCompany = "No";
    changed = true;
  }
  if (changed) chrome.storage.local.set({ profile });
  renderProfile(profile);
  renderExperience(profile.experience || []);
  $("resumeText").value = resumeText;
  if (resumeFile?.name) {
    $("resumeStatus").textContent = `✓ ${resumeFile.name} attached`;
  }
  refreshLearned();
})();
