"""处理链自测：模拟扩展的真实产出（events.json + auto-tutorial/001_xxx.png）跑一遍

运行：python tools/pipeline_selftest.py
"""

from __future__ import annotations

import json
import shutil
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from pipeline.run import main as run_main  # noqa: E402


def main() -> int:
    tmp = Path(tempfile.mkdtemp(prefix="auto-tutorial-"))
    shots_dir = tmp / "shots"
    shots_dir.mkdir()

    src_shots = ROOT / "samples" / "shots"
    if not src_shots.exists():
        print("先运行 python tools/make_demo.py 生成演示截图")
        return 1

    # 按扩展的命名规则改名：auto-tutorial/001_<时间戳>.png
    mapping = {}
    for i, src in enumerate(sorted(src_shots.glob("*.png")), start=1):
        new_name = f"{i:03d}_17000000000{i}.png"
        shutil.copyfile(src, shots_dir / new_name)
        mapping[src.name] = f"auto-tutorial/{new_name}"

    # 按扩展的导出格式组装 events.json
    raw = json.loads((ROOT / "samples" / "events.json").read_text(encoding="utf-8"))
    events = []
    for ev in raw:
        ev = dict(ev)
        ev["shot"] = mapping.get(Path(ev.get("shot", "")).name, "")
        events.append(ev)

    events_path = tmp / "events.json"
    events_path.write_text(
        json.dumps(
            {"version": 1, "exported_at": "2026-01-01T00:00:00Z", "download_dir": "auto-tutorial", "events": events},
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )

    out_dir = tmp / "out"
    code = run_main(
        [
            "--events",
            str(events_path),
            "--shots",
            str(shots_dir),
            "--out",
            str(out_dir),
            "--title",
            "自测教程",
            "--format",
            "all",
        ]
    )
    if code != 0:
        print("处理链返回非 0")
        return 1

    steps = json.loads((out_dir / "steps.json").read_text(encoding="utf-8"))
    images = sorted((out_dir / "steps").glob("*.png"))
    md = (out_dir / "tutorial.md").read_text(encoding="utf-8")
    html_path = out_dir / "tutorial.html"
    html = html_path.read_text(encoding="utf-8") if html_path.exists() else ""
    review_path = out_dir / "review.html"
    review = review_path.read_text(encoding="utf-8") if review_path.exists() else ""

    problems = []
    if len(steps) != 5:
        problems.append(f"步骤数应为 5，实际 {len(steps)}")
    if len(images) != 5:
        problems.append(f"标注图应为 5 张，实际 {len(images)}")
    if "自测教程" not in md:
        problems.append("Markdown 标题没写进去")
    if not html_path.exists() or "自测教程" not in html:
        problems.append("HTML 导出缺失或标题没写进去")
    if not review_path.exists() or "steps-data" not in review:
        problems.append("复核页 review.html 缺失或未嵌入步骤数据")
    share_path = out_dir / "tutorial-share.md"
    if not share_path.exists():
        problems.append("单文件 Markdown（tutorial-share.md）没有生成")
    elif "data:image/png;base64" not in share_path.read_text(encoding="utf-8"):
        problems.append("单文件 Markdown 没有内联截图，转发出去还是裂图")
    if "cv" not in review or "mosaics" not in review:
        problems.append("复核页缺少手动马赛克工具")
    if 'data-act="up"' not in review or 'data-act="down"' not in review:
        problems.append("复核页缺少步骤上移/下移按钮")
    if "grip" not in review or "draggable" not in review:
        problems.append("复核页缺少拖拽排序手柄")
    if "buildToc" not in review or 'id="toc"' not in review:
        problems.append("复核页缺少步骤缩略导航")
    if "boxState" not in review:
        problems.append("复核页缺少可拖动/缩放的红框覆盖层")
    if 'id="title"' not in review:
        problems.append("复核页缺少可编辑的整体标题")
    if 'id="add"' not in review or "addfile" not in review:
        problems.append("复核页缺少「新增步骤」入口")
    if 'data-act="replace"' not in review:
        problems.append("复核页缺少「换图」按钮（缺图步骤补图用）")
    if "还没有截图" not in review:
        problems.append("缺图步骤在复核页没有空画布提示")
    if "title: titleVal" not in review:
        problems.append("复核页导出的 steps.json 没带上标题")
    if 'data-act="togglebox"' not in review:
        problems.append("复核页缺少「红框 开/关」按钮")
    if 'id="build"' not in review or "/api/build" not in review:
        problems.append("复核页缺少「保存并生成教程」入口（studio.py 一键成文）")
    try:
        import pipeline.studio as studio  # noqa: F401,E402

        if not hasattr(studio, "build_from_steps") or not hasattr(studio, "Handler"):
            problems.append("studio.py 结构不对，缺 build_from_steps / Handler")
    except Exception as exc:  # noqa: BLE001
        problems.append(f"studio.py 导入失败：{type(exc).__name__}: {exc}")
    if "s.box_on = card._boxOn" not in review:
        problems.append("复核页导出没写 box_on：关掉的红框会被当成默认开")
    # 复核页导出格式（带标题 + 手工补的内联图）再跑一遍二次成文
    import base64

    first_shot = sorted(shots_dir.glob("*.png"))[0]
    b64 = base64.b64encode(first_shot.read_bytes()).decode("ascii")
    manual_doc = {
        "title": "复核页标题",
        "steps": [
            {"index": 1, "kind": "click", "label": "课程搜索", "text": "点击【课程搜索】",
             "image": "", "source": "", "box": None, "mosaics": []},
            {"index": 2, "kind": "manual", "label": "手动添加", "text": "补充：手动插入的一步",
             "image": "data:image/png;base64," + b64, "source": "", "box": [100, 100, 400, 220]},
        ],
    }
    manual_path = tmp / "manual.json"
    manual_path.write_text(json.dumps(manual_doc, ensure_ascii=False), encoding="utf-8")
    out2 = tmp / "out-manual"
    run_main(["--steps", str(manual_path), "--shots", str(shots_dir),
              "--out", str(out2), "--format", "md"])
    md2 = (out2 / "tutorial.md").read_text(encoding="utf-8")
    if "复核页标题" not in md2:
        problems.append("steps.json 里的标题没有透传成文")
    if not (out2 / "steps" / "002.png").exists():
        problems.append("复核页手动补的内联图没有落成文件")
    steps2 = json.loads((out2 / "steps.json").read_text(encoding="utf-8"))
    if not steps2[0].get("placeholder"):
        problems.append("缺图步骤没标记 placeholder，复核页会误当成有图")
    if steps2[1].get("box_on") is not False:
        problems.append("手动补的图没按「默认不画框」处理（应写 box_on=false）")

    # 红框开关：关掉之后，图上只剩左上角序号，不该再有红色边框
    from PIL import Image

    def _red_pixels(p) -> int:
        im = Image.open(p).convert("RGB")
        return sum(1 for r, g, b in im.getdata() if r > 180 and g < 80 and b < 80)

    doc_on = {
        "title": "红框开关",
        "steps": [
            {"index": 1, "kind": "manual", "label": "x", "text": "开了框的一步",
             "image": "data:image/png;base64," + b64, "source": "",
             "box": [100, 100, 400, 220], "box_on": True},
            {"index": 2, "kind": "manual", "label": "x", "text": "关掉框的一步",
             "image": "data:image/png;base64," + b64, "source": "",
             "box": [100, 100, 400, 220], "box_on": False},
        ],
    }
    on_path = tmp / "boxon.json"
    on_path.write_text(json.dumps(doc_on, ensure_ascii=False), encoding="utf-8")
    out3 = tmp / "out-boxon"
    run_main(["--steps", str(on_path), "--shots", str(shots_dir),
              "--out", str(out3), "--format", "md"])
    red_on = _red_pixels(out3 / "steps" / "001.png")
    red_off = _red_pixels(out3 / "steps" / "002.png")
    if red_on <= red_off:
        problems.append(f"红框开关没生效：开框{red_on}个红像素 vs 关框{red_off}个")
    if red_off > 1500:
        problems.append(f"关掉红框后图上仍有大片红色（{red_off} 像素），框没去掉")
    steps3 = json.loads((out3 / "steps.json").read_text(encoding="utf-8"))
    if steps3[1].get("box"):
        problems.append("关掉红框的步骤仍保留了框坐标")

    # 整页快照（nav）默认只标序号；但复核页手动开了框就必须照着画，不能悄悄忽略
    doc_nav = {
        "title": "整页快照开关",
        "steps": [
            {"index": 1, "kind": "nav", "label": "x", "text": "整页快照 关框",
             "image": "data:image/png;base64," + b64, "source": "", "box_on": False},
            {"index": 2, "kind": "nav", "label": "x", "text": "整页快照 开框",
             "image": "data:image/png;base64," + b64, "source": "", "box_on": True,
             "box": [150, 120, 480, 300]},
        ],
    }
    nav_path = tmp / "navbox.json"
    nav_path.write_text(json.dumps(doc_nav, ensure_ascii=False), encoding="utf-8")
    out4 = tmp / "out-navbox"
    run_main(["--steps", str(nav_path), "--shots", str(shots_dir),
              "--out", str(out4), "--format", "md"])
    if _red_pixels(out4 / "steps" / "002.png") <= _red_pixels(out4 / "steps" / "001.png"):
        problems.append("整页快照手动打开的红框被忽略，成文时没画出来")

    for word in ("登录", "学号", "选课", "提交", "计算机学院"):
        if word not in md:
            problems.append(f"步骤文字缺少【{word}】")
    if "选择【计算机学院】" not in md:
        problems.append("下拉选择文案未写成「选择【选项】」")

    # 输入框里回车提交：单独成一步「在【X】按下 Enter」
    from pipeline.frames import build_steps  # noqa: E402

    enter_step = build_steps(
        [{
            "type": "key", "url": "u", "tag": "input", "label": "搜索框", "value": "Enter",
            "x": 1, "y": 1, "w": 100, "h": 30, "dpr": 1, "ts": 1,
        }]
    )[0]
    if enter_step.action_text != "在【搜索框】按下 Enter":
        problems.append(f"回车提交文案不对：{enter_step.action_text}")

    # 文件选择框：只写文件名，不能出现 C:\fakepath\
    file_step = build_steps(
        [{
            "type": "input", "url": "u", "tag": "file", "label": "上传作业框", "value": "作业.pdf",
            "x": 1, "y": 1, "w": 100, "h": 30, "dpr": 1, "ts": 1,
        }]
    )[0]
    if "作业.pdf" not in file_step.action_text or "fakepath" in file_step.action_text:
        problems.append(f"文件选择文案不对：{file_step.action_text}")

    # 选完文件浏览器还会补一条 C:\fakepath\xxx 的 input 事件，不能让它把文案改回"输入内容"
    file_pair = build_steps([
        {"type": "input", "url": "u", "tag": "file", "label": "上传作业文件", "value": "steps.json",
         "x": 1, "y": 1, "w": 100, "h": 30, "dpr": 1, "ts": 1},
        {"type": "input", "url": "u", "tag": "input", "label": "上传作业文件",
         "value": "C:\\fakepath\\steps.json", "x": 1, "y": 1, "w": 100, "h": 30, "dpr": 1, "ts": 401},
    ])
    if (
        len(file_pair) != 1
        or "fakepath" in file_pair[0].action_text
        or "steps.json" not in file_pair[0].action_text
    ):
        problems.append(f"文件选择框被假路径污染：{[s.action_text for s in file_pair]}")

    # 回车后浏览器补的"点击提交按钮"和 input change 只是回声，不能多出两步
    echo_steps = build_steps([
        {"type": "key", "url": "u", "tag": "input", "label": "搜索框", "value": "Enter",
         "x": 40, "y": 20, "w": 300, "h": 30, "dpr": 1, "ts": 100, "shot": "a.png"},
        {"type": "click", "url": "u", "tag": "button", "label": "搜索",
         "x": 360, "y": 20, "w": 60, "h": 30, "dpr": 1, "ts": 101, "shot": "b.png"},
        {"type": "input", "url": "u", "tag": "input", "label": "搜索框", "value": "软工",
         "x": 40, "y": 20, "w": 300, "h": 30, "dpr": 1, "ts": 101, "shot": "c.png"},
    ])
    if len(echo_steps) != 1 or "按下 Enter" not in echo_steps[0].action_text:
        tail = echo_steps[0].action_text if echo_steps else ""
        problems.append(f"回车回声没合干净：{len(echo_steps)} 步 / {tail}")

    # 带空格的中文标题不能被当成"容器拼接文案"退回成「链接」
    title_step = build_steps([{
        "type": "click", "url": "u", "tag": "a", "label": "软件工程实践 · 课程主页",
        "x": 1, "y": 1, "w": 100, "h": 20, "dpr": 1, "ts": 1,
    }])[0]
    if "软件工程实践" not in title_step.action_text:
        problems.append(f"带空格标题被误判成聚合文案：{title_step.action_text}")

    # 录制开头别的标签页恰好加载完会冒出一条无截图、tabId 只出现一次的导航，不是用户操作
    stray = build_steps([
        {"type": "nav", "url": "http://other/", "title": "无关页面", "tabId": 9,
         "x": 0, "y": 0, "w": 0, "h": 0, "dpr": 1, "ts": 100},
        {"type": "click", "url": "http://site/", "tag": "input", "label": "课程搜索", "tabId": 8,
         "x": 1, "y": 1, "w": 100, "h": 30, "dpr": 1, "ts": 200, "shot": "a.png"},
    ])
    if any(s.kind == "nav" for s in stray):
        problems.append(f"录制开头的无关导航仍然成步：{len(stray)} 步")

    # placeholder 写成整句操作提示时退回通用名字，别把整句塞进文案
    hint_step = build_steps([{
        "type": "input", "url": "u", "tag": "input", "label": "在这里输入，然后按 Enter",
        "value": "软工", "x": 1, "y": 1, "w": 100, "h": 30, "dpr": 1, "ts": 1,
    }])[0]
    if "在这里输入" in hint_step.action_text:
        problems.append(f"操作提示句没退回通用名字：{hint_step.action_text}")

    # 输入类内容必须不泄露具体填写值
    from pipeline.frames import build_steps  # noqa: E402
    mask_step = build_steps(
        [{
            "type": "input", "url": "u", "label": "请输入密码", "value": "secret123",
            "x": 1, "y": 1, "w": 100, "h": 30, "dpr": 1, "ts": 1,
        }]
    )[0]
    if "secret123" in mask_step.action_text:
        problems.append("密码明文出现在步骤文字里")
    if mask_step.value != "••••••":
        problems.append("中间结果里的密码未打码")

    acct_step = build_steps(
        [{
            "type": "input", "url": "u", "label": "请输入账号", "value": "13700001111",
            "x": 1, "y": 1, "w": 100, "h": 30, "dpr": 1, "ts": 1,
        }]
    )[0]
    if "13700001111" in acct_step.action_text:
        problems.append("账号明文出现在步骤文字里")
    if acct_step.value:
        problems.append("账号具体值残留在中间结果里")

    # 标签本身就是名词时不该写成「在【搜索框】输入搜索框」
    box_step = build_steps(
        [{
            "type": "input", "url": "u", "label": "搜索框", "value": "江苏科技大学",
            "x": 1, "y": 1, "w": 100, "h": 30, "dpr": 1, "ts": 1,
        }]
    )[0]
    if "输入搜索框" in box_step.action_text or "搜索框】输入搜索框" in box_step.action_text:
        problems.append(f"输入类文案重复了标签：{box_step.action_text}")
    if "20230001" in md:
        problems.append("演示账号值残存在教程 Markdown 里")

    # 同一输入框的两次输入（防抖批次 + 失焦 change）合并为一步
    dup_input = build_steps([
        {"type": "input", "url": "u", "label": "学号", "value": "a",
         "x": 360, "y": 260, "w": 320, "h": 48, "dpr": 1, "ts": 1},
        {"type": "input", "url": "u", "label": "学号", "value": "b",
         "x": 360, "y": 260, "w": 320, "h": 48, "dpr": 1, "ts": 500},
    ])
    if len(dup_input) != 1:
        problems.append("同一输入框的两次输入未合并为一步")

    # 下拉框文案：选择【所选选项】，且选项值保留
    sel = build_steps([
        {"type": "input", "url": "u", "tag": "select", "label": "学院",
         "value": "计算机学院", "x": 1, "y": 1, "w": 100, "h": 30, "dpr": 1, "ts": 1},
    ])[0]
    if "选择【计算机学院】" not in sel.action_text:
        problems.append("下拉选择文案模板不对")
    if sel.value != "计算机学院":
        problems.append("下拉选项文字未保留")

    # 复核二次读入：steps.json -> Step 列表，步骤数与文案保留
    from pipeline.frames import load_steps, steps_from_dicts, Step  # noqa: E402
    rt_steps = load_steps(out_dir / "steps.json")
    if len(rt_steps) != 5:
        problems.append(f"复核二次读入应为 5 步，实际 {len(rt_steps)}")
    elif rt_steps[0].action_text != steps[0]["text"]:
        problems.append("复核二次读入后步骤文案丢失")

    # 马赛克区域 / 红框坐标 / 疑似标记随 steps.json 保存并读回
    ms = Step(label="测试", mosaics=[{"x": 10, "y": 20, "w": 80, "h": 30}],
              box=[1, 2, 3, 4], suspect=True)
    rt = steps_from_dicts([ms.to_dict()])[0]
    if rt.mosaics != ms.mosaics:
        problems.append("马赛克区域未随 steps.json 保存/读回")
    if rt.box != [1, 2, 3, 4]:
        problems.append("红框坐标未随 steps.json 保存/读回")
    if not rt.suspect:
        problems.append("疑似游离点击标记未随 steps.json 保存/读回")

    # 缺图占位图可正常生成
    from pipeline.annotate import make_placeholder  # noqa: E402
    ph = tmp / "ph.png"
    make_placeholder(Step(index=9, label="缺图"), ph)
    if not ph.exists() or ph.stat().st_size < 1000:
        problems.append("缺图占位图生成失败")

    # 重复帧去重：同控件同图合并为一步
    from pipeline.frames import Step, dedupe_similar_frames  # noqa: E402
    dup = dedupe_similar_frames(
        [
            Step(label="提交", x=100, y=100, w=120, h=40, dpr=1, source="001.png", image="001.png"),
            Step(label="提交", x=100, y=100, w=120, h=40, dpr=1, source="001.png", image="001.png"),
        ],
        src_shots,
    )
    if len(dup) != 1:
        problems.append("同控件重复帧未合并")

    # 跨页跳转：每到达一个新页面都插一步，且顺序跟在触发它的操作后面
    nav_steps = build_steps([
        {"type": "click", "url": "https://s.example/list", "label": "计算机学院",
         "x": 300, "y": 200, "w": 200, "h": 40, "dpr": 1, "ts": 1},
        {"type": "nav", "url": "https://s.example/detail/1", "title": "课程详情 - 教务系统",
         "x": 700, "y": 400, "vw": 1400, "vh": 800, "dpr": 1, "ts": 2000,
         "shot": "auto-tutorial/004_nav.png"},
    ])
    if len(nav_steps) != 2 or nav_steps[-1].kind != "nav":
        problems.append("跨页跳转后的落地页未补成一步")
    elif "课程详情" not in nav_steps[-1].action_text:
        problems.append(f"落地页步骤文案不对：{nav_steps[-1].action_text}")
    elif " - 教务系统" in nav_steps[-1].label:
        problems.append("落地页标题的站点后缀未清理")

    # 落地页之后还有操作：这一步也要保留（从搜索引擎点进官网，不能消失）
    mid_nav = build_steps([
        {"type": "click", "url": "https://s.example/search", "label": "江苏科技大学",
         "x": 100, "y": 100, "w": 80, "h": 30, "dpr": 1, "ts": 1},
        {"type": "nav", "url": "https://www.just.edu.cn/", "title": "江苏科技大学",
         "x": 700, "y": 400, "vw": 1400, "vh": 800, "dpr": 1, "ts": 2000,
         "shot": "auto-tutorial/002_nav.png"},
        {"type": "click", "url": "https://www.just.edu.cn/", "label": "学校概况",
         "x": 300, "y": 200, "w": 200, "h": 40, "dpr": 1, "ts": 3000},
    ])
    if [s.kind for s in mid_nav] != ["click", "nav", "click"]:
        problems.append(f"跨页流程步骤顺序不对：{[s.kind for s in mid_nav]}")
    elif "江苏科技大学" not in mid_nav[1].action_text:
        problems.append("从搜索页跳官网这一步文案不对")

    # 同一页面刷新/重复上报的 nav 不该多出一步
    refresh_nav = build_steps([
        {"type": "click", "url": "https://www.just.edu.cn/", "label": "学校概况",
         "x": 300, "y": 200, "w": 200, "h": 40, "dpr": 1, "ts": 1},
        {"type": "nav", "url": "https://www.just.edu.cn/", "title": "江苏科技大学",
         "x": 700, "y": 400, "vw": 1400, "vh": 800, "dpr": 1, "ts": 2000,
         "shot": "auto-tutorial/002_nav.png"},
    ])
    if any(s.kind == "nav" for s in refresh_nav):
        problems.append("同页刷新不应生成落地页步骤")

    # 到达页没截到图也要成步（成文出占位图），不能整步丢掉——否则读者会遇到莫名跳页
    nav_no_shot = build_steps([
        {"type": "click", "url": "https://a.example/", "label": "进入", "tag": "a",
         "x": 1, "y": 1, "w": 100, "h": 30, "dpr": 1, "ts": 1, "shot": "001.png"},
        {"type": "nav", "url": "https://a.example/dept/", "title": "部门", "ts": 1700,
         "vw": 0, "vh": 0, "dpr": 1, "x": 0, "y": 0, "w": 0, "h": 0, "shot": ""},
    ])
    if len(nav_no_shot) != 2:
        problems.append(f"没截到图的到达页被整步丢掉（应 2 步，实际 {len(nav_no_shot)}）")
    elif nav_no_shot[1].kind != "nav":
        problems.append("没截到图的到达页步骤类型不对")

    # 落地页步骤的标注图：不画红框（box 为空），但要有图
    from pipeline.annotate import crop_and_mark  # noqa: E402
    real_shot = sorted(src_shots.glob("*.png"))[0]
    nav_step = Step(index=7, kind="nav", label="课程详情", x=300, y=200, dpr=1,
                    source=str(real_shot))
    nav_out = tmp / "nav_marked.png"
    crop_and_mark(real_shot, nav_step, nav_out)
    if not nav_out.exists() or nav_out.stat().st_size < 1000:
        problems.append("落地页步骤的标注图生成失败")
    if nav_step.box:
        problems.append("落地页步骤不应带红框坐标")

    shutil.rmtree(tmp, ignore_errors=True)

    if problems:
        print("FAIL")
        for p in problems:
            print(" -", p)
        return 1

    print("PASS：5 步骤 + 5 张标注图，Markdown（含单文件版）/ HTML / 复核页 / 回车与文件文案 / 红框回写校验通过")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
