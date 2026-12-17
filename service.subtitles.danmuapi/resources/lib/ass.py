# -*- coding: utf-8 -*-
"""Convert dandanplay-style danmu comments to an ASS subtitle file.

Kodi has no danmaku renderer; scrolling comments are rendered as an ASS
subtitle track with \\move tags (the same trick the old Bilibili/AcFun
Kodi subtitle addons used). Pure stdlib, no Kodi imports.
"""

import unicodedata

PLAY_RES_X = 1920
PLAY_RES_Y = 1080


def _ass_time(seconds):
    if seconds < 0:
        seconds = 0.0
    total_centi = int(round(seconds * 100))
    h, rem = divmod(total_centi, 360000)
    m, rem = divmod(rem, 6000)
    s, c = divmod(rem, 100)
    return "%d:%02d:%02d.%02d" % (h, m, s, c)


def _text_width(text, font_size):
    width = 0.0
    for ch in text:
        if unicodedata.east_asian_width(ch) in ("W", "F"):
            width += font_size
        elif ord(ch) < 128:
            width += font_size * 0.55
        else:
            width += font_size * 0.85
    return width


def _escape(text):
    text = (text or "").replace("\r", " ").replace("\n", " ")
    # ASS override blocks use {}; neutralise them.
    text = text.replace("{", "｛").replace("}", "｝")
    text = text.replace("\\", "＼")
    return text.strip()


def _color_tag(color_dec):
    try:
        color = int(color_dec)
    except (TypeError, ValueError):
        return ""
    if color in (0, 16777215):  # black is unreadable / white is default
        return ""
    r = (color >> 16) & 0xFF
    g = (color >> 8) & 0xFF
    b = color & 0xFF
    return "{\\c&H%02X%02X%02X&}" % (b, g, r)


def parse_comment(comment):
    """Parse one danmu_api comment dict -> (time, mode, color, text)."""
    p = str(comment.get("p") or "")
    parts = p.split(",")
    try:
        t = float(parts[0])
    except (ValueError, IndexError):
        return None
    mode = 1
    color = 16777215
    if len(parts) > 1:
        try:
            mode = int(float(parts[1]))
        except ValueError:
            mode = 1
    if len(parts) > 2:
        try:
            color = int(float(parts[2].split("[")[0]))
        except ValueError:
            color = 16777215
    text = _escape(comment.get("m") or "")
    if not text:
        return None
    return t, mode, color, text


def comments_to_ass(comments, font_size=52, scroll_seconds=12.0,
                    static_seconds=5.0, max_rows=18, area_percent=100,
                    offset_seconds=0.0, opacity_percent=100):
    """Build ASS text from a list of danmu_api comment dicts."""
    font_size = int(font_size)
    opacity = max(10, min(100, int(opacity_percent)))
    # ASS alpha is inverted: 00 = opaque, FF = fully transparent.
    alpha = "%02X" % int(round((100 - opacity) * 255 / 100.0))
    row_height = int(font_size * 1.4)
    usable_height = PLAY_RES_Y * max(10, min(100, int(area_percent))) // 100
    auto_rows = max(1, usable_height // row_height)
    if max_rows and int(max_rows) > 0:
        rows = min(auto_rows, int(max_rows))
    else:
        rows = auto_rows

    parsed = []
    for comment in comments:
        item = parse_comment(comment)
        if item:
            parsed.append(item)
    parsed.sort(key=lambda x: x[0])

    # Per-dialogue alpha override: some renderers ignore the style-level
    # alpha, so bake it into every line as well when not fully opaque.
    alpha_tag = ("{\\1a&H%s&\\2a&H%s&\\3a&H%s&\\4a&H%s&}"
                 % (alpha, alpha, alpha, alpha)) if opacity < 100 else ""

    header = (
        "[Script Info]\n"
        "Title: Danmu from danmu_api\n"
        "ScriptType: v4.00+\n"
        "PlayResX: %d\n"
        "PlayResY: %d\n"
        "WrapStyle: 2\n"
        "ScaledBorderAndShadow: yes\n"
        "\n"
        "[V4+ Styles]\n"
        "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, "
        "OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, "
        "ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, "
        "Alignment, MarginL, MarginR, MarginV, Encoding\n"
        "Style: Danmu,SimHei,%d,&H" + alpha + "FFFFFF,&H" + alpha + "FFFFFF,"
        "&H" + alpha + "000000,&H" + alpha + "000000,"
        "0,0,0,0,100,100,0,0,1,2,0,7,0,0,0,1\n"
        "Style: DanmuTop,SimHei,%d,&H" + alpha + "FFFFFF,&H" + alpha + "FFFFFF,"
        "&H" + alpha + "000000,&H" + alpha + "000000,0,0,0,0,100,100,0,0,1,2,0,8,0,0,0,1\n"
        "Style: DanmuBottom,SimHei,%d,&H" + alpha + "FFFFFF,&H" + alpha + "FFFFFF,"
        "&H" + alpha + "000000,&H" + alpha + "000000,0,0,0,0,100,100,0,0,1,2,0,2,0,0,0,1\n"
        "\n"
        "[Events]\n"
        "Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, "
        "Effect, Text\n"
    ) % (PLAY_RES_X, PLAY_RES_Y, font_size, font_size, font_size)

    scroll_free = [0.0] * rows       # time a scroll row can accept a new danmu
    top_free = [0.0] * rows
    bottom_free = [0.0] * rows
    lines = []

    for t, mode, color, text in parsed:
        start = t + offset_seconds
        if start < 0:
            continue
        color_tag = _color_tag(color)
        if mode == 5:  # top static
            row = min(range(rows), key=lambda i: top_free[i])
            if top_free[row] > start:
                continue
            y = row * row_height + 4
            end = start + static_seconds
            top_free[row] = end
            lines.append("Dialogue: 0,%s,%s,DanmuTop,,0,0,0,,{\\pos(%d,%d)}%s%s%s"
                         % (_ass_time(start), _ass_time(end), PLAY_RES_X // 2,
                            y, alpha_tag, color_tag, text))
        elif mode == 4:  # bottom static
            row = min(range(rows), key=lambda i: bottom_free[i])
            if bottom_free[row] > start:
                continue
            y = PLAY_RES_Y - row * row_height - 4
            end = start + static_seconds
            bottom_free[row] = end
            lines.append("Dialogue: 0,%s,%s,DanmuBottom,,0,0,0,,{\\pos(%d,%d)}%s%s%s"
                         % (_ass_time(start), _ass_time(end), PLAY_RES_X // 2,
                            y, alpha_tag, color_tag, text))
        else:  # scrolling (mode 1 and anything else)
            width = _text_width(text, font_size)
            row = min(range(rows), key=lambda i: scroll_free[i])
            if scroll_free[row] > start:
                continue
            y = row * row_height + 4
            end = start + scroll_seconds
            # The row frees once this danmu's tail has fully entered the
            # screen, i.e. after travelling its own text width.
            speed = (PLAY_RES_X + width) / scroll_seconds
            scroll_free[row] = start + (width / speed if speed > 0 else scroll_seconds)
            lines.append(
                "Dialogue: 0,%s,%s,Danmu,,0,0,0,,{\\move(%d,%d,-%d,%d)}%s%s%s"
                % (_ass_time(start), _ass_time(end), PLAY_RES_X, y,
                   int(width) + 10, y, alpha_tag, color_tag, text))

    return header + "\n".join(lines) + "\n", len(lines)
