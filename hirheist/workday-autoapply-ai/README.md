# AutoApply AI — Browser Extension

A Chrome/Edge/Brave extension (Manifest V3) that **reads any open tab and
auto-fills job application forms** — Workday, Greenhouse, Lever, and generic
forms — using your saved resume. It learns your details from the resume and
keeps learning from your corrections.

No server needed. Everything runs in your browser; your data never leaves it.

```
extension/
├── manifest.json        MV3 manifest
├── background.js        service worker: toggle state, badge, context menu
├── content/
│   ├── autofill.js      the engine: scans the tab, classifies fields, fills them
│   └── autofill.css     highlight styles
├── popup/               toggle + "Fill This Page Now" + per-site settings
├── options/             resume upload (in-browser PDF/DOCX parsing) + profile editor
├── lib/                 pdf.js (vendored — used to read PDF resumes)
└── icons/
```

## Install (any Chromium browser)

**Option A — folder (developer mode):**
1. Open `chrome://extensions` (or `edge://extensions`)
2. Enable **Developer mode**
3. Click **Load unpacked** → select the `extension/` folder

**Option B — zip:** use `autoapply-ai-extension.zip` from the repo root
(unpack first — browsers only accept unpacked folders).

## Use

1. **Open the popup** → toggle **ON**
2. **⚙ Profile & Resume** → upload your resume once
   - The extension parses it (PDF via pdf.js, DOCX, TXT), learns your name,
     email, phone, LinkedIn, skills, years of experience, summary
   - Edit anything — your edits are the source of truth
3. **Visit any job application page** — forms fill automatically as they load
   (green outline = filled). Or press **⚡ Fill This Page Now**.
4. Right-click any page → **AutoApply: fill this form**

## What it fills

| Field type | Source |
|---|---|
| Name, email, phone, address, city, state, zip, country | profile (learned from resume) |
| LinkedIn, GitHub/website | profile |
| Years of experience (dropdown ranges like "8+") | parsed from resume |
| Skills (text or comma lists) | parsed from resume |
| Current title / company | profile |
| Work authorization / sponsorship (yes/no dropdowns) | profile answers |
| Salary expectations | profile |
| "Tell us about yourself" / summary boxes | profile summary |
| Cover-letter boxes | profile cover-letter template |
| Resume/CV file input | **your actual resume file** (attached automatically) |
| Consent / policy checkboxes | ticked automatically |
| Account-creation password fields | optional "application password" in profile |

Sensitive fields (gender, race, veteran, disability, DOB) are **never**
auto-filled.

## It learns

- Fill a field, correct it once, and the mapping is remembered
  (`options → What the extension learned`).
- Site-specific quirks (e.g. Workday `data-automation-id`s) are built in;
  unknown fields fall back to label/placeholder/autocomplete matching, then
  your learned corrections.

## Settings (popup)

- **Enabled** — master switch (badge shows ON/OFF)
- **Auto-fill when a form loads** — SPA-aware (works with Workday's re-renders)
- **Auto-advance (Next/Continue)** — walks multi-page applications (Workday's
  8-step wizard, etc.)
- **Auto-submit final application** — off by default; turn on for fully
  hands-off submissions

## Legacy backend (optional)

The `backend/` (FastAPI + Playwright) and `frontend/` (Next.js) folders are
the earlier server-driven version — kept for the resume-parsing API and AI
services (cover letters, job matching). The extension does not require them.

## Tests

```
cd tests && npm i playwright-core && node extension.e2e.js
```

Loads the extension in headful Chromium, seeds the profile, and verifies a
mock job form gets completely filled (including the dropdown, consent
checkbox, and resume attachment).

## Notes

- Works in Chrome, Edge, Brave, Arc (Chromium MV3). Firefox needs minor
  manifest changes (not included).
- Your resume and profile stay in `chrome.storage.local` on your machine.
- Use responsibly and per each employer's terms of service.
