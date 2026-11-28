// 页面端：监听点击与输入，把事件发给 background

// 开始录制时 background 会把这个脚本往"已经打开的页面"里补注一次（用户不必手动刷新），
// 同一页面里只允许有一份监听器；重复注入直接退出，避免一次点击记成两条事件。
(() => {
if (window.__autoTutorialLoaded) return;
window.__autoTutorialLoaded = true;

let recording = false;

const BADGE_ID = "__auto_tutorial_rec_badge__";

function renderBadge() {
  let badge = document.getElementById(BADGE_ID);
  if (recording) {
    if (!badge) {
      badge = document.createElement("div");
      badge.id = BADGE_ID;
      badge.style.cssText =
        "position:fixed;top:12px;right:12px;z-index:2147483647;background:rgba(217,48,37,.92);color:#fff;font:13px/1.4 sans-serif;padding:6px 10px;border-radius:6px;pointer-events:none;box-shadow:0 2px 8px rgba(0,0,0,.25)";
      badge.textContent = "● 录制中";
      document.documentElement.appendChild(badge);
    }
  } else if (badge) {
    badge.remove();
  }
}

let navReported = false;
let contextWarned = false;

// 扩展被重新加载/更新后，这个页面里还跑着旧版的脚本，chrome.* 已全部作废，
// 任何调用都会抛 "Extension context invalidated"。这时只能停用自己、提示刷新。
function extensionAlive() {
  try {
    return Boolean(chrome && chrome.runtime && chrome.runtime.id);
  } catch (e) {
    return false;
  }
}

function showInvalidBanner() {
  if (document.getElementById("__auto_tutorial_invalid__")) return;
  const bar = document.createElement("div");
  bar.id = "__auto_tutorial_invalid__";
  bar.style.cssText =
    "position:fixed;top:0;left:0;right:0;z-index:2147483647;background:#fef3c7;color:#92400e;" +
    "font:13px/1.6 sans-serif;padding:8px 14px;text-align:center;box-shadow:0 2px 8px rgba(0,0,0,.2)";
  bar.textContent = "教程录制已失效：扩展刚被重新加载，本页需要刷新后才能继续录制。";
  document.documentElement.appendChild(bar);
}

function noteContextInvalidated() {
  if (contextWarned) return;
  contextWarned = true;
  const wasRecording = recording;
  recording = false;
  renderBadge();
  if (wasRecording) showInvalidBanner();
  console.info("[auto-tutorial] 扩展已被重新加载，本页旧脚本失效，请刷新页面后再录制。");
}

// 跨页跳转的落地页：页面加载就绪且正在录制时报一条 nav，成文时作为"最后到达的页面"展示。
// 只在顶层框架、只报一次，避免 focus/visibilitychange 反复触发。
function reportNav() {
  if (navReported) return;
  if (window.top !== window) return;
  if (!/^(https?|file):/.test(location.href)) return;
  navReported = true;
  send("nav", {
    x: Math.round(window.innerWidth / 2),
    y: Math.round(window.innerHeight / 2),
    w: 0,
    h: 0,
    tag: "",
    label: document.title,
  });
}

function syncState(reportIfRecording = false) {
  if (!extensionAlive()) {
    noteContextInvalidated();
    return;
  }
  try {
    chrome.storage.local.get("recording", (data) => {
      recording = !!data.recording;
      renderBadge();
      if (reportIfRecording && recording) reportNav();
    });
  } catch (e) {
    noteContextInvalidated();
  }
}

syncState(true);
console.log("[auto-tutorial] content.js 已加载：", location.href);

try {
  chrome.runtime.onMessage.addListener((msg) => {
    if (msg && msg.kind === "recording-state") {
      recording = !!msg.recording;
      renderBadge();
    }
  });
} catch (e) {
  noteContextInvalidated();
}

// 标签页重新获得焦点 / 从后台切回前台时再核对一次录制状态，兜底错过广播的情况
window.addEventListener("focus", () => syncState());
document.addEventListener("visibilitychange", () => {
  if (!document.hidden) syncState();
});

function clean(text) {
  return String(text == null ? "" : text)
    .replace(/\s+/g, " ")
    .trim()
    .slice(0, 40);
}

// 容器把多个输入框/按钮的文字拼在一起（如「+86 发送验证码 请输入验证码」），不算元素名
function isAggregated(text) {
  const t = String(text || "");
  if (!t) return false;
  if (t.split(" ").filter(Boolean).length >= 2) return true;
  return /请输入|请设置|请填写/.test(t) && t.length > 6;
}

function textOf(el) {
  if (!el) return "";
  return clean(el.innerText || el.textContent || el.value || "");
}

// 点到的常常是按钮里的 span/图标，向上找到真正可点击的容器，框才画得准
function actionable(el) {
  if (!el || !el.closest) return el;
  return (
    el.closest("button, a, label, [role='button'], input, select, textarea, li, td") || el
  );
}

function rectOf(el) {
  if (!el || typeof el.getBoundingClientRect !== "function") return null;
  const r = el.getBoundingClientRect();
  if (!r || !(r.width > 0) || !(r.height > 0)) return null;
  return {
    x: Math.round(r.left + r.width / 2),
    y: Math.round(r.top + r.height / 2),
    w: Math.round(r.width),
    h: Math.round(r.height),
  };
}

// 输入框本身往往只有一行文字高（~20px），向上找单行包装容器（一整行 ~44px）；
// 太高的祖先包了账号+密码多行，不能用，高度上限 64px。
function fieldBox(el) {
  const field = el && el.closest ? el.closest("input, textarea, select") : null;
  if (!field) return rectOf(el);
  const own = rectOf(field);
  // 输入框本身已经有高度（带 padding 的现代表单），就直接用它的矩形。
  // 再往上找会取到"输入框 + 按钮 + 一行空白"的整行容器，红框会宽得离谱。
  if (own && own.h >= 28) return own;
  let cur = field;
  let best = own;
  for (let i = 0; i < 3 && cur.parentElement; i++) {
    const r = rectOf(cur.parentElement);
    // 包装容器只在"比输入框宽不太多"时才有意义，否则那是整行布局，不是这个框
    if (r && r.h >= 28 && r.h <= 64 && (!own || r.w <= own.w * 1.8) && (!best || r.w >= best.w)) {
      best = r;
    }
    cur = cur.parentElement;
  }
  return best || own;
}

// 取元素的"人话名字"：优先无障碍标签、占位符，其次关联的 <label>，
// 再向上找最近的可点击祖先文字。输入框的 value 是用户输入，不能当名字。
function labelOf(el) {
  if (!el || !el.getAttribute) return "";

  const aria = el.getAttribute("aria-label");
  if (aria) return clean(aria);

  // 表单里 <label for="q">课程搜索</label> 的名字比 placeholder 的整句提示更好用，
  // 优先取它；placeholder 退到后面兜底
  if (el.id) {
    try {
      const bound = document.querySelector(`label[for="${CSS.escape(el.id)}"]`);
      if (bound && textOf(bound)) return textOf(bound);
    } catch (e) {
      // 极老浏览器没有 CSS.escape，忽略
    }
  }

  const attr =
    el.getAttribute("placeholder") ||
    el.getAttribute("title") ||
    el.getAttribute("alt");
  if (attr) return clean(attr);

  const wrapper = typeof el.closest === "function" ? el.closest("label") : null;
  if (wrapper && textOf(wrapper)) return textOf(wrapper);

  if (el.tagName === "INPUT" || el.tagName === "TEXTAREA" || el.tagName === "SELECT") {
    return clean(el.name || el.type || "");
  }

  let cur = el;
  for (let i = 0; i < 4 && cur && cur !== document.body; i++) {
    const t = textOf(cur);
    if (t && !isAggregated(t)) return t;
    cur = cur.parentElement;
  }

  // 新闻列表里的链接，标题带空格又比 18 字长，会被 isAggregated 当成"容器拼接文案"整个拒掉，
  // 成文里就只剩"点击【链接】"。链接自己的第一行文字是可信的，允许它并截断。
  const link = typeof el.closest === "function" ? el.closest("a") : null;
  if (link) {
    const firstLine = String(link.innerText || link.textContent || "")
      .split(/\n+/)
      .map((s) => s.trim())
      .find((s) => s.length >= 2);
    if (firstLine) return clean(firstLine).slice(0, 18);
  }
  return "";
}

function send(type, payload) {
  if (!extensionAlive()) {
    noteContextInvalidated();
    return;
  }
  try {
    console.log("[auto-tutorial] 上报事件：", type, payload.label || "");
    chrome.runtime.sendMessage({
      kind: "ui-event",
      type,
      url: location.href,
      title: document.title,
      vw: window.innerWidth,
      vh: window.innerHeight,
      dpr: window.devicePixelRatio,
      ...payload,
    });
  } catch (e) {
    // 扩展重载后上下文失效：本页旧脚本停用，等页面刷新后由新脚本接管
    noteContextInvalidated();
  }
}

// 点击后页面可能立刻开始跳转，等 click 上报再截图，抓到的可能已经是新页面。
// 所以在 pointerdown（比 click 更早、页面还没开始导航）先请 background 抢拍一张，
// click 事件到达时优先用这张。抢拍不落盘，没有紧跟 click 的会自己过期。
const PREFETCH_MIN_MS = 400;
let lastPrefetch = 0;

function requestPrefetch() {
  if (!recording) return;
  const now = Date.now();
  if (now - lastPrefetch < PREFETCH_MIN_MS) return;
  lastPrefetch = now;
  if (!extensionAlive()) {
    noteContextInvalidated();
    return;
  }
  try {
    chrome.runtime.sendMessage({ kind: "prefetch-shot", url: location.href });
  } catch (e) {
    noteContextInvalidated();
  }
}

// 鼠标点击和"回车提交/回车打开链接"都会触发页面跳转，两种情况都要在跳走之前抢拍。
// 回车本身也值得记一步：在输入框里回车是"提交/搜索"，会跟着一次页面跳转；
// 聚焦在按钮/链接上回车则等价于一次点击，交给 click 记，别重复成步。
document.addEventListener("pointerdown", requestPrefetch, true);
document.addEventListener(
  "keydown",
  (e) => {
    if (e.key !== "Enter" || e.repeat) return;
    requestPrefetch();
    if (!recording) return;
    const el = e.target;
    const tag = (el && el.tagName) || "";
    if (!/^(INPUT|TEXTAREA)$/.test(tag)) return;
    const r = fieldBox(el) || {};
    send("key", {
      x: r.x ?? 0,
      y: r.y ?? 0,
      w: r.w ?? 0,
      h: r.h ?? 0,
      tag: tag.toLowerCase(),
      label: labelOf(el),
      value: "Enter",
    });
  },
  true
);

document.addEventListener(
  "click",
  (e) => {
    if (!recording) return;
    const raw = e.target;
    const target = actionable(raw);
    const rawRect = /^(INPUT|TEXTAREA|SELECT)$/.test(raw.tagName || "")
      ? fieldBox(raw)
      : rectOf(raw);
    const actRect = target === raw ? null : rectOf(target);
    let r;
    if (rawRect && actRect) {
      // 祖先容器比原始元素大太多（外面套了大卡片/弹窗），保留更小的原始元素框
      r = actRect.w * actRect.h <= 3 * rawRect.w * rawRect.h ? actRect : rawRect;
    } else {
      r = actRect || rawRect || {
        x: Math.round(e.clientX),
        y: Math.round(e.clientY),
        w: 0,
        h: 0,
      };
    }
    const tagName = target && target.tagName ? target.tagName.toLowerCase() : "";
    // 点到了大容器空白处（表单/卡片背景）：不用整个容器的大框，退回点击位置的固定小框
    const GENERIC = new Set(["div", "form", "section", "span", "ul", "ol", "p", "article"]);
    let box = r;
    if (GENERIC.has(tagName) && r && r.h > 80) {
      box = { x: Math.round(e.clientX), y: Math.round(e.clientY), w: 210, h: 96 };
    }
    send("click", {
      x: box.x,
      y: box.y,
      w: box.w,
      h: box.h,
      tag: tagName,
      label: labelOf(target),
    });
  },
  true
);

// input 在打字过程中持续触发，400ms 防抖后上报一次，避免每个按键都生成一条事件；
// 失焦时的 change 再补一条，处理链会把同一输入框的两次输入合并为一步。
const INPUT_DEBOUNCE_MS = 400;
const inputTimers = new WeakMap();

document.addEventListener(
  "input",
  (e) => {
    if (!recording) return;
    const el = e.target;
    if (!el || !el.tagName) return;
    if (!/^(INPUT|TEXTAREA)$/.test(el.tagName)) return;
    // 文件选择框不走打字这条路径：选文件由 change 单独上报（带文件名）
    if (el.type === "checkbox" || el.type === "radio" || el.type === "hidden" || el.type === "file") {
      return;
    }

    clearTimeout(inputTimers.get(el));
    inputTimers.set(
      el,
      setTimeout(() => {
        if (!recording) return;
        const r = fieldBox(el) || {};
        send("input", {
          x: r.x ?? 0,
          y: r.y ?? 0,
          w: r.w ?? 0,
          h: r.h ?? 0,
          tag: el.tagName.toLowerCase(),
          label: labelOf(el),
          value: String(el.value || "").replace(/\s+/g, " ").trim().slice(0, 30),
        });
      }, INPUT_DEBOUNCE_MS)
    );
  },
  true
);

// 文件选择框只留文件名：浏览器给的是 C:\fakepath\作业.pdf 这种假路径，写进教程没意义
function fileNamesOf(el) {
  const files = Array.from(el.files || []);
  if (!files.length) return "";
  const names = files.map((f) => (f && f.name) || "").filter(Boolean);
  if (!names.length) return "";
  return names.length > 1 ? `${names[0]} 等 ${names.length} 个文件` : names[0];
}

// change 在输入框失焦 / 选择项改动 / 勾选时触发，对应"完成这一步操作"的时刻
document.addEventListener(
  "change",
  (e) => {
    if (!recording) return;
    const el = e.target;
    if (!el) return;

    const r = fieldBox(el) || {};
    const isCheck = el.type === "checkbox" || el.type === "radio";
    const isFile = el.type === "file";

    let type = "input";
    let value = "";
    if (isCheck) {
      type = "click";
      value = el.checked ? "勾选" : "取消勾选";
    } else if (isFile) {
      value = fileNamesOf(el);
    } else if (el.tagName === "SELECT") {
      const opt = el.options && el.options[el.selectedIndex];
      value = opt ? opt.text : String(el.value || "");
    } else {
      value = String(el.value || "");
    }

    send(type, {
      x: r.x ?? 0,
      y: r.y ?? 0,
      w: r.w ?? 0,
      h: r.h ?? 0,
      tag: isFile ? "file" : el.tagName ? el.tagName.toLowerCase() : "",
      label: labelOf(el),
      value: value.replace(/\s+/g, " ").trim().slice(0, 30),
    });
  },
  true
);

})();
