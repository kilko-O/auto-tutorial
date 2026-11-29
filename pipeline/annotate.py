"""截图裁剪 + 标注

给定一张整屏截图和一个步骤，裁出点击附近的区域，并画红框与序号。
坐标换算：截图是物理像素，事件坐标是 CSS 像素，必须乘 devicePixelRatio。

隐私遮盖不做自动猜测：需要隐藏的区域由复核页人工框选马赛克，
结果保存在 step.mosaics（裁剪图相对坐标），这里只负责按记录打码。
"""

from __future__ import annotations

from pathlib import Path
from PIL import Image, ImageDraw, ImageFilter, ImageFont

CROP_W, CROP_H = 680, 400          # 输出裁剪区大小（物理像素）
FOCUS_W, FOCUS_H = 210, 96         # 红框大小，元素尺寸未知时的经验值
RED = (214, 48, 49)
BADGE_R = 17
MOSAIC_BLUR = 10

_FONT_CANDIDATES = (
    r"C:\Windows\Fonts\msyhbd.ttc",
    r"C:\Windows\Fonts\msyh.ttc",
    r"C:\Windows\Fonts\simhei.ttf",
    "msyhbd.ttc",
    "msyh.ttc",
    "arialbd.ttf",
)


def font(size: int) -> ImageFont.ImageFont:
    for name in _FONT_CANDIDATES:
        try:
            return ImageFont.truetype(name, size)
        except Exception:
            continue
    return ImageFont.load_default()


def _draw_badge(draw, bx: int, by: int, index) -> None:
    """画步骤序号圆圈（红底白字），bx/by 是圆心。"""
    draw.ellipse(
        (bx - BADGE_R, by - BADGE_R, bx + BADGE_R, by + BADGE_R),
        fill=RED,
        outline=(255, 255, 255),
        width=2,
    )
    label = str(index)
    text_font = font(20)
    tw = draw.textlength(label, font=text_font)
    draw.text((bx - tw / 2, by - 12), label, font=text_font, fill=(255, 255, 255))


def _apply_mosaics(cropped: Image.Image, mosaics) -> None:
    """把复核页人工框选的马赛克区域做高斯模糊（裁剪图相对物理像素）。"""
    if not mosaics:
        return
    for m in mosaics:
        try:
            x = int(round(float(m.get("x", 0))))
            y = int(round(float(m.get("y", 0))))
            w = int(round(float(m.get("w", 0))))
            h = int(round(float(m.get("h", 0))))
        except (TypeError, ValueError):
            continue
        if w < 8 or h < 8:
            continue
        interior = (x + 3, y + 3, x + w - 3, y + h - 3)
        if interior[2] <= interior[0] or interior[3] <= interior[1]:
            continue
        sub = cropped.crop(interior).filter(ImageFilter.GaussianBlur(MOSAIC_BLUR))
        cropped.paste(sub, interior)


def make_placeholder(step, out_path: str | Path) -> Path:
    """找不到原始截图时生成一张带步骤号的缺图占位标注图，保证成文不崩。"""
    out_path = Path(out_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    img = Image.new("RGB", (CROP_W, CROP_H), (243, 244, 246))
    d = ImageDraw.Draw(img)
    d.rectangle((1, 1, CROP_W - 2, CROP_H - 2), outline=(209, 213, 219), width=2)
    title = f"缺少步骤 {step.index} 的截图"
    sub = "录制时这一步没有抓到画面，可在复核页删除该步或补拍后重跑"
    f1, f2 = font(26), font(16)
    t1 = d.textlength(title, font=f1)
    t2 = d.textlength(sub, font=f2)
    d.text(((CROP_W - t1) / 2, CROP_H / 2 - 30), title, font=f1, fill=(107, 114, 128))
    d.text(((CROP_W - t2) / 2, CROP_H / 2 + 14), sub, font=f2, fill=(156, 163, 175))
    img.save(out_path, format="PNG", optimize=True)
    return out_path


def mark_manual(src_image, step, out_path: str | Path, max_w: int = CROP_W) -> Path:
    """复核页手动补的图/换掉的图：整图不裁剪，按给定红框标序号。

    这类图是用户在页面上自己挑的（可能整屏、也可能已经截好），
    不知道"元素坐标"，所以框完全以复核页给的 box 为准；没有 box 就摆一个居中的默认框。
    """
    src_path = Path(src_image)
    out_path = Path(out_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)

    img = Image.open(src_path).convert("RGB")
    orig_w, orig_h = img.size
    scale = 1.0
    if orig_w > max_w:
        scale = max_w / orig_w
        img = img.resize((max_w, max(1, round(orig_h * scale))), Image.LANCZOS)
    cw, ch = img.size

    saved = getattr(step, "box", None)
    if saved and len(saved) == 4:
        # 复核页的框是原图坐标，输出图可能被缩小，按比例换算；同样先排好上下左右
        vals = [int(round(float(v) * scale)) for v in saved]
        x0, x1 = sorted((vals[0], vals[2]))
        y0, y1 = sorted((vals[1], vals[3]))
        box = (
            max(0, min(cw - 2, x0)),
            max(0, min(ch - 2, y0)),
            max(0, min(cw - 2, max(x1, x0 + 24))),
            max(0, min(ch - 2, max(y1, y0 + 16))),
        )
    else:
        bw = max(200, round(cw * 0.5))
        bh = max(100, round(ch * 0.3))
        x0 = (cw - bw) // 2
        y0 = (ch - bh) // 2
        box = (x0, y0, x0 + bw, y0 + bh)
    if box[2] - box[0] < 24:
        box = (box[0], box[1], min(cw - 2, box[0] + 24), box[3])
    if box[3] - box[1] < 16:
        box = (box[0], box[1], box[2], min(ch - 2, box[1] + 16))

    mosaics = []
    for m in getattr(step, "mosaics", None) or []:
        try:
            mosaics.append({
                "x": float(m.get("x", 0)) * scale,
                "y": float(m.get("y", 0)) * scale,
                "w": float(m.get("w", 0)) * scale,
                "h": float(m.get("h", 0)) * scale,
            })
        except (TypeError, ValueError, AttributeError):
            continue

    rgba = img.convert("RGBA")
    if getattr(step, "box_on", True) is False:
        # 这一步不要红框（成页快照、自己补的图）：只保留原图 + 序号，不压暗也不画框
        _draw_badge(ImageDraw.Draw(rgba), BADGE_R + 10, BADGE_R + 10, step.index)
        _apply_mosaics(rgba, mosaics)
        step.box = []
        rgba.convert("RGB").save(out_path, format="PNG", optimize=True)
        return out_path

    dim = Image.new("RGBA", rgba.size, (0, 0, 0, 0))
    dim_draw = ImageDraw.Draw(dim)
    for rect in (
        (0, 0, cw, box[1]),
        (0, box[3], cw, ch),
        (0, box[1], box[0], box[3]),
        (box[2], box[1], cw, box[3]),
    ):
        dim_draw.rectangle(rect, fill=(0, 0, 0, 45))
    rgba = Image.alpha_composite(rgba, dim)
    _apply_mosaics(rgba, mosaics)

    draw = ImageDraw.Draw(rgba)
    draw.rectangle(box, outline=RED, width=3)
    _draw_badge(draw, max(BADGE_R + 4, box[0] - 6), max(BADGE_R + 4, box[1] - 6), step.index)

    step.box = [int(v) for v in box]
    rgba.convert("RGB").save(out_path, format="PNG", optimize=True)
    return out_path


def crop_and_mark(shot_path, step, out_path: str | Path, crop_size=None) -> Path:
    """裁出焦点区域并标注，返回输出文件路径。"""
    shot_path = Path(shot_path)
    out_path = Path(out_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)

    img = Image.open(shot_path).convert("RGB")
    width, height = img.size

    # 到达页面的步骤（kind=nav）没有点击目标：给整页快照，不裁剪。
    # 默认只叠序号（读者要看清"跳到哪一页"）；但如果复核页里给这步手动开了红框，就按框标出来。
    if getattr(step, "kind", "") == "nav":
        snap_w = (crop_size[0] if crop_size else CROP_W) or CROP_W
        snap = img
        scale = 1.0
        if snap.width > snap_w:
            scale = snap_w / snap.width
            snap = snap.resize(
                (snap_w, max(1, round(snap.height * snap_w / snap.width))), Image.LANCZOS
            )
        snap = snap.convert("RGBA")
        _apply_mosaics(snap, getattr(step, "mosaics", None))

        saved = getattr(step, "box", None)
        if getattr(step, "box_on", False) and saved and len(saved) == 4:
            # 复核页里的框画在「上一轮输出的整页图」上（默认宽 CROP_W），
            # 所以只能按本轮输出宽度与那个基准的比值换算。
            # 不能拿原始截图宽度算：整页快照常见 2549 宽，按 680/2549 缩放会把框压到 1/4，
            # 框就整体跑到左上角去（用户看到的"红框位置不对"就是这个）。
            prev_w = min(img.size[0], CROP_W) or CROP_W
            k = snap_w / prev_w if prev_w else 1.0
            vals = [int(round(float(v) * k)) for v in saved]
            x0, x1 = sorted((vals[0], vals[2]))
            y0, y1 = sorted((vals[1], vals[3]))
            cw, ch = snap.size
            box = (
                max(0, min(cw - 2, x0)),
                max(0, min(ch - 2, y0)),
                max(0, min(cw - 2, max(x1, x0 + 24))),
                max(0, min(ch - 2, max(y1, y0 + 16))),
            )
            dim = Image.new("RGBA", snap.size, (0, 0, 0, 0))
            dim_draw = ImageDraw.Draw(dim)
            for rect in (
                (0, 0, cw, box[1]),
                (0, box[3], cw, ch),
                (0, box[1], box[0], box[3]),
                (box[2], box[1], cw, box[3]),
            ):
                dim_draw.rectangle(rect, fill=(0, 0, 0, 45))
            snap = Image.alpha_composite(snap, dim)
            draw = ImageDraw.Draw(snap)
            draw.rectangle(box, outline=RED, width=3)
            _draw_badge(
                draw,
                max(BADGE_R + 4, box[0] - 6),
                max(BADGE_R + 4, box[1] - 6),
                step.index,
            )
            step.box = [int(v) for v in box]
        else:
            _draw_badge(ImageDraw.Draw(snap), BADGE_R + 10, BADGE_R + 10, step.index)
            step.box = []  # 没框的整页快照：坐标清空，复核页不会拿到越界的旧值
            step.box_on = False
        snap.convert("RGB").save(out_path, format="PNG", optimize=True)
        return out_path

    dpr = step.dpr if step.dpr and step.dpr > 0 else 1.0
    cx = int(round(step.x * dpr))
    cy = int(round(step.y * dpr))
    cx = max(0, min(width - 1, cx))
    cy = max(0, min(height - 1, cy))

    cw, ch = crop_size or (CROP_W, CROP_H)
    cw = min(cw, width)
    ch = min(ch, height)

    left = max(0, min(width - cw, cx - cw // 2))
    top = max(0, min(height - ch, cy - ch // 2))
    cropped = img.crop((left, top, left + cw, top + ch)).convert("RGBA")

    px, py = cx - left, cy - top

    if getattr(step, "box_on", True) is False:
        # 复核页把红框关掉了：只出裁剪图 + 序号，不画框、不压暗
        _apply_mosaics(cropped, getattr(step, "mosaics", None))
        _draw_badge(ImageDraw.Draw(cropped), BADGE_R + 10, BADGE_R + 10, step.index)
        step.box = []
        cropped.convert("RGB").save(out_path, format="PNG", optimize=True)
        return out_path

    saved_box = getattr(step, "box", None)
    if saved_box and len(saved_box) == 4:
        # 复核页人工调整过红框：直接沿用裁剪图相对坐标。
        # 先按上下左右排序再夹到裁剪区内——拖动框时若留下倒置坐标，不排会画出负高度直接崩。
        vals = [max(0, int(round(v))) for v in saved_box]
        x0, x1 = sorted((vals[0], vals[2]))
        y0, y1 = sorted((vals[1], vals[3]))
        box = (
            min(x0, cw - 2),
            min(y0, ch - 2),
            min(max(x1, x0 + 24), cw - 2),
            min(max(y1, y0 + 16), ch - 2),
        )
    else:
        # 元素真实尺寸（CSS 像素 × dpr 换算成物理像素）；读不到时退回固定经验值
        css_w = float(getattr(step, "w", 0) or 0)
        css_h = float(getattr(step, "h", 0) or 0)
        PAD = 5
        MIN_W, MIN_H = 24, 16
        if css_w >= 10 and css_h >= 10:
            bw = max(MIN_W, round(css_w * dpr) + PAD * 2)
            bh = max(MIN_H, round(css_h * dpr) + PAD * 2)
        else:
            bw, bh = FOCUS_W, FOCUS_H

        box = (
            max(2, px - bw // 2),
            max(2, py - bh // 2),
            min(cw - 2, px + bw // 2),
            min(ch - 2, py + bh // 2),
        )
        if box[2] - box[0] < MIN_W:
            box = (max(2, px - MIN_W // 2), box[1], min(cw - 2, px + MIN_W // 2), box[3])
        if box[3] - box[1] < MIN_H:
            box = (box[0], max(2, py - MIN_H // 2), box[2], min(ch - 2, py + MIN_H // 2))

    # 把最终渲染的红框回写到步骤，复核页据此生成可拖动/缩放的覆盖层
    step.box = [int(box[0]), int(box[1]), int(box[2]), int(box[3])]

    # 框外压暗，突出焦点
    dim = Image.new("RGBA", cropped.size, (0, 0, 0, 0))
    dim_draw = ImageDraw.Draw(dim)
    for rect in (
        (0, 0, cw, box[1]),
        (0, box[3], cw, ch),
        (0, box[1], box[0], box[3]),
        (box[2], box[1], cw, box[3]),
    ):
        dim_draw.rectangle(rect, fill=(0, 0, 0, 45))
    cropped = Image.alpha_composite(cropped, dim)

    # 人工框选的马赛克（先打码，红框最后画在最上层保持清晰）
    _apply_mosaics(cropped, getattr(step, "mosaics", None))

    draw = ImageDraw.Draw(cropped)
    draw.rectangle(box, outline=RED, width=3)

    # 序号圆圈，放在框的左上角
    _draw_badge(
        draw,
        max(BADGE_R + 4, box[0] - 6),
        max(BADGE_R + 4, box[1] - 6),
        step.index,
    )

    cropped.convert("RGB").save(out_path, format="PNG", optimize=True)
    return out_path
