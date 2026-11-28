// 采集端：录制开关、事件登记、延迟截屏、导出事件流
//
// 关键设计：
// 1. 事件一到达就登记（ts 用真实时间），截图与事件解耦，避免"防抖只留下最后一条"的丢事件问题；
// 2. 截图按批次进行：一批事件共用一个 shot 文件名，截图失败时该批事件 shot 留空，pipeline 会告警；
// 3. 结束录制时自动把整段事件流写成 events.json 下载到 auto-tutorial/ 目录，直接喂给 pipeline。

const DOWNLOAD_DIR = "auto-tutorial";
// 弹窗 / 验证码常在点击后 1 秒左右才出现，点击类延迟取 1.2s 留出渲染时间；
// 输入完成后不需要等弹窗，400ms 内截图即可，避免后弹出的验证码把输入框遮住。
// Chrome 限制每秒最多 2 次 captureVisibleTab，别再往下压。
const CAPTURE_DELAY_MS = 1200;
const INPUT_CAPTURE_DELAY_MS = 400;
const STORAGE_KEY = "events";
const HEARTBEAT_KEY = "lastActiveAt";
// MV3 的 service worker 空闲 30 秒左右会被回收，等短信验证码时必然超过；
// 只有超过这个时长没有任何操作，才把 storage 里的录制状态当成异常残留清掉。
const STALE_MS = 6 * 60 * 60 * 1000;

let recording = false;
let events = []; // 本次录制全部事件
let batch = []; // 尚未分配截图的事件
let seq = 0;
let lastWindowId = null;
let lastTabId = null;
let captureTimer = null;
let persistTimer = null;

init();

async function init() {
  const data = await chrome.storage.local.get(["recording", HEARTBEAT_KEY, STORAGE_KEY]);
  events = Array.isArray(data[STORAGE_KEY]) ? data[STORAGE_KEY] : [];
  seq = events.reduce((max, e) => Math.max(max, Number(e.seq) || 0), 0);

  const flagOn = !!data.recording;
  const lastActive = Number(data[HEARTBEAT_KEY]) || 0;
  if (flagOn && Date.now() - lastActive <= STALE_MS) {
    // worker 被回收后重启：录制其实还在进行，恢复现场而不是当成残留
    recording = true;
    if (events.length) lastTabId = Number(events[events.length - 1].tabId) || null;
    console.log(`[auto-tutorial] service worker 重启，恢复录制（已有 ${events.length} 条事件）`);
    await broadcastState();
  } else {
    if (flagOn) {
      console.warn("[auto-tutorial] 检测到超时残留的录制状态，已复位");
      await chrome.storage.local.set({ recording: false });
    }
    recording = false;
  }
  setBadge();
}

function touchHeartbeat() {
  chrome.storage.local.set({ [HEARTBEAT_KEY]: Date.now() }).catch(() => {});
}

function setBadge() {
  chrome.action.setBadgeText({ text: recording ? "REC" : "" });
  chrome.action.setBadgeBackgroundColor({ color: "#d93025" });
}

async function sendStateToTab(tabId) {
  if (!tabId) return;
  try {
    await chrome.tabs.sendMessage(tabId, { kind: "recording-state", recording });
  } catch (e) {
    // 页面没有 content script，忽略
  }
}

async function broadcastState() {
  const tabs = await chrome.tabs.query({});
  for (const tab of tabs) {
    await sendStateToTab(tab.id);
  }
}

// 新标签页打开、切到前台、页面加载完成时，主动把录制状态推过去；
// 避免新页面只靠加载时读 storage，错过广播或脚本后注入导致状态不同步。
chrome.tabs.onCreated.addListener((tab) => sendStateToTab(tab.id));
chrome.tabs.onActivated.addListener(({ tabId }) => sendStateToTab(tabId));
chrome.tabs.onUpdated.addListener((tabId, changeInfo, tab) => {
  if (changeInfo.status === "complete") sendStateToTab(tabId);
  // 兜底登记"到达页面"：页面里的脚本可能没注入（刚重载扩展、站点限制），
  // 这里用标签页状态补一条 nav，保证跨页教程不会缺"跳到哪一页"这一步。
  if (changeInfo.status === "complete") noteNavigation(tabId, changeInfo, tab);
});

// nav 事件统一从这里生成（content 端上报的也走 recordNav），url 相同就去重
function recordNav({ tabId, windowId, url, title, dpr = 1 }) {
  if (!recording) return;
  const last = events[events.length - 1];
  if (last && last.type === "nav" && last.url === url) return;
  seq += 1;
  const record = {
    seq,
    ts: Date.now(),
    type: "nav",
    url: url || "",
    title: title || "",
    tabId,
    windowId,
    vw: 0,
    vh: 0,
    dpr,
    x: 0,
    y: 0,
    w: 0,
    h: 0,
    tag: "",
    label: "",
    shot: "",
  };
  events.push(record);
  lastTabId = tabId;
  touchHeartbeat();
  console.log(`[auto-tutorial] 收到事件 #${seq} nav ${title || url}`);
  batch.push(record);
  scheduleCapture(windowId, CAPTURE_DELAY_MS);
  schedulePersist();
}

// tabs.onUpdated 的兜底：只看用户眼前正在看的那个标签页，后台标签页的加载不算教程步骤
function noteNavigation(tabId, changeInfo, tab) {
  if (!recording) return;
  if (!tab || tab.active !== true) return;
  const url = changeInfo.url || tab.url || "";
  if (!/^https?:/.test(url)) return;
  // content 端已经报过同一条（带 dpr / 标题）时，这里不要再补
  recordNav({
    tabId,
    windowId: tab.windowId,
    url,
    title: tab.title || "",
  });
}

// 装了 popup 之后 Chrome/Edge 不再触发 onClicked（点图标直接开面板），
// 这里保留是为了没装 popup 的场景（例如只加载 background.js 调试）也能一键开录。
chrome.action.onClicked.addListener(async () => {
  if (recording) {
    await stopRecording();
  } else {
    await startRecording();
  }
});

async function startRecording() {
  recording = true;
  events = [];
  batch = [];
  seq = 0;
  clearTimers();
  await chrome.storage.local.set({
    recording: true,
    [STORAGE_KEY]: [],
    [HEARTBEAT_KEY]: Date.now(),
  });
  setBadge();
  await broadcastState();
  console.log("[auto-tutorial] 开始录制");
  await injectIntoOpenTabs();
  await warnIfRestrictedPage();
}

// 开始录制时，要录的网页往往早就开着了（甚至是在扩展装载/更新之前打开的），
// 那里面没有可用的 content.js，在上面点什么都记不下来。这里给所有已打开的网页补注一次。
// content.js 自带"同页只加载一份"的保护，重复注入不会产生第二套监听器。
async function injectIntoOpenTabs() {
  if (!chrome.scripting || typeof chrome.scripting.executeScript !== "function") return;
  let tabs = [];
  try {
    tabs = await chrome.tabs.query({ url: ["http://*/*", "https://*/*"] });
  } catch (e) {
    return;
  }
  let injected = 0;
  await Promise.all(
    tabs.map(async (t) => {
      try {
        await chrome.scripting.executeScript({ target: { tabId: t.id }, files: ["content.js"] });
        injected += 1;
      } catch (e) {
        // 内部页、已关闭的标签页、无权限的页面注入失败都无所谓，跳过即可
      }
    })
  );
  if (injected) console.log(`[auto-tutorial] 已向 ${injected} 个已打开的页面补注采集脚本`);
}

// 浏览器内部页面（edge://、chrome://、扩展页、空白页）不允许注入脚本、也截不到图。
// 在这类页面点开始录制不会有任何采集结果，提前提醒一句，省得以为是坏了。
async function warnIfRestrictedPage() {
  try {
    const [tab] = await chrome.tabs.query({ active: true, currentWindow: true });
    const url = (tab && tab.url) || "";
    if (!url || /^(edge|chrome|about|devtools|extension|view-source):/.test(url)) {
      console.warn(
        `[auto-tutorial] 当前页面（${url || "未知"}）是浏览器内部页面，无法采集操作和截图。` +
          "请先切到要录制的网页，再重新点一次图标开始录制。"
      );
    }
  } catch (e) {
    // 查不到就忽略
  }
}

async function stopRecording() {
  recording = false;
  clearTimers();
  if (batch.length) await flushBatch(true);
  await persistNow();
  await chrome.storage.local.set({ recording: false });
  setBadge();
  await broadcastState();
  await exportEvents();
}

function clearTimers() {
  if (captureTimer) {
    clearTimeout(captureTimer);
    captureTimer = null;
  }
  if (persistTimer) {
    clearTimeout(persistTimer);
    persistTimer = null;
  }
}

async function persistNow() {
  await chrome.storage.local.set({ [STORAGE_KEY]: events });
}

function schedulePersist() {
  if (persistTimer) return;
  persistTimer = setTimeout(() => {
    persistTimer = null;
    persistNow().catch(() => {});
  }, 200);
}

function scheduleCapture(windowId, delayMs = CAPTURE_DELAY_MS) {
  lastWindowId = windowId ?? lastWindowId;
  if (captureTimer) clearTimeout(captureTimer);
  captureTimer = setTimeout(() => {
    captureTimer = null;
    flushBatch().catch(() => {});
  }, delayMs);
}

// 点击后页面可能立刻跳转，等到 click 上报完再抓，抓到的已经是新页面（红框就完全错位了）。
// 所以在 mousedown 那一刻先抢拍一张挂在 pending 上，click 事件到达时优先用它。
// 抢拍只多存一张 dataURL，不落盘；没有紧跟 click 的抢拍（比如拖选、右键）会自然过期作废。
let pendingShot = null; // { url, dataUrl, ts }
const PENDING_SHOT_MS = 2500;

// 点击链接常常是"新标签页打开"：旧标签页里那一次点击，等消息到前台时活动页已经是新页，
// 而 Chrome/Edge 的 captureVisibleTab 只能抓窗口里的活动标签页，抓不回被点的那一页。
// （tabs.captureTab(tabId) 是 Firefox 的接口，Chrome 没有，别指望它。）
// 所以"点击后立刻跳走"这一类，唯一能留住画面的机会就是 pointerdown 那一刻的抢拍，
// 抢拍没成功就只能留空、由 pipeline 出占位图。
async function prefetchShot(url, windowId, tabId) {
  if (!recording) return;
  if (pendingShot && Date.now() - pendingShot.ts < 400) return; // 连点时不重复抢拍
  // 抢拍要快：pointerdown 刚发生、页面必然还是当前页，跳过地址校验直接抓
  for (let attempt = 0; attempt < 2; attempt += 1) {
    try {
      const dataUrl = await chrome.tabs.captureVisibleTab(windowId ?? lastWindowId, { format: "png" });
      if (dataUrl) {
        pendingShot = { url: url || "", tabId, dataUrl, ts: Date.now() };
        return;
      }
    } catch (e) {
      // captureVisibleTab 有"每窗口每秒 2 次"的配额，被限流时等一会儿再试一次
      if (attempt === 0) await new Promise((r) => setTimeout(r, 350));
      else console.warn("[auto-tutorial] prefetch shot failed:", e);
    }
  }
}

function takePending(url, tabId) {
  const p = pendingShot;
  pendingShot = null;
  if (!p) return null;
  if (Date.now() - p.ts > PENDING_SHOT_MS) return null;
  if (tabId && p.tabId && tabId !== p.tabId) return null;
  // 抢拍的页面必须和事件页面是同一个 origin+path。
  // 这里故意不比整串 URL：搜索引擎、资讯站点击后常把追踪参数（?clckatsg=… 之类）补进地址，
  // 比整串会把"同一张页面"误判成"已经跳走了"，白白丢掉这一步的截图。
  if (url && p.url) {
    const cur = pageKey(url);
    const was = pageKey(p.url);
    if (cur && was ? cur !== was : url !== p.url) {
      console.warn("[auto-tutorial] 抢拍页与事件页已不是同一页，弃用这张抢拍");
      return null;
    }
  }
  return p.dataUrl;
}

function pageKey(u, byHost = false) {
  try {
    const x = new URL(u);
    return byHost ? x.origin : `${x.origin}${x.pathname}`;
  } catch (e) {
    return "";
  }
}

// captureVisibleTab 只能抓窗口里的"当前活动标签页"，用户中途切到别的标签页就会抓错画面。
// 抓之前先核对活动标签页是不是事件所属的那个、页面是不是还是事件发生的那一页，
// 不是就放弃（shot 留空由 pipeline 出占位图），避免把红框画到别的页面上。
async function grabVisible(windowId, expectTabId, expectUrl, byHost = false) {
  let active = null;
  try {
    [active] = await chrome.tabs.query({ active: true, windowId });
    if (expectTabId && active && active.id !== expectTabId) {
      console.warn("[auto-tutorial] 活动标签页已切换，先试临时切回来补拍");
      return null;
    }
    if (expectUrl && active && active.url && pageKey(active.url, byHost) !== pageKey(expectUrl, byHost)) {
      console.warn("[auto-tutorial] 页面已跳转，跳过本次截图（避免红框标注到新页面）");
      return null;
    }
  } catch (e) {
    // 查不到活动标签页时按能抓就抓处理
  }
  return chrome.tabs.captureVisibleTab(windowId, { format: "png" });
}

// 最后一道兜底：链接是在旧标签页里被点的，但打开方式是新标签页，新页一激活旧页就抓不到了。
// 旧页还在、页面也还是点击时那一页的话，把它临时切回前台抓一张、立刻切回用户正在看的页面。
// 会有约 150ms 的闪烁，所以只在"抢拍 + 活动页"都拿不到图时才走这一步。
async function grabByActivating(tabId, expectUrl, windowId) {
  if (!tabId) return null;
  const wid = windowId ?? lastWindowId;
  let tab = null;
  try {
    tab = await chrome.tabs.get(tabId);
  } catch (e) {
    return null; // 标签页已经不存在了（被新标签页顶替后关闭）
  }
  if (!tab || tab.discarded) return null;
  if (expectUrl && tab.url && pageKey(tab.url) !== pageKey(expectUrl)) {
    console.warn("[auto-tutorial] 被点的标签页已经换了页面，放弃补拍");
    return null;
  }
  let previous = null;
  try {
    [previous] = await chrome.tabs.query({ active: true, windowId: wid });
    if (previous && previous.id === tabId) return null; // 它本来就是活动页，不用折腾
  } catch (e) {
    previous = null;
  }
  try {
    await chrome.tabs.update(tabId, { active: true });
    await new Promise((r) => setTimeout(r, 150));
    return await chrome.tabs.captureVisibleTab(wid, { format: "png" });
  } catch (e) {
    console.warn("[auto-tutorial] 临时切回被点的标签页补拍失败:", e);
    return null;
  } finally {
    if (previous && previous.id && previous.id !== tabId) {
      chrome.tabs.update(previous.id, { active: true }).catch(() => {});
    }
  }
}

async function captureOne(record, windowId) {
  // 点击事件单独即时抓一张，不碰待发的输入批次，避免两张事件共用一张截图
  try {
    // 依次尝试：pointerdown 抢拍 → 活动页（要求还是事件所属那一页）→ 临时切回被点的标签页
    const dataUrl = takePending(record.url, record.tabId)
      || (await grabVisible(windowId ?? lastWindowId, record.tabId, record.url))
      || (await grabByActivating(record.tabId, record.url, windowId ?? lastWindowId));
    if (!dataUrl) {
      schedulePersist();
      return;
    }
    const stamp = Date.now();
    const name = `${DOWNLOAD_DIR}/${String(record.seq).padStart(3, "0")}_${stamp}.png`;
    await chrome.downloads.download({ url: dataUrl, filename: name, saveAs: false });
    record.shot = name;
    await persistNow();
  } catch (e) {
    console.warn("[auto-tutorial] capture failed:", e);
    schedulePersist();
  }
}

async function flushBatch(force = false) {
  if (!force && !recording) return;
  if (!batch.length) return;

  const targets = batch;
  batch = [];

  // 批次可能混着来自不同窗口/标签页的事件，按窗口分组各抓一张，避免抓到旧标签画面
  const groups = new Map();
  for (const ev of targets) {
    const wid = ev.windowId ?? lastWindowId;
    if (!groups.has(wid)) groups.set(wid, []);
    groups.get(wid).push(ev);
  }

  for (const [windowId, evs] of groups) {
    try {
      // 批次里混有跨页跳转时，以落地页所属标签页为准（它的画面才是这组想要的）
      const anchor = evs.find((e) => e.type === "nav") || evs[0];
      // nav 是"整页快照"，同站内换个路径也算到达这一页，按域名比对即可；
      // 点击/输入要框住具体元素，必须比对到页面路径，跳走了就宁可不出图
      const isNav = anchor.type === "nav";
      const dataUrl = await grabVisible(windowId, anchor.tabId, anchor.url, isNav);
      if (!dataUrl) continue;
      const stamp = Date.now();
      const name = `${DOWNLOAD_DIR}/${String(evs[0].seq).padStart(3, "0")}_${stamp}.png`;
      await chrome.downloads.download({ url: dataUrl, filename: name, saveAs: false });
      for (const ev of evs) ev.shot = name;
    } catch (e) {
      // 截图失败不影响事件本身，shot 留空，pipeline 会报"缺少截图"
      console.warn("[auto-tutorial] capture failed:", e);
    }
  }
  schedulePersist();
  await persistNow();
}

// 手动补一张：弹窗 / 验证码晚于自动截图出现时，在扩展控制台调用
// chrome.runtime.sendMessage({kind:"capture-now"})，把最近一步的截图换成当前画面
async function captureNow() {
  if (!events.length) {
    console.warn("[auto-tutorial] 还没有事件，无法补截图");
    return;
  }
  try {
    const tabs = await chrome.tabs.query({ active: true, lastFocusedWindow: true });
    const tab = tabs && tabs[0];
    if (!tab) throw new Error("找不到活动标签页");
    const dataUrl = await chrome.tabs.captureVisibleTab(tab.windowId, { format: "png" });
    const stamp = Date.now();
    const name = `${DOWNLOAD_DIR}/manual_${String(events.length).padStart(3, "0")}_${stamp}.png`;
    await chrome.downloads.download({ url: dataUrl, filename: name, saveAs: false });

    const prevShot = events[events.length - 1].shot;
    for (const ev of events) {
      if (!prevShot || ev.shot === prevShot) ev.shot = name;
    }
    await persistNow();
    console.log("[auto-tutorial] 已补截图：", name);
  } catch (e) {
    console.warn("[auto-tutorial] 补截图失败：", e);
  }
}

chrome.runtime.onMessage.addListener((msg, sender) => {
  if (!msg || !msg.kind) return;

  if (msg.kind === "get-events") {
    console.log(JSON.stringify(events, null, 2));
    return;
  }

  if (msg.kind === "export-events") {
    exportEvents();
    return;
  }

  if (msg.kind === "capture-now") {
    captureNow();
    return;
  }

  if (msg.kind === "prefetch-shot") {
    prefetchShot(msg.url, sender.tab && sender.tab.windowId, sender.tab && sender.tab.id);
    return;
  }

  if (msg.kind === "toggle-recording") {
    // 面板按钮：没在录就开录，在录就结束并导出
    (recording ? stopRecording() : startRecording()).catch(() => {});
    return;
  }

  if (msg.kind !== "ui-event") return;
  if (!recording || !sender.tab) return;

  // 跨页导航和 tabs.onUpdated 的兜底共用一条登记逻辑，避免同一页面记两条
  if ((msg.type || "click") === "nav") {
    recordNav({
      tabId: sender.tab.id,
      windowId: sender.tab.windowId,
      url: msg.url || "",
      title: msg.title || "",
      dpr: msg.dpr || 1,
    });
    return;
  }

  seq += 1;
  const record = {
    seq,
    ts: Date.now(),
    type: msg.type || "click",
    url: msg.url || "",
    title: msg.title || "",
    tabId: sender.tab.id,
    windowId: sender.tab.windowId,
    vw: msg.vw || 0,
    vh: msg.vh || 0,
    dpr: msg.dpr || 1,
    x: msg.x || 0,
    y: msg.y || 0,
    w: msg.w || 0,
    h: msg.h || 0,
    tag: msg.tag || "",
    label: msg.label || "",
    value: msg.value || "",
    shot: "",
  };

  events.push(record);
  lastTabId = record.tabId;
  touchHeartbeat();
  console.log(`[auto-tutorial] 收到事件 #${seq} ${record.type} ${record.label || ""}`);
  schedulePersist();
  if (record.type === "click") {
    // 点击先抓一张瞬间画面给按钮定位，避免被随后弹出的验证码/弹窗盖住
    captureOne(record, sender.tab.windowId).catch(() => {});
  } else {
    batch.push(record);
    scheduleCapture(sender.tab.windowId, INPUT_CAPTURE_DELAY_MS);
  }
});

async function exportEvents() {
  const payload = {
    version: 1,
    exported_at: new Date().toISOString(),
    download_dir: DOWNLOAD_DIR,
    events,
  };
  const json = JSON.stringify(payload, null, 2);
  const url = "data:application/json;charset=utf-8," + encodeURIComponent(json);

  try {
    await chrome.downloads.download({
      url,
      filename: `${DOWNLOAD_DIR}/events.json`,
      saveAs: false,
      conflictAction: "overwrite",
    });
    console.log(`[auto-tutorial] 已导出 ${events.length} 条事件`);
  } catch (e) {
    console.warn("[auto-tutorial] 导出失败：", e);
  }
}
