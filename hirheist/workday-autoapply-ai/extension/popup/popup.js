const $ = (id) => document.getElementById(id);

async function refreshStatus() {
  const { profile = {}, resumeFile, settings = {} } = await chrome.storage.local.get([
    "profile", "resumeFile", "settings",
  ]);
  const bits = [];
  bits.push(profile.firstName ? `👤 ${profile.firstName} ${profile.lastName || ""}` : "⚠ No profile — set one in Options");
  bits.push(resumeFile?.name ? `📄 ${resumeFile.name}` : "⚠ No resume — upload in Options");
  const el = $("status");
  el.textContent = bits.join("  ·  ");
  el.className = "status " + (profile.firstName && resumeFile?.name ? "ok" : "warn");

  $("enabled").checked = settings.enabled !== false;
  $("autoFillOnLoad").checked = settings.autoFillOnLoad !== false;
  $("autoAdvance").checked = settings.autoAdvance !== false;
  $("autoSubmit").checked = settings.autoSubmit === true;
}

function saveSetting(key, value) {
  chrome.storage.local.get("settings", ({ settings = {} }) => {
    settings[key] = value;
    chrome.storage.local.set({ settings });
  });
}

$("enabled").addEventListener("change", (e) => saveSetting("enabled", e.target.checked));
$("autoFillOnLoad").addEventListener("change", (e) => saveSetting("autoFillOnLoad", e.target.checked));
$("autoAdvance").addEventListener("change", (e) => saveSetting("autoAdvance", e.target.checked));
$("autoSubmit").addEventListener("change", (e) => saveSetting("autoSubmit", e.target.checked));

$("fillNow").addEventListener("click", async () => {
  const [tab] = await chrome.tabs.query({ active: true, currentWindow: true });
  if (!tab?.id) return;
  $("fillNow").disabled = true;
  $("fillNow").textContent = "Filling…";
  try {
    await chrome.tabs.sendMessage(tab.id, { type: "FILL_NOW" });
  } catch {
    $("status").textContent = "Cannot reach this page (try reloading the tab).";
  }
  await new Promise((r) => setTimeout(r, 1500));
  $("fillNow").disabled = false;
  $("fillNow").textContent = "⚡ Fill This Page Now";
});

chrome.runtime.onMessage.addListener((msg) => {
  if (msg.type !== "fillReport") return;
  const r = msg.report;
  const lines = [];
  if (r.filled?.length) {
    const uniq = [...new Set(r.filled)];
    lines.push(`<span class="ok">✓ Filled ${r.filled.length} field(s): ${uniq.join(", ")}</span>`);
  }
  if (r.uploaded) lines.push(`<span class="ok">📎 Uploaded: ${r.uploaded}</span>`);
  if (r.advanced) lines.push(`<span class="ok">➡ Advanced to next page</span>`);
  if (r.submitted) lines.push(`<span class="ok">🚀 Submitted application</span>`);
  if (r.errors?.length) lines.push(`<span class="err">${r.errors.join("<br>")}</span>`);
  if (!lines.length) lines.push("No recognizable fields on this page.");
  const rep = $("report");
  rep.innerHTML = lines.join("<br>");
  rep.classList.remove("hidden");
});

$("openOptions").addEventListener("click", (e) => {
  e.preventDefault();
  chrome.runtime.openOptionsPage();
});

refreshStatus();
