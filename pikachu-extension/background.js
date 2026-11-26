// Receives "reels" messages from content.js and pings the Pikachu app running
// on this computer. Each ping says where the Reels tab is, so Pikachu can run
// to its X button. If Pikachu answers "close", this closes that tab.
const PIKACHU_URL = "http://127.0.0.1:8765/reels"; // port must match reels_server.py

chrome.runtime.onMessage.addListener((msg, sender) => {
  if (msg && msg.type === "reels" && sender.tab) {
    pingPikachu(sender.tab);
  }
});

async function pingPikachu(tab) {
  try {
    const [win, tabs] = await Promise.all([
      chrome.windows.get(tab.windowId),
      chrome.tabs.query({ windowId: tab.windowId }),
    ]);
    const q = new URLSearchParams({
      i: tab.index,
      n: tabs.length,
      l: win.left ?? 0,
      t: win.top ?? 0,
      w: win.width ?? 0,
      h: win.height ?? 0,
      s: win.state ?? "normal",
    });
    const res = await fetch(`${PIKACHU_URL}?${q}`, { cache: "no-store" });
    if ((await res.text()).trim() === "close") {
      await closeTab(tab, tabs.length);
    }
  } catch (e) {
    // Pikachu isn't running (or Chrome blocked the request): ignore.
  }
}

async function closeTab(tab, tabCount) {
  // If it's the only tab, open a fresh one first so the whole window doesn't close.
  if (tabCount === 1) {
    await chrome.tabs.create({ windowId: tab.windowId });
  }
  await chrome.tabs.remove(tab.id);
}