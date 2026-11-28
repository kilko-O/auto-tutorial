// 扩展逻辑自测：用假的 chrome API 驱动 background.js
// 目的：在没有浏览器的情况下验证
//   1. 事件登记不丢、截图按批次分配、结束时导出 events.json
//   2. 跨标签页/跨窗口事件都能登记，批次截图按窗口分组，不抓错窗口
// 运行：node tools/extension_selftest.js

const fs = require("fs");
const path = require("path");
const vm = require("vm");

const ROOT = path.resolve(__dirname, "..");
const BG = fs.readFileSync(path.join(ROOT, "extension", "background.js"), "utf8");

const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

const storage = {};
const downloads = [];
const actionListeners = [];
const messageListeners = [];
const captureCalls = [];
const tabListeners = { created: [], activated: [], updated: [] };
// 浏览器生命周期：模拟"浏览器重启"和"关掉最后一个窗口"
const startupListeners = [];
const windowRemovedListeners = [];
const windowList = [{ id: 9 }];
// tabs.query({url:[...]}) 时候看到的"已打开网页"，用来验证开始录制会给这些页面补注脚本
const openTabs = [
  { id: 1, windowId: 9, url: "https://jw.example.edu/1" },
  { id: 2, windowId: 10, url: "https://jw.example.edu/2" },
];
const injectedTabs = [];
// 当前每个窗口的活动标签页，用来验证"切走标签页就不抓错画面"
const activeTab = { 9: 1, 10: 2 };
// 当前每个窗口活动标签页的 URL，用来验证"页面已跳转就不把红框标到新页面"
const activeUrl = { 9: "https://jw.example.edu/1", 10: "https://jw.example.edu/2" };
// 每个标签页自己的地址（tabs.get 用），用来验证"临时切回被点的标签页补拍"
const tabUrls = { 1: "https://jw.example.edu/1", 2: "https://jw.example.edu/2" };
const tabWindow = { 1: 9, 2: 10, 3: 9 };

globalThis.chrome = {
  storage: {
    local: {
      get: async (keys) => {
        const out = {};
        for (const k of Array.isArray(keys) ? keys : [keys]) {
          if (k in storage) out[k] = storage[k];
        }
        return out;
      },
      set: async (obj) => Object.assign(storage, obj),
    },
  },
  scripting: {
    executeScript: async ({ target }) => {
      injectedTabs.push(target.tabId);
      return [];
    },
  },
  action: {
    setBadgeText: () => {},
    setBadgeBackgroundColor: () => {},
    onClicked: { addListener: (fn) => actionListeners.push(fn) },
  },
  tabs: {
    query: async (q) => {
      if (q && q.active) {
        // query({active:true, currentWindow:true}) 不带 windowId，测试里当作当前窗口 9
        const wid = q.windowId === undefined ? 9 : q.windowId;
        return wid in activeTab
          ? [{ id: activeTab[wid], windowId: wid, url: activeUrl[wid] }]
          : [];
      }
      if (q && q.url) return openTabs; // 开始录制时"给已打开页面补注脚本"用
      return [];
    },
    sendMessage: async () => {},
    captureVisibleTab: async (windowId) => {
      captureCalls.push(windowId);
      return "data:image/png;base64,AAAA";
    },
    get: async (tabId) => ({ id: tabId, url: tabUrls[tabId] || "", discarded: false }),
    update: async (tabId, props) => {
      if (props && props.active && tabWindow[tabId]) activeTab[tabWindow[tabId]] = tabId;
      return { id: tabId, url: tabUrls[tabId] || "" };
    },
    onCreated: { addListener: (fn) => tabListeners.created.push(fn) },
    onActivated: { addListener: (fn) => tabListeners.activated.push(fn) },
    onUpdated: { addListener: (fn) => tabListeners.updated.push(fn) },
  },
  downloads: {
    download: async (opts) => {
      downloads.push(opts);
      return downloads.length;
    },
  },
  runtime: {
    onMessage: { addListener: (fn) => messageListeners.push(fn) },
    onStartup: { addListener: (fn) => startupListeners.push(fn) },
  },
  windows: {
    getAll: async () => windowList.slice(),
    onRemoved: { addListener: (fn) => windowRemovedListeners.push(fn) },
  },
};

vm.runInThisContext(BG, { filename: "background.js" });

const TAB1 = { tab: { id: 1, windowId: 9 } };
const TAB2 = { tab: { id: 2, windowId: 10 } };

function emit(sender, type, label, x, y, extra = {}) {
  for (const fn of messageListeners) {
    fn(
      { kind: "ui-event", type, url: "https://jw.example.edu/" + sender.tab.id,
        title: "页面" + sender.tab.id, vw: 1440, vh: 900, dpr: 1,
        x, y, tag: type === "click" ? "button" : "input", label,
        value: type === "input" ? "20230001" : "", ...extra },
      sender
    );
  }
}

function prefetch(sender) {
  for (const fn of messageListeners) {
    fn({ kind: "prefetch-shot", url: "https://jw.example.edu/" + sender.tab.id }, sender);
  }
}

(async () => {
  const problems = [];
  await sleep(60); // 等 init 结束

  // 模拟新标签页激活：状态推送监听不应报错
  tabListeners.activated.forEach((fn) => fn({ tabId: 2 }));

  // 开始录制
  await actionListeners[0]();
  await sleep(30);

  // 标签页 1：点击 + 输入
  emit(TAB1, "click", "登录", 265, 444);
  await sleep(100);
  emit(TAB1, "input", "学号", 360, 260);
  await sleep(600); // 等输入批次截图（400ms）

  // 跳转到标签页 2（新标签页/新窗口）：点击 + 输入
  emit(TAB2, "click", "下一步", 280, 494);
  await sleep(100);
  emit(TAB2, "input", "备注", 360, 320);
  await sleep(600);

  // 窗口 9 切到了别的标签页、而且没有抢拍：把被点的标签页临时切回前台补拍一张
  // （Chrome 只允许抓活动标签页，这是唯一能救回"被点那一页"的兜底），抓完立刻切回用户看的页
  activeTab[9] = 3;
  emit(TAB1, "click", "返回", 100, 100);
  await sleep(400);
  const backToUser = activeTab[9];
  const skipped = (storage.events || []).find((e) => e.label === "返回");
  if (!skipped) problems.push("切走标签页后的点击事件没登记");
  else if (!skipped.shot) problems.push("切走标签页后，没有把被点的标签页临时切回来补拍");
  if (backToUser !== 3) problems.push("补拍结束后没有把用户正在看的标签页切回前台");
  activeTab[9] = 1;

  // 点链接后跳到新标签页：pointerdown 的抢拍要能复用，且不再多抓一次屏幕
  prefetch(TAB1);
  await sleep(120);
  const capturesBeforeClick = captureCalls.length;
  activeTab[9] = 3; // 新标签页已经激活，旧页退到后台
  emit(TAB1, "click", "打开学院网", 300, 400);
  await sleep(150);
  activeTab[9] = 1;
  const clickedShot = (storage.events || []).find((e) => e.label === "打开学院网");
  if (!clickedShot || !clickedShot.shot) problems.push("点击后跳到新标签页，抢拍画面没被复用（这一步会没图）");
  if (captureCalls.length !== capturesBeforeClick) {
    problems.push("click 复用了抢拍图，却又多抓了一次屏幕（超出配额会掉图）");
  }

  // 抢拍的页面和事件页面只是追踪参数不同（Bing 点结果会给地址补 ?clckatsg=…）：仍算同一页
  prefetch(TAB1);
  await sleep(120);
  activeTab[9] = 3;
  emit(TAB1, "click", "带追踪参数的点击", 300, 400, {
    url: "https://jw.example.edu/1?clckatsg=1&refig=abc",
  });
  await sleep(150);
  activeTab[9] = 1;
  const trackedClick = (storage.events || []).find((e) => e.label === "带追踪参数的点击");
  if (!trackedClick || !trackedClick.shot) problems.push("地址只多了追踪参数，抢拍画面被误丢");

  // 没有抢拍、且页面确实已经跳走：宁可没图，也不能把红框标到新页面上
  activeUrl[9] = "https://jw.example.edu/newpage";
  tabUrls[1] = "https://jw.example.edu/newpage";
  emit(TAB1, "click", "跳转后才上报的点击", 300, 400);
  await sleep(400);
  const staleClick = (storage.events || []).find((e) => e.label === "跳转后才上报的点击");
  if (!staleClick) problems.push("跳转后的点击事件没登记");
  else if (staleClick.shot) problems.push("页面已跳转，仍把新页面截图当成了点击画面");
  activeUrl[9] = "https://jw.example.edu/1";
  tabUrls[1] = "https://jw.example.edu/1";

  // 跨页跳转到详情页：落地页登记为 nav 事件，延迟截图拿到渲染完的页面
  activeUrl[10] = "https://jw.example.edu/detail/1";
  emit(TAB2, "nav", "", 720, 450, {
    url: "https://jw.example.edu/detail/1",
    title: "课程详情 - 教务系统",
    tag: "",
    value: "",
  });
  await sleep(1400); // nav 走 1200ms 延迟截图

  // 页面脚本没注入 / 没来得及上报时，tabs.onUpdated 兜底也要把"到达页面"记下来
  activeUrl[10] = "https://www.just.edu.cn/";
  tabListeners.updated.forEach((fn) =>
    fn(
      2,
      { status: "complete", url: "https://www.just.edu.cn/" },
      { id: 2, windowId: 10, active: true, url: "https://www.just.edu.cn/", title: "江苏科技大学" }
    )
  );
  await sleep(1400);

  // 结束录制 -> 触发导出
  await actionListeners[0]();
  await sleep(300);

  const events = storage.events || [];
  const pngDownloads = downloads.filter((d) => d.filename.endsWith(".png"));
  const jsonDownload = downloads.find((d) => d.filename.endsWith("events.json"));

  if (events.length !== 10) problems.push(`事件数应为 10，实际 ${events.length}`);
  if (pngDownloads.length !== 9) problems.push(`截图数应为 9，实际 ${pngDownloads.length}`);
  if (events.slice(0, 4).some((e) => !e.shot)) problems.push("有事件没分到截图");
  if (events[0] && events[0].tabId !== 1) problems.push("标签页 1 事件未记录 tabId");
  if (events[2] && events[2].tabId !== 2) problems.push("标签页 2 事件未记录 tabId");
  if (events[2] && events[2].windowId !== 10) problems.push("标签页 2 事件窗口归属错误");
  if (!captureCalls.includes(9) || !captureCalls.includes(10)) {
    problems.push("批次截图没有分别覆盖两个窗口");
  }
  if (!injectedTabs.includes(1) || !injectedTabs.includes(2)) {
    problems.push("开始录制没有给已打开的页面补注采集脚本");
  }
  const backNav = events.find((e) => e.label === "返回");
  if (!backNav) problems.push("切走标签页后的点击事件没登记");
  else if (!backNav.shot) problems.push("切走标签页后，没有把被点的标签页临时切回来补拍");
  const navEv = events.find((e) => e.type === "nav");
  if (!navEv) problems.push("跨页跳转没有登记 nav 事件");
  else if (!navEv.shot) problems.push("nav 落地页没抓到截图");
  const fallbackNav = events.find((e) => e.type === "nav" && e.url.includes("just.edu.cn"));
  if (!fallbackNav) problems.push("页面脚本没报 nav 时，tabs.onUpdated 兜底没有补上");
  else if (!fallbackNav.shot) problems.push("兜底 nav 没抓到落地页截图");
  if (!jsonDownload) problems.push("没有导出 events.json");

  if (jsonDownload) {
    const raw = decodeURIComponent(jsonDownload.url.split(",").slice(1).join(","));
    const payload = JSON.parse(raw);
    if (!Array.isArray(payload.events) || payload.events.length !== 10) {
      problems.push("导出的 events.json 内容不对");
    }
    if (payload.events[0].ts >= payload.events[9].ts) problems.push("事件时间戳顺序不对");
  }

  // 模拟 MV3 service worker 被回收后重启（等验证码超过 30s 的真实场景）：录制状态要能恢复
  await actionListeners[0](); // 重新开始录制（用户开着录制去等短信验证码）
  await sleep(30);
  await globalThis.init(); // worker 被杀后又被下一次点击唤醒
  await sleep(80);
  if (!storage.recording) problems.push("service worker 重启后录制状态被误清空");
  const beforeRestart = (storage.events || []).length;
  emit(TAB1, "click", "重启后继续", 200, 300);
  await sleep(300);
  if ((storage.events || []).length !== beforeRestart + 1) {
    problems.push("service worker 重启后新操作没被记录（录制已停止）");
  }

  // 反过来：心跳早已过期（上次录制是几小时前的残留）时才应该判为残留并停掉
  storage.lastActiveAt = Date.now() - 7 * 60 * 60 * 1000;
  await globalThis.init();
  await sleep(80);
  if (storage.recording) problems.push("心跳过期后仍认为在录制");
  const beforeStale = (storage.events || []).length;
  emit(TAB1, "click", "过期后点击", 200, 300);
  await sleep(300);
  if ((storage.events || []).length !== beforeStale) {
    problems.push("判定为残留后仍继续记录事件");
  }

  // 中断后「继续上次录制」：已有事件不能被清掉，序号要接着往下排
  storage.events = [
    { seq: 1, type: "click", url: "https://jw.example.edu/1", label: "旧一", shot: "", ts: 1 },
    { seq: 2, type: "click", url: "https://jw.example.edu/1", label: "旧二", shot: "", ts: 2 },
  ];
  storage.recording = false;
  await globalThis.init(); // 相当于扩展重新打开：内存里拿到这 2 条旧事件
  await sleep(60);
  for (const fn of messageListeners) fn({ kind: "resume-recording" }, TAB1);
  await sleep(120);
  if (!storage.recording) problems.push("点「继续上次录制」没有进入录制状态");
  if ((storage.events || []).length !== 2) problems.push("继续录制把已有事件清空了");
  emit(TAB1, "click", "续录后的一条", 200, 300);
  await sleep(300);
  const resumed = (storage.events || []).slice(-1)[0] || {};
  if (resumed.seq !== 3) problems.push(`续录后序号没有接上（实际 ${resumed.seq}）`);

  // 关浏览器重开：不该还显示"录制中"，但事件要留着能续录
  for (const fn of messageListeners) fn({ kind: "resume-recording" }, TAB1);
  await sleep(120);
  if (!storage.recording) problems.push("准备浏览器重启用例时没能进入录制");
  for (const fn of startupListeners) await fn();
  await sleep(60);
  if (storage.recording) problems.push("浏览器重启后录制状态没有结束");
  if (!(storage.events || []).length) problems.push("浏览器重启把事件清空了，没法续录");

  // 关掉最后一个窗口（Edge 后台常驻时不触发 onStartup）：也要立刻结束录制
  for (const fn of messageListeners) fn({ kind: "resume-recording" }, TAB1);
  await sleep(120);
  windowList.length = 0;
  for (const fn of windowRemovedListeners) await fn();
  await sleep(60);
  if (storage.recording) problems.push("窗口全关后录制状态没有结束");
  if (!(storage.events || []).length) problems.push("窗口全关把事件清空了");
  windowList.push({ id: 9 });

  if (problems.length) {
    console.log("FAIL");
    problems.forEach((p) => console.log(" -", p));
    process.exit(1);
  }
  console.log("PASS：10 条事件（含 2 条 nav 落地页）/ 9 张截图 / 1 份导出；开始录制补注脚本、"
    + "点击前抢拍复用、追踪参数不误丢、切走标签页临时切回补拍、跳转后不误标、tabs 兜底登记导航、"
    + "重启恢复录制、心跳过期判定、继续上次录制、关闭浏览器与关掉最后一个窗口自动收尾均正确");
})();
