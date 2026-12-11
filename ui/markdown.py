"""마크다운 렌더링 유틸리티: Qt RichText용 HTML 변환."""
from __future__ import annotations

import re
from html import escape, unescape

from markdown_it import MarkdownIt


_MD = MarkdownIt("commonmark", {"linkify": True})
_MD.enable("table")

_CODE_BG = "#0F172A"
_CODE_FG = "#E2E8F0"

_ASSISTANT_PALETTE = {
    "body": "#1E293B",
    "strong": "#0F172A",
    "h1": "#4338CA",
    "h2": "#6D28D9",
    "h3": "#0369A1",
    "h4": "#047857",
    "link": "#2563EB",
    "code_fg": "#BE123C",
    "code_bg": "#FFE4E6",
    "quote_fg": "#3730A3",
    "quote_bg": "#EEF2FF",
    "quote_border": "#6366F1",
    "hr": "#C7D2FE",
}

_USER_PALETTE = {
    "body": "#312E81",
    "strong": "#1E1B4B",
    "h1": "#4338CA",
    "h2": "#6D28D9",
    "h3": "#075985",
    "h4": "#065F46",
    "link": "#1D4ED8",
    "code_fg": "#BE123C",
    "code_bg": "#FFFFFF",
    "quote_fg": "#3730A3",
    "quote_bg": "#C7D2FE",
    "quote_border": "#4338CA",
    "hr": "#A5B4FC",
}

_KEYWORDS = frozenset(
    "def class return if else elif for while import from as with try except "
    "finally raise lambda yield pass break continue and or not in is None "
    "True False function var let const new this typeof instanceof switch "
    "case default void int string bool double float char public private "
    "static final async await go package func type struct interface "
    "match enum extends implements super".split()
)

_TOKEN_RE = re.compile(
    r"(?P<comment>\#[^\n]*|//[^\n]*)"
    r"|(?P<string>\"(?:\\.|[^\"\\])*\"|'(?:\\.|[^'\\])*'|`(?:\\.|[^`\\])*`)"
    r"|(?P<number>\b\d[\d_]*(?:\.\d+)?\b)"
    r"|(?P<name>[A-Za-z_][A-Za-z0-9_]*)"
)


def _highlight_code(code: str) -> str:
    """다크 코드블록용 가벼운 신택스 하이라이트."""
    out: list[str] = []
    pos = 0
    for match in _TOKEN_RE.finditer(code):
        out.append(escape(code[pos:match.start()]))
        text = match.group(0)
        kind = match.lastgroup
        esc = escape(text)
        if kind == "comment":
            out.append(f'<span style="color:#A5B4FC; font-style:italic;">{esc}</span>')
        elif kind == "string":
            out.append(f'<span style="color:#FDE68A;">{esc}</span>')
        elif kind == "number":
            out.append(f'<span style="color:#FDBA74;">{esc}</span>')
        elif kind == "name":
            if text in _KEYWORDS:
                out.append(f'<span style="color:#F472B6; font-weight:600;">{esc}</span>')
            elif match.end() < len(code) and code[match.end()] == "(":
                out.append(f'<span style="color:#7DD3FC;">{esc}</span>')
            else:
                out.append(esc)
        pos = match.end()
    out.append(escape(code[pos:]))
    return "".join(out)


def _clean_style(style: str) -> str:
    """Qt RichText가 지원하는 CSS 속성만 남김."""
    allowed = {
        "color",
        "font-family",
        "font-size",
        "font-weight",
        "font-style",
        "background-color",
        "padding",
        "padding-left",
        "padding-right",
        "padding-top",
        "padding-bottom",
        "margin",
        "margin-left",
        "margin-right",
        "margin-top",
        "margin-bottom",
        "border",
        "border-left",
        "border-top",
        "border-bottom",
        "border-radius",
        "display",
        "white-space",
        "line-height",
        "text-decoration",
        "text-align",
    }
    out = []
    for part in style.split(";"):
        part = part.strip()
        if ":" in part:
            key, val = part.split(":", 1)
            key = key.strip()
            if key in allowed:
                out.append(f"{key}:{val.strip()}")
    return "; ".join(out)


def _post_process_html(html: str, pal: dict[str, str]) -> str:
    """Qt RichText에 최적화된 HTML 후처리."""

    def code_repl(match: re.Match[str]) -> str:
        code = unescape(match.group(1)).rstrip("\n")
        style = (
            f"background-color:{_CODE_BG}; color:{_CODE_FG}; "
            "font-family:Consolas, monospace; font-size:12px; "
            "padding:10px 12px; border-radius:8px; margin:8px 0;"
        )
        return f'<pre style="{style}">{_highlight_code(code)}</pre>'

    html = re.sub(
        r"<pre><code(?:[^>]*)>(.*?)</code></pre>",
        code_repl,
        html,
        flags=re.DOTALL | re.IGNORECASE,
    )

    # 구분선
    html = re.sub(
        r"<hr\s*/?>",
        f'<div style="border-top: 2px solid {pal["hr"]}; margin: 10px 0;"></div>',
        html,
        flags=re.IGNORECASE,
    )

    # 표: Qt RichText 테이블로 유지 (셀 배경/테두리 스타일 적용)
    def _cell_align(attrs: str) -> str:
        match = re.search(r"text-align\s*:\s*(left|center|right)", attrs or "")
        return f" text-align: {match.group(1)};" if match else ""

    html = re.sub(
        r"<table[^>]*>",
        '<table border="1" cellspacing="0" cellpadding="5" style="border: 1px solid #CBD5E1; margin: 10px 0;">',
        html,
        flags=re.IGNORECASE,
    )
    html = re.sub(
        r"<th(?=[\s>])([^>]*)>",
        lambda m: (
            f'<th style="font-weight: 700; background-color: #E2E8F0; color: {pal["strong"]}; '
            f'padding: 4px 8px; border: 1px solid #CBD5E1;{_cell_align(m.group(1))}">'
        ),
        html,
        flags=re.IGNORECASE,
    )
    html = re.sub(
        r"<td([^>]*)>",
        lambda m: f'<td style="padding: 4px 8px; border: 1px solid #CBD5E1;{_cell_align(m.group(1))}">',
        html,
        flags=re.IGNORECASE,
    )

    # style 속성 정리
    html = re.sub(
        r'style="([^"]*)"',
        lambda m: f'style="{_clean_style(m.group(1))}"' if m.group(1).strip() else "",
        html,
    )

    # <br> 정규화
    html = html.replace("<br/>", "<br>")
    html = re.sub(r"<br\s*/?\s*>", "<br>", html, flags=re.IGNORECASE)

    return html


def markdown_to_rich_text(md: str, *, variant: str = "assistant") -> str:
    """마크다운 문자열을 Qt RichText용 HTML 문자열로 변환."""
    if not md:
        return ""
    pal = _USER_PALETTE if variant == "user" else _ASSISTANT_PALETTE
    html = _MD.render(md)
    html = _post_process_html(html, pal)

    html = re.sub(
        r"<strong>",
        f'<strong style="color: {pal["strong"]}; font-weight: 700;">',
        html,
        flags=re.IGNORECASE,
    )
    html = re.sub(
        r'<a href="([^"]+)">',
        rf'<a href="\1" style="color: {pal["link"]}; font-weight: 600;">',
        html,
        flags=re.IGNORECASE,
    )
    html = re.sub(
        r"<code>([^<]+)</code>",
        rf'<code style="font-family: Consolas, monospace; background-color: {pal["code_bg"]}; padding: 1px 5px; border-radius: 4px; color: {pal["code_fg"]};">\1</code>',
        html,
        flags=re.IGNORECASE,
    )
    html = html.replace(
        "<blockquote>",
        f'<blockquote style="background-color: {pal["quote_bg"]}; border-left: 4px solid {pal["quote_border"]}; color: {pal["quote_fg"]}; margin: 8px 0; padding: 6px 12px;">',
        1,
    )
    for level, size in [
        ("h1", "22px"),
        ("h2", "18px"),
        ("h3", "15px"),
        ("h4", "14px"),
    ]:
        html = re.sub(
            rf"<{level}>",
            f'<{level} style="font-size: {size}; font-weight: 700; color: {pal[level]}; margin: 12px 0 6px 0;">',
            html,
            flags=re.IGNORECASE,
        )
    html = re.sub(
        r"<ul>",
        '<ul style="margin: 6px 0; padding-left: 20px;">',
        html,
        flags=re.IGNORECASE,
    )
    html = re.sub(
        r"<ol>",
        '<ol style="margin: 6px 0; padding-left: 20px;">',
        html,
        flags=re.IGNORECASE,
    )
    html = re.sub(
        r"<li>",
        '<li style="margin: 3px 0;">',
        html,
        flags=re.IGNORECASE,
    )
    return (
        f'<div style="font-family: \'Malgun Gothic\', \'Segoe UI\', sans-serif; '
        f'line-height: 1.55; color: {pal["body"]};">{html}</div>'
    )
