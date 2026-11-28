// content.js 启动路径自测（用假的 chrome + 最小 DOM 桩）
// 目的：扩展被重新加载后，旧页面里的脚本必须"安静地停用"，不能再抛
//   Uncaught Error: Extension context invalidated
// 运行：node tools/content_selftest.js

const fs = require("fs");
const path = require("path");
const vm = require("vm");

const ROOT = path.resolve(__dirname, "..");
const SRC = fs.readFileSync(path.join(ROOT, "extension", "content.js"), "utf8");

function makeEnv({ alive = true, recording = false, getThrows = false } = {}) {
  const sent = [];
  const created = [];

  const document = {
    title: "必应搜索",
    getElementById: () => null,
    createElement: () => {
      const el = { id: "", textContent: "", style: {}, appendChild() {} };
      created.push(el);
      return el;
    },
    documentElement: {
      appendChild(el) {
        el.appended = true;
      },
    },
    addEventListener: () => {},
    querySelector: () => null,
  };

  const chrome = {
    runtime: {
      id: alive ? "abcdefghijklmnop" : undefined,
      onMessage: { addListener: () => {} },
      sendMessage: (msg) => sent.push(msg),
    },
    storage: {
      local: {
        get: (keys, cb) => {
          if (getThrows) throw new Error("Extension context invalidated.");
          if (cb) cb({ recording });
        },
      },
    },
  };

  const win = {
    innerWidth: 1440,
    innerHeight: 900,
    devicePixelRatio: 1,
    addEventListener: () => {},
  };
  win.top = win; // window.top === window
  win.window = win;

  const ctx = {
    chrome,
    document,
    window: win,
    location: { href: "https://cn.bing.com/search?q=%E6%B1%9F%E7%A7%89%E5%A4%A7" },
    console,
    setTimeout,
    clearTimeout,
    WeakMap,
    URL,
    CSS: { escape: (s) => s },
  };
  ctx.globalThis = ctx;
  return { ctx, sent, created };
}

const cases = [];
function check(name, fn) {
  try {
    const r = fn();
    cases.push({ name, ok: true, detail: r || "" });
  } catch (e) {
    cases.push({ name, ok: false, detail: e && e.message });
  }
}

// 1. 扩展已被重载（runtime.id 没了）：加载不该抛，也不该上报任何事件
check("上下文失效时安静停用", () => {
  const { ctx, sent } = makeEnv({ alive: false });
  vm.createContext(ctx);
  vm.runInContext(SRC, ctx); // 抛错就说明会变成 Uncaught Error
  if (sent.length) throw new Error(`失效上下文里仍尝试上报 ${sent.length} 条事件`);
  return "无上报、无抛错";
});

// 2. storage.get 本身抛 "Extension context invalidated"：必须被吃掉
check("storage 抛失效错误时不冒泡", () => {
  const { ctx } = makeEnv({ alive: true, getThrows: true });
  vm.createContext(ctx);
  vm.runInContext(SRC, ctx);
  return "异常已捕获";
});

// 3. 正常录制中加载页面：应上报一条 nav（落地页）
check("录制中加载页面会上报 nav", () => {
  const { ctx, sent } = makeEnv({ alive: true, recording: true });
  vm.createContext(ctx);
  vm.runInContext(SRC, ctx);
  const nav = sent.find((m) => m.type === "nav");
  if (!nav) throw new Error("没有上报 nav 事件");
  if (!nav.url.includes("cn.bing.com")) throw new Error("nav 的 url 不对");
  if (nav.kind !== "ui-event") throw new Error("nav 消息格式不对");
  return "nav 已上报";
});

// 4. 没在录制时加载页面：不该上报
check("未录制时不打扰后台", () => {
  const { ctx, sent } = makeEnv({ alive: true, recording: false });
  vm.createContext(ctx);
  vm.runInContext(SRC, ctx);
  if (sent.length) throw new Error(`未录制却上报了 ${sent.length} 条`);
  return "安静加载";
});

// 5. 同一个页面被注入两次（开始录制时 background 会给已打开的页面补注一份）：
//    只允许装一套监听器，否则一次点击会记成两条事件
check("同页面重复注入只装一套监听器", () => {
  const { ctx, sent } = makeEnv({ alive: true, recording: true });
  vm.createContext(ctx);
  vm.runInContext(SRC, ctx);
  const first = sent.length;
  vm.runInContext(SRC, ctx); // 补注第二次
  if (sent.length !== first) throw new Error(`第二次注入又上报了 ${sent.length - first} 条事件`);
  if (!ctx.window.__autoTutorialLoaded) throw new Error("没有留下防重复标记");
  return "第二次静默退出";
});

const failed = cases.filter((c) => !c.ok);
for (const c of cases) {
  console.log(`${c.ok ? "ok  " : "FAIL"} ${c.name}${c.detail ? " — " + c.detail : ""}`);
}
if (failed.length) {
  console.log(`FAIL：${failed.length} 项未通过`);
  process.exit(1);
}
console.log("PASS：content.js 在扩展失效/正常/未录制/重复注入四种启动场景下行为正确");
