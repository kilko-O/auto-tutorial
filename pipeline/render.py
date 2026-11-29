"""步骤列表 -> 文档

默认输出 Markdown；装了 python-docx 时也可以直接出 Word；另支持静态 HTML。
"""

from __future__ import annotations

import base64
import json
from datetime import datetime
from html import escape
from pathlib import Path


def render_markdown(steps, out_path: str | Path, title: str, image_dir: str = "steps") -> Path:
    out_path = Path(out_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)

    lines = [f"# {title}", ""]
    lines.append(f"> 共 {len(steps)} 个步骤 · 生成于 {datetime.now():%Y-%m-%d %H:%M}")
    lines.append("")

    for step in steps:
        lines.append(f"## {step.index}. {step.action_text}")
        lines.append("")
        if step.image:
            lines.append(f"![步骤 {step.index}]({image_dir}/{step.image})")
        else:
            lines.append("> 缺少对应截图")
        lines.append("")

    out_path.write_text("\n".join(lines).rstrip() + "\n", encoding="utf-8")
    return out_path


def _img_data_uri(path: Path) -> str:
    """把标注图内联成 base64，导出的 HTML 才能单独发给别人、单独打开也有图。"""
    try:
        raw = path.read_bytes()
    except OSError:
        return ""
    return "data:image/png;base64," + base64.b64encode(raw).decode("ascii")


def render_markdown_share(steps, out_path: str | Path, title: str, image_dir: str = "steps") -> Path:
    """单文件 Markdown：截图以 base64 内联，转发这一个 .md 就能看到图。

    普通 tutorial.md 引用的是 steps/ 下的相对路径，单发出去图全裂；
    要分享就用这个文件（体积大一些，换来"一个文件走天下"）。
    """
    out_path = Path(out_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    image_dir = Path(image_dir)

    lines = [f"# {title}", ""]
    lines.append(f"> 共 {len(steps)} 个步骤 · 生成于 {datetime.now():%Y-%m-%d %H:%M}")
    lines.append("> 单文件版：截图已内联在本文件里，可直接转发给他人")
    lines.append("")

    for step in steps:
        lines.append(f"## {step.index}. {step.action_text}")
        lines.append("")
        uri = _img_data_uri(image_dir / step.image) if step.image else ""
        if uri:
            lines.append(f"![步骤 {step.index}]({uri})")
        elif step.image:
            lines.append(f"> 缺少对应截图（{step.image}）")
        else:
            lines.append("> 缺少对应截图")
        lines.append("")

    out_path.write_text("\n".join(lines).rstrip() + "\n", encoding="utf-8")
    return out_path


def render_html(steps, out_path: str | Path, title: str, image_dir: str = "steps") -> Path:
    """导出单文件静态 HTML：图片内联成 data URI，不依赖 steps/ 目录。"""
    out_path = Path(out_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)

    cards = []
    for step in steps:
        src = ""
        if step.image:
            base = Path(image_dir)
            cand = (base if base.is_absolute() else out_path.parent / base) / f"{step.image}"
            src = _img_data_uri(cand)
        if src:
            media = f'<img src="{src}" alt="步骤 {step.index}">'
        elif step.image:
            # 内联失败（图不在预期位置）时退回相对路径，至少同目录打开还能看到
            media = f'<img src="{escape(f"{image_dir}/{step.image}")}" alt="步骤 {step.index}">'
        else:
            media = '<p class="missing">缺少对应截图</p>'
        cards.append(
            "<section class=\"step\">"
            f"<h2><span class=\"no\">{step.index}</span> {escape(step.action_text)}</h2>"
            f"{media}</section>"
        )

    doc = f"""<!doctype html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{escape(title)}</title>
<style>
  body {{ margin: 0; background: #f3f4f6; color: #1f2937;
         font-family: "Microsoft YaHei", system-ui, sans-serif; }}
  main {{ max-width: 860px; margin: 0 auto; padding: 32px 20px 64px; }}
  h1 {{ font-size: 28px; margin: 0 0 8px; }}
  .meta {{ color: #6b7280; margin: 0 0 28px; }}
  .step {{ background: #fff; border-radius: 12px; padding: 20px 22px;
          margin-bottom: 20px; box-shadow: 0 1px 3px rgba(0,0,0,.08); }}
  .step h2 {{ font-size: 18px; margin: 0 0 14px; display: flex; align-items: center; gap: 10px; }}
  .no {{ display: inline-flex; align-items: center; justify-content: center;
        width: 26px; height: 26px; border-radius: 50%; background: #d93025;
        color: #fff; font-size: 15px; flex: none; }}
  .step img {{ max-width: 100%; border: 1px solid #e5e7eb; border-radius: 8px; }}
  .missing {{ color: #9ca3af; }}
</style>
</head>
<body>
<main>
  <h1>{escape(title)}</h1>
  <p class="meta">共 {len(steps)} 个步骤 · 生成于 {datetime.now():%Y-%m-%d %H:%M}</p>
  {''.join(cards)}
</main>
</body>
</html>"""

    out_path.write_text(doc, encoding="utf-8")
    return out_path


def render_docx(steps, out_path: str | Path, title: str, image_dir: str = "steps") -> Path | None:
    """导出 Word；未安装 python-docx 时返回 None。"""
    try:
        from docx import Document
        from docx.shared import Cm
    except ImportError:
        return None

    out_path = Path(out_path)
    doc = Document()
    doc.add_heading(title, level=1)
    doc.add_paragraph(f"共 {len(steps)} 个步骤，生成于 {datetime.now():%Y-%m-%d %H:%M}")

    base = out_path.parent
    for step in steps:
        doc.add_heading(f"{step.index}. {step.action_text}", level=2)
        image_path = base / image_dir / step.image
        if step.image and image_path.exists():
            doc.add_picture(str(image_path), width=Cm(14))
        else:
            doc.add_paragraph("缺少对应截图")

    doc.save(out_path)
    return out_path


def render_review(steps, out_path: str | Path, title: str, image_dir: str = "steps") -> Path:
    """生成人工复核页：展示成品标注图，可删步、改文案、手动框选马赛克，导出 steps.json。"""
    out_path = Path(out_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)

    payload = [s.to_dict() for s in steps]
    embedded = json.dumps(payload, ensure_ascii=False, indent=2).replace("<", "\\u003c")

    doc = f"""<!doctype html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>复核 · {escape(title)}</title>
<style>
  body {{ margin: 0; background: #f3f4f6; color: #1f2937;
         font-family: "Microsoft YaHei", system-ui, sans-serif; }}
  main {{ max-width: 920px; margin: 0 auto; padding: 32px 20px 64px; }}
  .title {{ display: block; width: 100%; box-sizing: border-box;
           font-size: 28px; font-weight: 700; font-family: inherit;
           color: #1f2937; background: transparent; border: 1px dashed transparent;
           border-radius: 8px; padding: 2px 6px; margin: 0 0 8px; }}
  .title:hover {{ border-color: #d1d5db; }}
  .title:focus {{ border-color: #d93025; background: #fff; outline: none; }}
  .ghost {{ background: #fff; color: #374151; border: 1px solid #d1d5db; }}
  .ghost:hover {{ background: #f3f4f6; }}
  .meta {{ color: #6b7280; margin: 0 0 20px; }}
  .toolbar {{ display: flex; align-items: center; gap: 14px; margin-bottom: 24px;
             flex-wrap: wrap; }}
  button {{ background: #d93025; color: #fff; border: 0; border-radius: 8px;
           padding: 10px 18px; font-size: 15px; cursor: pointer; }}
  button:hover {{ background: #b3261e; }}
  .tip {{ color: #6b7280; font-size: 13px; }}
  .card {{ background: #fff; border-radius: 12px; padding: 18px 20px; margin-bottom: 18px;
          box-shadow: 0 1px 3px rgba(0,0,0,.08); }}
  .card.removed {{ opacity: .38; }}
  .head {{ display: flex; align-items: center; gap: 10px; margin-bottom: 12px; }}
  .no {{ display: inline-flex; align-items: center; justify-content: center;
        width: 26px; height: 26px; border-radius: 50%; background: #d93025;
        color: #fff; font-size: 15px; flex: none; }}
  .text {{ flex: 1; border: 1px solid #d1d5db; border-radius: 8px; padding: 8px 10px;
          font-size: 15px; }}
  .del {{ display: inline-flex; align-items: center; gap: 6px; color: #6b7280;
         font-size: 13px; white-space: nowrap; }}
  .moves {{ display: inline-flex; gap: 4px; flex: none; }}
  .grip {{ cursor: grab; color: #9ca3af; padding: 0 4px; flex: none; user-select: none; }}
  .grip:active {{ cursor: grabbing; }}
  .card.dragging {{ opacity: .5; }}
  .card.drop-before {{ box-shadow: inset 0 3px 0 #d93025, 0 1px 3px rgba(0,0,0,.08); }}
  .card.drop-after {{ box-shadow: inset 0 -3px 0 #d93025, 0 1px 3px rgba(0,0,0,.08); }}
  .card.suspect {{ border-left: 4px solid #f59e0b; background: #fffbeb; }}
  .sbadge {{ background: #f59e0b; color: #fff; font-size: 12px; border-radius: 6px;
            padding: 3px 8px; white-space: nowrap; }}
  .moves button {{ background: #374151; padding: 4px 10px; font-size: 13px;
                  border-radius: 6px; }}
  .moves button:hover {{ background: #1f2937; }}
  .hint {{ margin: 10px 0 0; color: #9ca3af; font-size: 12px; }}

  .viewer {{ margin-top: 10px; }}
  .mbar {{ display: flex; align-items: center; gap: 10px; margin-bottom: 8px; flex-wrap: wrap; }}
  .mbar button {{ background: #374151; padding: 5px 12px; font-size: 13px; border-radius: 6px; }}
  .mbar button:hover {{ background: #1f2937; }}
  .mbar button.active {{ background: #d93025; }}
  .mbar button[data-act="togglebox"]:not(.active) {{ background: #6b7280; }}
  .mbar button:disabled {{ background: #9ca3af; cursor: not-allowed; opacity: .8; }}
  .mcount {{ color: #374151; font-size: 13px; }}
  .mtip {{ color: #9ca3af; font-size: 12px; }}
  .cv {{ width: 100%; display: block; border: 1px solid #e5e7eb; border-radius: 8px;
        cursor: crosshair; }}

  #toc {{ position: sticky; top: 0; z-index: 20; background: #f3f4f6;
          display: flex; gap: 8px; flex-wrap: wrap; padding: 10px 0; }}
  .chip {{ position: relative; width: 64px; border: 1px solid #e5e7eb; border-radius: 8px;
           overflow: hidden; background: #fff; cursor: pointer; }}
  .chip img {{ width: 100%; height: 42px; object-fit: cover; display: block; }}
  .chip .ph {{ width: 100%; height: 42px; display: flex; align-items: center;
              justify-content: center; color: #9ca3af; font-size: 12px; }}
  .chip .n {{ position: absolute; left: 2px; top: 2px; background: #d93025; color: #fff;
              font-size: 11px; border-radius: 50%; width: 18px; height: 18px;
              text-align: center; line-height: 18px; }}
  .chip.suspect {{ border-color: #f59e0b; }}
  .chip .cdot {{ position: absolute; right: 3px; bottom: 3px; width: 8px; height: 8px;
                border-radius: 50%; background: #374151; }}
  .btip {{ display: block; margin-top: 6px; font-size: 13px; color: #374151; }}
  .btip.ok {{ color: #15803d; }}
  .btip.bad {{ color: #b91c1c; }}
  .btip code {{ background: #eef0f3; padding: 1px 5px; border-radius: 4px; }}
  .srvbar {{ display: none; }}
  .srvbar.bad {{ display: block; margin: 0 0 10px; padding: 8px 12px; font-size: 13px;
                border: 1px solid #fca5a5; border-radius: 8px; background: #fef2f2; color: #991b1b; }}
</style>
</head>
<body>
<main>
  <div id="srvbar" class="srvbar"></div>
  <input id="title" class="title" type="text" value="{escape(title)}" placeholder="教程标题">
  <p class="meta">共 {len(steps)} 个步骤 · 改标题、删步、调红框和打码都在这页做；改完点「保存并生成教程」直接重跑（需 studio.py 在跑），也可以导出 steps.json 再跑 run.py</p>
  <div class="toolbar">
    <button id="build" type="button">保存并生成教程</button>
    <button id="export" type="button" class="ghost">导出 steps.json</button>
    <button id="add" type="button" class="ghost">＋ 新增步骤</button>
    <input id="addfile" type="file" accept="image/*" hidden>
    <span class="tip">「保存并生成教程」需要本地服务在旁边跑：<code>python pipeline\\studio.py --shots "截图目录"</code><br>
      没有服务时用「导出 steps.json」，再跑 python pipeline/run.py --steps steps.json --shots "截图目录" --out output<br>
      --shots 要指向<b>录制时 events.json 旁边那个截图目录</b>（例如 E:\\auto-tutorial），不是输出的 steps\\ 文件夹，否则会报「找不到对应截图」</span>
    <span id="buildtip" class="btip"></span>
  </div>
  <nav id="toc"></nav>
  <div id="cards"></div>
</main>
<script id="steps-data" type="application/json">{embedded}</script>
<script>
const data = JSON.parse(document.getElementById('steps-data').textContent);
const box = document.getElementById('cards');
const IMG = "{escape(image_dir)}";
const ORIGINAL_TITLE = {json.dumps(title, ensure_ascii=False)};
let dragCard = null;

function srcOf(name) {{
  if (!name) return '';
  return /^data:/i.test(name) ? name : IMG + '/' + name;
}}

data.forEach((s, i) => addCard(s, i));

function addCard(s, i) {{
  const card = document.createElement('article');
  card.className = 'card' + (s.suspect ? ' suspect' : '');
  card.dataset.idx = i;
  // 缺图占位图不算"有图"：给空画布 + 可调的初始框，用户点「换图」补真图
  const hasImage = Boolean(s.image) && !s.placeholder;

  const viewer =
    '<div class="viewer">' +
      '<div class="mbar">' +
        '<button type="button" data-act="togglebox">红框：开</button>' +
        '<button type="button" data-act="boxedit">✥ 调整红框</button>' +
        '<button type="button" data-act="replace">换图</button>' +
        '<button type="button" data-act="undo">撤销马赛克</button>' +
        '<button type="button" data-act="clear">清空马赛克</button>' +
        '<span class="mcount">马赛克 0 块</span>' +
        '<span class="mtip">拖红框移动 · 右下角白点缩放 · 空白处拖框打码</span>' +
      '</div>' +
      '<canvas class="cv"></canvas>' +
    '</div>' +
    (hasImage ? '' : '<p class="hint">缺少对应截图：可以点「换图」补一张，需要标位置时打开红框</p>');

  card.innerHTML =
    '<div class="head">' +
      '<span class="grip" draggable="true" title="拖动调整顺序">⠿</span>' +
      '<span class="moves">' +
        '<button type="button" data-act="up" title="上移">↑</button>' +
        '<button type="button" data-act="down" title="下移">↓</button>' +
      '</span>' +
      '<span class="no">' + (i + 1) + '</span>' +
      (s.suspect ? '<span class="sbadge">疑似游离点击，请检查</span>' : '') +
      '<input class="text" type="text" value="' + escapeHtml(s.text) + '">' +
      '<label class="del"><input type="checkbox" class="rm"> 删除此步</label>' +
    '</div>' +
    viewer +
    '<p class="hint">类型：' + escapeHtml(s.kind) + ' · 元素：' + escapeHtml(s.label || '—') + '</p>';

  card.querySelector('.rm').addEventListener('change', (ev) => {{
    card.classList.toggle('removed', ev.target.checked);
  }});
  card.querySelector('[data-act="up"]').addEventListener('click', () => {{
    const prev = card.previousElementSibling;
    if (prev) {{ box.insertBefore(card, prev); refreshNumbers(); }}
  }});
  card.querySelector('[data-act="down"]').addEventListener('click', () => {{
    const next = card.nextElementSibling;
    if (next) {{ box.insertBefore(next, card); refreshNumbers(); }}
  }});

  card.addEventListener('dragstart', (ev) => {{
    dragCard = card;
    card.classList.add('dragging');
    ev.dataTransfer.effectAllowed = 'move';
    try {{ ev.dataTransfer.setData('text/plain', card.dataset.idx); }} catch (_) {{}}
  }});
  card.addEventListener('dragover', (ev) => {{
    ev.preventDefault();
    ev.dataTransfer.dropEffect = 'move';
    const r = card.getBoundingClientRect();
    const after = (ev.clientY - r.top) > r.height / 2;
    card.classList.toggle('drop-before', !after);
    card.classList.toggle('drop-after', after);
  }});
  card.addEventListener('dragleave', () => {{
    card.classList.remove('drop-before', 'drop-after');
  }});
  card.addEventListener('drop', (ev) => {{
    ev.preventDefault();
    clearMarks();
    if (!dragCard || dragCard === card) return;
    const r = card.getBoundingClientRect();
    const after = (ev.clientY - r.top) > r.height / 2;
    box.insertBefore(dragCard, after ? card.nextSibling : card);
    refreshNumbers();
  }});
  card.addEventListener('dragend', () => {{
    dragCard = null;
    card.classList.remove('dragging');
    clearMarks();
  }});
  box.appendChild(card);
  initMosaic(card, s);
}}
buildToc();

function refreshNumbers() {{
  [...box.querySelectorAll('.card')].forEach((c, i) => {{
    c.querySelector('.no').textContent = i + 1;
  }});
  buildToc();
}}

function buildToc() {{
  const toc = document.getElementById('toc');
  toc.innerHTML = '';
  [...box.querySelectorAll('.card')].forEach((card, i) => {{
    const s = data[Number(card.dataset.idx)];
    const chip = document.createElement('div');
    chip.className = 'chip' + (s.suspect ? ' suspect' : '');
    const media = s.image
      ? `<img src="${{srcOf(s.image)}}" alt="">`
      : '<div class="ph">缺图</div>';
    const dot = (card._mosaics && card._mosaics.length) ? '<span class="cdot"></span>' : '';
    chip.innerHTML = media + `<span class="n">${{i + 1}}</span>` + dot;
    chip.addEventListener('click', () => card.scrollIntoView({{ behavior: 'smooth', block: 'center' }}));
    toc.appendChild(chip);
  }});
}}

// 手动补一步：选一张本地截图插到末尾，红框初始位置由 initMosaic 自动给
document.getElementById('add').addEventListener('click', () => {{
  const f = document.getElementById('addfile');
  f.value = '';
  f.click();
}});
document.getElementById('addfile').addEventListener('change', (ev) => {{
  const file = ev.target.files && ev.target.files[0];
  if (!file) return;
  const reader = new FileReader();
  reader.onload = () => {{
    const s = {{
      index: data.length + 1,
      kind: 'manual',
      url: '',
      title: '',
      x: 0, y: 0, w: 0, h: 0,
      tag: '',
      label: '手动添加',
      value: '',
      count: 1,
      source: '',
      image: String(reader.result || ''),
      text: '补充：这里写这一步做什么',
      suspect: false,
      box: null,
      mosaics: [],
      placeholder: false,
    }};
    data.push(s);
    addCard(s, data.length - 1);
    refreshNumbers();
    const last = box.lastElementChild;
    if (last) last.scrollIntoView({{ behavior: 'smooth', block: 'center' }});
  }};
  reader.readAsDataURL(file);
}});

function clearMarks() {{
  box.querySelectorAll('.drop-before, .drop-after')
    .forEach((c) => c.classList.remove('drop-before', 'drop-after'));
}}

function initMosaic(card, s) {{
  const cv = card.querySelector('.cv');
  const ctx = cv.getContext('2d');
  const mosaics = (s.mosaics || []).map((m) => ({{
    x: Number(m.x) || 0, y: Number(m.y) || 0,
    w: Number(m.w) || 0, h: Number(m.h) || 0,
  }}));
  let boxState = (Array.isArray(s.box) && s.box.length === 4)
    ? s.box.map(Number) : null;
  // 这一步要不要红框：显式给了 box_on 就听它的；老数据按类型定——整页快照和手动补的图不需要框
  let boxOn = (typeof s.box_on === 'boolean')
    ? s.box_on
    : (s.kind !== 'nav' && s.kind !== 'manual');
  card._mosaics = mosaics;
  card._box = boxState;
  card._boxOn = boxOn;

  const img = new Image();
  let ready = false, mode = null;
  let startX = 0, startY = 0, cur = null;
  let grabOff = {{ x: 0, y: 0 }};
  let boxFlash = false;

  function paint() {{
    ctx.clearRect(0, 0, cv.width, cv.height);
    if (ready && img.naturalWidth) {{
      ctx.drawImage(img, 0, 0);
      for (const m of mosaics) {{
        ctx.save();
        ctx.filter = 'blur(8px)';
        ctx.drawImage(img, m.x, m.y, m.w, m.h, m.x, m.y, m.w, m.h);
        ctx.restore();
      }}
    }} else {{
      // 没图的步骤：摆一块浅灰底，框可以直接调，读者也看得出这里缺图
      ctx.fillStyle = '#eef0f3';
      ctx.fillRect(0, 0, cv.width, cv.height);
      ctx.fillStyle = '#9ca3af';
      ctx.font = '16px "Microsoft YaHei", sans-serif';
      ctx.textAlign = 'center';
      ctx.fillText('还没有截图', cv.width / 2, cv.height / 2 - 8);
      ctx.font = '13px "Microsoft YaHei", sans-serif';
      ctx.fillText('点「换图」补一张', cv.width / 2, cv.height / 2 + 18);
      ctx.textAlign = 'left';
    }}
    if (boxOn && boxState) {{
      const [x0, y0, x1, y1] = boxState;
      ctx.strokeStyle = boxFlash ? '#f59e0b' : '#d93025';
      ctx.lineWidth = 3;
      ctx.setLineDash(boxFlash ? [9, 6] : []);
      ctx.strokeRect(x0, y0, x1 - x0, y1 - y0);
      ctx.setLineDash([]);
      // 右下角缩放手柄：白底红框 + 红心圆点，提高辨识度
      const hs = 15;
      ctx.fillStyle = '#fff';
      ctx.fillRect(x1 - hs / 2, y1 - hs / 2, hs, hs);
      ctx.strokeStyle = '#d93025';
      ctx.lineWidth = 2;
      ctx.strokeRect(x1 - hs / 2, y1 - hs / 2, hs, hs);
      ctx.fillStyle = '#d93025';
      ctx.beginPath();
      ctx.arc(x1, y1, 3.5, 0, Math.PI * 2);
      ctx.fill();
    }}
  }}
  function count() {{
    card.querySelector('.mcount').textContent = '马赛克 ' + mosaics.length + ' 块';
  }}

  function defaultBox() {{
    // 手动补的图、缺图的步骤都没有录制时的坐标：摆一个居中的初始框，拖一下就能对准
    const bw = Math.min(Math.round(cv.width * 0.5), 420);
    const bh = Math.min(Math.round(cv.height * 0.3), 170);
    const x0 = Math.round((cv.width - bw) / 2);
    const y0 = Math.round((cv.height - bh) / 2);
    return [x0, y0, x0 + bw, y0 + bh];
  }}

  img.onload = () => {{
    ready = true;
    cv.width = img.naturalWidth || 680;
    cv.height = img.naturalHeight || 400;
    if (boxOn && !boxState) boxState = defaultBox();
    card._box = boxState; // 换成新数组后要重新挂回去，否则导出拿到的还是旧的 null
    syncBoxBtn();
    paint();
    count();
  }};
  if (s.image && !s.placeholder) {{
    img.src = srcOf(s.image);
  }} else {{
    ready = true;
    cv.width = 680;
    cv.height = 400;
    if (boxOn && !boxState) boxState = defaultBox();
    card._box = boxState;
    paint();
    count();
  }}

  function toNatural(ev) {{
    const r = cv.getBoundingClientRect();
    return {{
      x: (ev.clientX - r.left) * cv.width / r.width,
      y: (ev.clientY - r.top) * cv.height / r.height,
    }};
  }}

  // 悬停光标：手柄处缩放、框内移动、其余位置打码
  cv.addEventListener('pointermove', (ev) => {{
    if (mode) return;
    const p = toNatural(ev);
    if (!boxOn || !boxState) {{ cv.style.cursor = 'crosshair'; return; }}
    const [x0, y0, x1, y1] = boxState;
    if (Math.abs(p.x - x1) <= 13 && Math.abs(p.y - y1) <= 13) {{
      cv.style.cursor = 'nwse-resize';
    }} else if (p.x >= x0 && p.x <= x1 && p.y >= y0 && p.y <= y1) {{
      cv.style.cursor = 'move';
    }} else {{
      cv.style.cursor = 'crosshair';
    }}
  }});

  cv.addEventListener('pointerdown', (ev) => {{
    ev.preventDefault();
    try {{ cv.setPointerCapture(ev.pointerId); }} catch (_) {{}}
    const p = toNatural(ev);
    if (boxOn && boxState) {{
      const [x0, y0, x1, y1] = boxState;
      if (Math.abs(p.x - x1) <= 12 && Math.abs(p.y - y1) <= 12) {{
        mode = 'resize';
      }} else if (p.x >= x0 && p.x <= x1 && p.y >= y0 && p.y <= y1) {{
        mode = 'move';
        grabOff = {{ x: p.x - x0, y: p.y - y0 }};
      }}
    }}
    if (!mode) {{
      mode = 'mosaic';
      startX = p.x; startY = p.y;
      cur = {{ x: p.x, y: p.y, w: 0, h: 0 }};
    }}
  }});
  cv.addEventListener('pointermove', (ev) => {{
    if (!mode) return;
    const p = toNatural(ev);
    if (mode === 'resize' && boxState) {{
      boxState[2] = Math.max(boxState[0] + 24, Math.min(cv.width, p.x));
      boxState[3] = Math.max(boxState[1] + 16, Math.min(cv.height, p.y));
      paint();
      return;
    }}
    if (mode === 'move' && boxState) {{
      // 平移必须整框一起走：只改左上角会把框拉成负高度，导出后管线直接报错
      const bw = boxState[2] - boxState[0], bh = boxState[3] - boxState[1];
      const nx = Math.max(0, Math.min(cv.width - bw, p.x - grabOff.x));
      const ny = Math.max(0, Math.min(cv.height - bh, p.y - grabOff.y));
      boxState[0] = nx;
      boxState[1] = ny;
      boxState[2] = nx + bw;
      boxState[3] = ny + bh;
      paint();
      return;
    }}
    if (mode === 'mosaic' && cur) {{
      cur.x = Math.min(startX, p.x);
      cur.y = Math.min(startY, p.y);
      cur.w = Math.abs(p.x - startX);
      cur.h = Math.abs(p.y - startY);
      paint();
      ctx.strokeStyle = '#d93025';
      ctx.lineWidth = 2;
      ctx.strokeRect(cur.x, cur.y, cur.w, cur.h);
    }}
  }});
  const endDrag = () => {{
    if (mode === 'mosaic' && cur && cur.w >= 8 && cur.h >= 8) mosaics.push({{ ...cur }});
    cur = null;
    mode = null;
    card._box = boxState;
    paint();
    count();
  }};
  cv.addEventListener('pointerup', endDrag);
  cv.addEventListener('pointercancel', endDrag);

  const boxBtn = card.querySelector('[data-act="boxedit"]');
  const toggleBtn = card.querySelector('[data-act="togglebox"]');
  function syncBoxBtn() {{
    toggleBtn.textContent = boxOn ? '红框：开' : '红框：关';
    toggleBtn.classList.toggle('active', boxOn);
    boxBtn.disabled = !boxOn || !boxState;
    boxBtn.title = boxOn
      ? (boxState ? '' : '这一步没有红框可调')
      : '红框已关掉，点「红框：关」可以重新打开';
    const tip = card.querySelector('.mtip');
    if (tip) {{
      tip.textContent = boxOn
        ? '拖红框移动 · 右下角白点缩放 · 空白处拖框打码'
        : '空白处拖框打码 · 点「红框：关」可以打开红框';
    }}
  }}
  syncBoxBtn();
  toggleBtn.addEventListener('click', () => {{
    boxOn = !boxOn;
    if (boxOn && !boxState) boxState = defaultBox();
    card._boxOn = boxOn;
    card._box = boxState;
    syncBoxBtn();
    paint();
  }});
  boxBtn.addEventListener('click', () => {{
    if (!boxState) return;
    boxFlash = true;
    boxBtn.classList.add('active');
    paint();
    setTimeout(() => {{
      boxFlash = false;
      boxBtn.classList.remove('active');
      paint();
    }}, 1600);
  }});

  // 缺图 / 想换一张时，直接在页面上选本地图片顶上，不用回去重录
  const replaceBtn = card.querySelector('[data-act="replace"]');
  replaceBtn.addEventListener('click', () => {{
    const f = document.createElement('input');
    f.type = 'file';
    f.accept = 'image/*';
    f.addEventListener('change', () => {{
      const file = f.files && f.files[0];
      if (!file) return;
      const reader = new FileReader();
      reader.onload = () => {{
        s.image = String(reader.result || '');
        s.source = ''; // 源图已经换掉，别再让二次成文用录制时那张
        s.placeholder = false;
        boxState = null; // 换了图，旧坐标不再作数，重新给一个初始框
        img.src = s.image;
        buildToc();
      }};
      reader.readAsDataURL(file);
    }});
    f.click();
  }});

  card.querySelector('[data-act="undo"]').addEventListener('click', () => {{
    mosaics.pop();
    paint();
    count();
  }});
  card.querySelector('[data-act="clear"]').addEventListener('click', () => {{
    mosaics.length = 0;
    paint();
    count();
  }});
}}

function escapeHtml(t) {{
  return String(t ?? '').replace(/[&<>"']/g, (c) => (
    {{'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'}}[c]
  ));
}}

function collectDoc() {{
  const kept = [];
  document.querySelectorAll('.card').forEach((card) => {{
    if (card.classList.contains('removed')) return;
    const s = data[Number(card.dataset.idx)];
    s.text = card.querySelector('.text').value.trim() || s.text;
    if (card._mosaics) {{
      s.mosaics = card._mosaics.map((m) => ({{
        x: Math.round(m.x), y: Math.round(m.y),
        w: Math.round(m.w), h: Math.round(m.h),
      }}));
    }}
    s.box_on = card._boxOn !== false;
    if (s.box_on && card._box) {{
      s.box = card._box.map(Math.round);
    }} else if (!s.box_on) {{
      s.box = null; // 明确告诉管线：这一步不要红框
    }}
    kept.push(s);
  }});
  kept.forEach((s, i) => {{ s.index = i + 1; }});
  const titleEl = document.getElementById('title');
  const titleVal = String(titleEl && titleEl.value || '').trim() || ORIGINAL_TITLE;
  return {{ title: titleVal, steps: kept }};
}}

function downloadDoc(doc) {{
  const blob = new Blob([JSON.stringify(doc, null, 2)], {{type: 'application/json'}});
  const a = document.createElement('a');
  a.href = URL.createObjectURL(blob);
  a.download = 'steps.json';
  document.body.appendChild(a);
  a.click();
  a.remove();
  URL.revokeObjectURL(a.href);
}}

document.getElementById('export').addEventListener('click', () => {{
  downloadDoc(collectDoc());
}});

// 本地服务在旁边运行时（pipeline/studio.py），点一下就让 Python 直接重跑成文，不用再敲命令
const buildBtn = document.getElementById('build');
const buildTip = document.getElementById('buildtip');

// 页面开久了偶尔会失去连接：浏览器可能复用了服务端已关闭的空闲连接，或者服务窗口被关掉了。
// 心跳只做两件事——真断了在顶部提示一句，恢复后自动消失。
const srvBar = document.getElementById('srvbar');
let pingFail = 0;
async function pingServer() {{
  const ac = new AbortController();
  const timer = setTimeout(() => ac.abort(), 4000);
  try {{
    const r = await fetch('/api/ping?t=' + Date.now(), {{cache: 'no-store', signal: ac.signal}});
    if (!r.ok) throw new Error('HTTP ' + r.status);
    await r.json();
    pingFail = 0;
    srvBar.className = 'srvbar';
    srvBar.textContent = '';
  }} catch (err) {{
    pingFail += 1;
    if (pingFail >= 2) {{
      srvBar.className = 'srvbar bad';
      srvBar.innerHTML = '本地服务连不上，正在自动重试… 如果一直不恢复，看一眼 start.cmd 那个窗口是否已经退出；'
        + '重开后端口可能顺延，按窗口里打印的地址重新打开本页。页面里的改动还在，别急着关。';
    }}
  }} finally {{
    clearTimeout(timer);
  }}
}}
setInterval(pingServer, 10000);
pingServer();

async function postBuild(doc) {{
  const ac = new AbortController();
  const timer = setTimeout(() => ac.abort(), 120000);
  try {{
    const res = await fetch('/api/build', {{
      method: 'POST',
      headers: {{'Content-Type': 'application/json'}},
      body: JSON.stringify(doc),
      signal: ac.signal,
    }});
    return await res.json();
  }} finally {{
    clearTimeout(timer);
  }}
}}

buildBtn.addEventListener('click', async () => {{
  const doc = collectDoc();
  buildBtn.disabled = true;
  buildTip.className = 'btip';
  buildTip.textContent = '正在生成教程…';
  let info = null;
  let lastErr = null;
  for (let attempt = 0; attempt < 2; attempt += 1) {{
    try {{
      info = await postBuild(doc);
      lastErr = null;
      break;
    }} catch (err) {{
      lastErr = err;
      if (attempt === 0) {{
        buildTip.textContent = '连接中断，正在重试一次…（步骤多、图大时第一次会慢一些）';
        await new Promise((r) => setTimeout(r, 800));
      }}
    }}
  }}
  if (info && info.ok) {{
    buildTip.className = 'btip ok';
    buildTip.innerHTML = '已重新成文（共 ' + info.steps + ' 步，' +
      (info.missing ? info.missing + ' 步缺图' : '无缺图') +
      '）· <a href="/tutorial.html" target="_blank">打开 tutorial.html</a> · ' +
      '<a href="/tutorial.md" target="_blank">tutorial.md</a> · ' +
      '<a href="/tutorial.docx" target="_blank">tutorial.docx</a>';
  }} else if (info) {{
    buildTip.className = 'btip bad';
    buildTip.textContent = '生成失败：' + (info.error || '未知错误');
  }} else {{
    buildTip.className = 'btip bad';
    buildTip.innerHTML = '连不上本地服务（' + String(lastErr && lastErr.message || lastErr) +
      '）。先看 start.cmd 窗口还在不在：在的话它会每隔 2 秒扫一遍 events.json，你可能只是关掉了浏览器标签；'
      + '不在就重新运行它，端口可能顺延，按窗口打印的地址打开本页再点一次。'
      + '也可以「导出 steps.json」后手动跑 run.py。';
  }}
  buildBtn.disabled = false;
}});
</script>
</body>
</html>"""

    out_path.write_text(doc, encoding="utf-8")
    return out_path
