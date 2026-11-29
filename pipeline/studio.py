r"""一条命令常驻，把「录制 → 成文 → 复核 → 再成文」串起来

    python pipeline\studio.py --shots "E:\auto-tutorial" --out output\latest

做两件事：
1. 盯着截图目录里的 events.json，录制一结束（文件被重写）就自动成文；
2. 起一个本地小服务，复核页点「保存并生成教程」直接把改完的步骤重跑一遍，
   不用再导出 steps.json、再敲 run.py。

浏览器沙箱碰不到本地文件，也没法起进程，所以这一步必须有个常驻的 Python 进程；
关掉这个窗口服务就停了，复核页会提示连不上本地服务、回退到「导出 + 命令行」。
"""

from __future__ import annotations

import argparse
import json
import sys
import threading
import time
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from run import main as run_main  # noqa: E402

STATE = {
    "shots": "",
    "out": "",
    "events": "",
    "port": 8766,
    "last": None,   # 上一次成文用的 (mtime_ns, size)
}
BUILD_LOCK = threading.Lock()

_CTYPES = {
    ".html": "text/html; charset=utf-8",
    ".md": "text/plain; charset=utf-8",
    ".json": "application/json; charset=utf-8",
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
}


def build(argv: list[str], label: str) -> bool:
    """跑一次成文。串行执行，避免录制连续触发时互相踩输出目录。"""
    with BUILD_LOCK:
        print(f"\n[{time.strftime('%H:%M:%S')}] {label}")
        try:
            run_main(argv)
            return True
        except SystemExit as exc:  # run.py 里 argparse 出错会抛这个
            print(f"成文中断：{exc}")
        except Exception as exc:  # noqa: BLE001
            print(f"成文失败：{type(exc).__name__}: {exc}")
            print("常见原因：输出的 tutorial.docx 正在 Word 里打开，关掉再试。")
        return False


def build_from_events() -> bool:
    events = Path(STATE["events"])
    if not events.exists():
        return False
    st = events.stat()
    STATE["last"] = (st.st_mtime_ns, st.st_size)
    return build(
        [
            "--events", str(events),
            "--shots", STATE["shots"],
            "--out", STATE["out"],
            "--format", "all",
        ],
        f"检测到录制结果 {events.name}，自动成文",
    )


def build_from_steps(doc: dict) -> dict:
    out = Path(STATE["out"])
    out.mkdir(parents=True, exist_ok=True)
    steps_path = out / "steps.json"
    steps_path.write_text(
        json.dumps(doc, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    ok = build(
        [
            "--steps", str(steps_path),
            "--shots", STATE["shots"],
            "--out", str(out),
            "--format", "all",
        ],
        "复核页提交的修改，重新成文",
    )
    if not ok:
        return {"ok": False, "error": "成文失败，看服务窗口里的报错"}
    try:
        saved = json.loads(steps_path.read_text(encoding="utf-8"))
        if isinstance(saved, dict):
            saved = saved.get("steps", [])
        missing = sum(1 for s in saved if isinstance(s, dict) and s.get("placeholder"))
    except Exception:  # noqa: BLE001
        missing = 0
        saved = []
    return {"ok": True, "steps": len(saved), "missing": missing}


class StudioServer(ThreadingHTTPServer):
    """Windows 上 allow_reuse_address 会让"端口已被占用"也绑定成功，
    两个实例抢同一端口、只有一个能收请求。关掉它，冲突才真的能被发现。"""

    allow_reuse_address = False
    daemon_threads = True


class Handler(BaseHTTPRequestHandler):
    server_version = "AutoTutorialStudio"
    # 半开连接别一直占着线程；浏览器空闲久了会留下死 socket
    timeout = 20

    def log_message(self, fmt, *args):  # 别刷屏
        pass

    def _send(self, code: int, body: bytes, ctype: str = "application/json; charset=utf-8"):
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        # 明确告诉浏览器"这条连接用完就关"：HTTP/1.0 靠关连接表示结束，
        # 浏览器若误以为可复用，闲置一阵后再请求就会 Failed to fetch
        self.send_header("Connection", "close")
        self.end_headers()
        self.close_connection = True
        self.wfile.write(body)

    def _json(self, code: int, obj: dict):
        self._send(code, json.dumps(obj, ensure_ascii=False).encode("utf-8"))

    def do_GET(self):  # noqa: N802
        path = self.path.split("?", 1)[0]
        if path == "/api/ping":
            self._json(200, {"ok": True, "port": STATE.get("port")})
            return
        if path in ("/", ""):
            path = "/review.html"
        base = Path(STATE["out"]).resolve()
        target = (base / path.lstrip("/")).resolve()
        if target != base and base not in target.parents:
            self._json(403, {"ok": False, "error": "路径不合法"})
            return
        if not target.exists() or target.is_dir():
            self._json(404, {"ok": False, "error": f"还没生成：{path}"})
            return
        ctype = _CTYPES.get(target.suffix.lower(), "application/octet-stream")
        self._send(200, target.read_bytes(), ctype)

    def do_POST(self):  # noqa: N802
        if self.path.split("?", 1)[0] != "/api/build":
            self._json(404, {"ok": False, "error": "未知接口"})
            return
        try:
            length = int(self.headers.get("Content-Length") or 0)
            doc = json.loads(self.rfile.read(length) or b"{}")
            if not isinstance(doc, dict) or not isinstance(doc.get("steps"), list):
                raise ValueError("提交的内容缺少 steps 数组")
        except Exception as exc:  # noqa: BLE001
            self._json(400, {"ok": False, "error": f"请求内容不对：{exc}"})
            return
        self._json(200, build_from_steps(doc))


def watch_loop(stop: threading.Event, interval: float = 2.0):
    events = Path(STATE["events"])
    while not stop.is_set():
        if events.exists():
            st = events.stat()
            key = (st.st_mtime_ns, st.st_size)
            if key != STATE["last"]:
                time.sleep(1.0)  # 等扩展把文件写完
                if build_from_events():
                    print(f"复核页：http://127.0.0.1:{STATE['port']}/  （刷新即可看到新内容）")
        stop.wait(interval)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="录制完自动成文，并在复核页里直接重跑")
    parser.add_argument("--shots", required=True,
                        help="截图目录（录制时 events.json 旁边那个，例如 E:\\auto-tutorial）")
    parser.add_argument("--out", default="output/latest", help="输出目录，默认 output/latest")
    parser.add_argument("--events", default="", help="events.json 路径，默认取截图目录下的 events.json")
    parser.add_argument("--port", type=int, default=8766, help="本地服务端口，默认 8766")
    parser.add_argument("--no-open", action="store_true", help="不自动打开浏览器")
    args = parser.parse_args(argv)

    shots = Path(args.shots).resolve()
    out = Path(args.out).resolve()
    events = Path(args.events).resolve() if args.events else shots / "events.json"

    if not shots.exists():
        print(f"截图目录不存在：{shots}")
        return 1
    out.mkdir(parents=True, exist_ok=True)

    # 端口被占就自动往后顺延：别人机器上 8766 常被别的程序占着，
    # 直接退出会让人以为"脚本坏了"，其实只是端口冲突。
    server = None
    port = args.port
    for p in range(args.port, args.port + 20):
        try:
            server = StudioServer(("127.0.0.1", p), Handler)
            port = p
            break
        except OSError:
            continue
    if server is None:
        print(f"端口 {args.port}-{args.port + 19} 都被占用，请用 --port 换一段端口")
        return 1

    STATE.update(shots=str(shots), out=str(out), events=str(events), port=port)
    if port != args.port:
        print(f"端口 {args.port} 被占用，改用 {port}"
              f"（若上一个 start.cmd 窗口还开着，直接用它那个地址就行）")
    threading.Thread(target=server.serve_forever, daemon=True).start()
    print(f"本地服务已启动：http://127.0.0.1:{port}/")
    print(f"盯着：{events}")
    print(f"输出到：{out}")

    if events.exists():
        build_from_events()
        print(f"复核页：http://127.0.0.1:{port}/")
        if not args.no_open:
            webbrowser.open(f"http://127.0.0.1:{port}/")
    else:
        print("还没找到 events.json：录制一次、点「结束录制」导出后会自动成文。")

    stop = threading.Event()
    try:
        watch_loop(stop)
    except KeyboardInterrupt:
        pass
    finally:
        stop.set()
        server.shutdown()
        print("\n服务已停止。")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
