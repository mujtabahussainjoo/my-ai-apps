/* AutoApply AI — service worker: state, badge, context menu, messaging */

chrome.runtime.onInstalled.addListener(() => {
  chrome.contextMenus.create({
    id: "autoapply-fill",
    title: "AutoApply: fill this form",
    contexts: ["page", "editable"],
  });
  chrome.storage.local.get(["settings", "profile", "overrides"], ({ settings = {}, profile = {}, overrides = {} }) => {
    if (settings.enabled === undefined) {
      chrome.storage.local.set({
        settings: { enabled: true, autoFillOnLoad: true, autoAdvance: true, autoSubmit: false },
        learnedMappings: {},
        overrides: {},
      });
    }
    // default account-creation password (used for sign-up forms on job portals)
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
    if (changed) chrome.storage.local.set({ profile });
    // drop junk overrides learned from file inputs (fake paths)
    let overridesChanged = false;
    for (const [sig, val] of Object.entries(overrides)) {
      if (typeof val === "string" && (val.includes("fakepath") || /^[A-Z]:\\/.test(val))) {
        delete overrides[sig];
        overridesChanged = true;
      }
    }
    if (changed || overridesChanged) {
      const payload = {};
      if (changed) payload.profile = profile;
      if (overridesChanged) payload.overrides = overrides;
      chrome.storage.local.set(payload);
    }
    updateBadge();
  });
});

function updateBadge() {
  chrome.storage.local.get("settings", ({ settings = {} }) => {
    const on = settings.enabled !== false;
    chrome.action.setBadgeText({ text: on ? "ON" : "OFF" });
    chrome.action.setBadgeBackgroundColor({ color: on ? "#059669" : "#6b7280" });
  });
}

chrome.storage.onChanged.addListener((changes, area) => {
  if (area === "local" && changes.settings) updateBadge();
});

chrome.contextMenus.onClicked.addListener((info, tab) => {
  if (info.menuItemId === "autoapply-fill" && tab?.id) {
    chrome.tabs.sendMessage(tab.id, { type: "FILL_NOW" }).catch(() => {});
  }
});

chrome.runtime.onMessage.addListener((msg, sender, respond) => {
  if (msg.type === "fillReport") {
    const count = msg.report?.filled?.length || 0;
    if (count) {
      chrome.action.setBadgeText({ text: String(count) });
      chrome.action.setBadgeBackgroundColor({ color: "#6366f1" });
      setTimeout(() => updateBadge(), 4000);
    }
  }
  if (msg.type === "PATCH_FILE_INPUTS") {
    // Must run in the MAIN world: the page's own widget code resets
    // `input.value` after file selection, which throws on file inputs.
    if (sender.tab?.id) {
      chrome.scripting
        .executeScript({
          target: { tabId: sender.tab.id, allFrames: true },
          world: "MAIN",
          func: () => {
            document.querySelectorAll("input[type='file']").forEach((input) => {
              if (input.__autoapplyPatched) return;
              input.__autoapplyPatched = true;
              const desc = Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, "value");
              Object.defineProperty(input, "value", {
                get() { return desc.get.call(this); },
                set(v) {
                  if (v === "") {
                    try { desc.set.call(this, v); } catch { /* ignore */ }
                  }
                },
                configurable: true,
              });
              // restore the pristine property once the handler has run —
              // leave nothing patched that could confuse later page logic
              setTimeout(() => {
                try { delete input.value; } catch { /* ignore */ }
              }, 5000);
            });
          },
        })
        .catch(() => {});
    }
    respond({ ok: true });
    return; // responded synchronously — do NOT keep the channel open
  }
  if (msg.type === "getState") {
    chrome.storage.local.get(["settings", "profile", "resumeFile"], respond);
    return true;
  }
  if (msg.type === "setState") {
    chrome.storage.local.set(msg.payload, () => {
      updateBadge();
      respond({ ok: true });
    });
    return true;
  }
});
