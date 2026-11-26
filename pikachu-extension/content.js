// Runs inside the Instagram tab.
// Twice a second: "am I on a Reels page, and is this tab the one on screen?"
// If yes, tell the background script, which pings Pikachu.

// Reels = instagram.com/reels/...   instagram.com/reel/<id>   instagram.com/<user>/reel/<id>
// Messages live at /direct/..., so they never match. A profile's reels GRID (/<user>/reels/) doesn't match either.
const REELS_PATH = /^\/(reels|reel)(\/|$)|^\/[^/]+\/reel\//;

function watchingReels() {
  // visible = this is the tab you are looking at (hidden tabs / minimised windows don't count)
  return REELS_PATH.test(location.pathname) && document.visibilityState === "visible";
}

setInterval(() => {
  if (!watchingReels()) return;
  try {
    chrome.runtime.sendMessage({ type: "reels" });
  } catch (e) {
    // Extension was reloaded while this tab was open: refresh the Instagram tab.
  }
}, 500);