// 扩展面板：显示录制状态，按钮开录/结束，另可单独导出 events.json
// 有面板之后 icon 不再直接开录（MV3 里 default_popup 会吃掉 action.onClicked）

const dotEl = document.getElementById("dot");
const stateEl = document.getElementById("state");
const countEl = document.getElementById("count");
const toggleEl = document.getElementById("toggle");
const resumeEl = document.getElementById("resume");
const exportEl = document.getElementById("export");
const warnEl = document.getElementById("warn");

// 浏览器内部页面既注入不了脚本，也截不到图，在这里开始录制会是空的
const RESTRICTED = /^(edge|chrome|about|devtools|extension|view-source):/;

let recording = false;
let count = 0;
// 上次的记录还没导出就点「开始录制」会把它清掉，先让按钮变成一次确认
let confirmNew = false;

function render() {
  dotEl.className = recording ? "dot on" : "dot";
  stateEl.textContent = recording ? "录制中" : "未录制";
  if (!recording && count > 0 && confirmNew) {
    toggleEl.textContent = `再点一次 · 清空 ${count} 条重新录`;
    toggleEl.style.background = "#b45309";
  } else {
    toggleEl.textContent = recording ? "结束录制并导出" : "开始录制";
    toggleEl.style.background = recording ? "#374151" : "#d93025";
  }
  exportEl.disabled = count === 0;
  exportEl.style.opacity = count === 0 ? ".5" : "1";
  exportEl.style.cursor = count === 0 ? "not-allowed" : "pointer";
  // 上次录到一半中断（等验证码超时、关浏览器）：给一个接着录的入口，别让前面的步骤白丢
  const canResume = !recording && count > 0;
  resumeEl.style.display = canResume ? "block" : "none";
  resumeEl.textContent = `继续上次录制（已有 ${count} 条）`;
}

async function refresh() {
  const data = await chrome.storage.local.get(["recording", "events"]);
  recording = !!data.recording;
  count = Array.isArray(data.events) ? data.events.length : 0;
  countEl.textContent = recording ? `已记录 ${count} 条事件` : count ? `上次共 ${count} 条事件` : "";
  render();
}

async function checkPage() {
  try {
    const [tab] = await chrome.tabs.query({ active: true, currentWindow: true });
    const url = (tab && tab.url) || "";
    if (!url || RESTRICTED.test(url)) {
      warnEl.textContent = "当前是浏览器内部页面（起始页/设置页/扩展页），这里无法录制，也没有截图。请先切换到要录的网页，再点开始录制。";
      warnEl.classList.add("show");
      return false;
    }
  } catch (e) {
    // 查不到就当可录
  }
  warnEl.classList.remove("show");
  return true;
}

toggleEl.addEventListener("click", async () => {
  if (recording) {
    await chrome.runtime.sendMessage({ kind: "toggle-recording" });
    // 结束录制会触发下载，面板随后失效
    window.close();
    return;
  }
  if (!(await checkPage())) return;
  // 还有没导出的记录时，第一次点击只把按钮切成"再点一次"，避免手快把上次的步骤清空
  if (count > 0 && !confirmNew) {
    confirmNew = true;
    render();
    return;
  }
  confirmNew = false;
  await chrome.runtime.sendMessage({ kind: "toggle-recording" });
  await refresh();
});

resumeEl.addEventListener("click", async () => {
  confirmNew = false;
  if (!(await checkPage())) return;
  await chrome.runtime.sendMessage({ kind: "resume-recording" });
  await refresh();
});

exportEl.addEventListener("click", async () => {
  await chrome.runtime.sendMessage({ kind: "export-events" });
});

chrome.storage.onChanged.addListener((changes, area) => {
  if (area === "local" && ("recording" in changes || "events" in changes)) refresh();
});

refresh();
checkPage();
