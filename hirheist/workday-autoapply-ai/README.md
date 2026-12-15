# AutoApply AI — Browser Extension

A standalone Chrome/Edge/Brave extension (Manifest V3) that **auto-fills job
application forms** — Workday, Greenhouse, Lever, and generic career sites —
using your saved resume. It reads the open tab, learns your details from the
resume, and fills forms automatically as they load.

**Zero dependencies.** No server, no database, no other packages — everything
runs inside your browser and starts working the moment your browser starts.

```
extension/
├── manifest.json        MV3 manifest
├── background.js        service worker: toggle state, badge, context menu
├── content/
│   ├── autofill.js      the engine: scans the tab, classifies fields, fills them
│   └── autofill.css     highlight styles + status panel
├── popup/               master toggle + "Fill This Page Now" + settings
├── options/             resume upload (in-browser PDF/DOCX parsing) + profile editor + backup/restore
├── lib/                 pdf.js (vendored)
└── icons/
tests/
└── extension.e2e.js     end-to-end test (loads the real extension in Chromium)
autoapply-ai-extension.zip   ready-to-install package
```

## Install (once, ~30 seconds)

1. Open `chrome://extensions` (Chrome / Edge / Brave / Arc)
2. Enable **Developer mode** (top-right)
3. Click **Load unpacked** → select the `extension/` folder
4. Pin the "AutoApply AI" icon via the puzzle-piece menu

The extension starts with the browser automatically — nothing to launch.

## First-time setup

1. Click the AutoApply icon → **⚙ Profile & Resume**
2. **Upload your resume** (PDF/DOCX/TXT) — parsed in your browser:
   name, email, phone, LinkedIn, skills, years of experience, and your
   **work experience (companies + titles + dates)** are learned automatically
3. Edit anything, **Save**
4. **Backup & Restore** → **⬇ Export my data** — keep the JSON file;
   after any reinstall, **⬆ Import from file** restores everything pre-filled

## Daily use

- Open any job application page — forms fill themselves as they load
  (green outlines mark filled fields), including multi-step Workday wizards
- Or click **⚡ Fill This Page Now**, or right-click → **AutoApply: fill this form**
- A status panel (bottom-right) shows what was filled and what's still
  required — it never blocks your clicks

## What it fills

| Field type | Source |
|---|---|
| Name (full/first/last), email, phone, country phone code | profile (learned) |
| Address, city, state, zip, country | profile |
| LinkedIn, GitHub/website | profile |
| Years of experience (range dropdowns) | parsed from resume |
| Skills (text or chip inputs, deduped) | parsed from resume |
| Current title / company / CTC, expected salary | profile |
| Work authorization / sponsorship (yes/no dropdowns) | profile answers |
| Work experience entries (company N, title N, dates, month/year pickers) | parsed from resume |
| "How many companies have you worked for?" | parsed count |
| Gender (voluntary disclosure) | profile |
| Resume/CV file input | **your actual resume file** |
| Consent checkboxes, "I currently work here" | auto-ticked |
| Account-creation password + verify | profile password |
| Sensitive fields (race, veteran, disability, DOB) | **never touched** |

## Settings (popup)

- **Enabled** — master switch (badge ON/OFF)
- **Auto-fill when a form loads** — SPA-aware (Workday re-renders)
- **Auto-advance (Next/Continue/Sign In)** — walks multi-page wizards
- **Auto-submit final application** — off by default

## Anti-bot safe

- Never touches honeypot fields (`beecatcher` etc.) — filling them makes
  Workday silently reject submissions
- Password + verify-password are force-synced to your saved password
  (mismatched browser-generated passwords block account creation)
- Rescans are debounced and skip anything you've typed; the panel never
  blocks page clicks

## Tests

```
cd tests && npm i playwright-core && node extension.e2e.js
```

Loads the real extension in Chromium and verifies a complete mock application:
all fields, dropdowns, experience entries, file attachment, manual-edit
protection, honeypot safety, and backup/restore.

## Notes

- Your data lives only in `chrome.storage.local` on your machine.
- Use responsibly and per each employer's terms of service.
