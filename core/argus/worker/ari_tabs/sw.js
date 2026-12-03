// Ari's tabs: every unpinned, ungrouped tab in a window of Ari's browser goes into that window's "Ari" group.
// A tab you pin or move to another group stays where you put it. Loaded by argus/worker/browser.py (load_tab_group).
const TITLE = "Ari";
const COLOR = "purple";

async function groupWindow(windowId) {
  const win = await chrome.windows.get(windowId).catch(() => null);
  if (!win || win.type !== "normal") return;
  const loose = await chrome.tabs.query({windowId, pinned: false, groupId: chrome.tabGroups.TAB_GROUP_ID_NONE});
  if (!loose.length) return;
  const [group] = await chrome.tabGroups.query({windowId, title: TITLE});
  const tabIds = loose.map((t) => t.id);
  if (group) {
    await chrome.tabs.group({groupId: group.id, tabIds});
  } else {
    const id = await chrome.tabs.group({createProperties: {windowId}, tabIds});
    await chrome.tabGroups.update(id, {title: TITLE, color: COLOR});
  }
}

function soon(windowId) {
  groupWindow(windowId).catch((e) => console.warn("Ari's tabs:", e && e.message));
}

chrome.tabs.onCreated.addListener((tab) => soon(tab.windowId));
chrome.tabs.onUpdated.addListener((_id, info, tab) => { if (info.status === "complete") soon(tab.windowId); });
chrome.runtime.onStartup.addListener(async () => {
  for (const w of await chrome.windows.getAll({windowTypes: ["normal"]})) soon(w.id);
});
