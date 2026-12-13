# -*- coding: utf-8 -*-
"""
tex2html_preview.py —— 把 main.tex 转成单文件 HTML（用于无 TeX 环境下出 PDF 预览）

用法：
    python tex2html_preview.py            # 生成 预览_排版.html
    （随后用 Chrome/Edge 无头模式打印为 PDF，见 build_preview_pdf.sh）

说明：只支持本项目用到的 LaTeX 子集（ctexart + booktabs + longtable + graphicx）。
      公式用手写的子集解析器转成 HTML/Unicode，不做完整 TeX 排版。
"""
import base64
import html
import os
import re
import sys

SRC = "main.tex"
OUT = "预览_排版.html"
FIG = "fig"

# ---------------- 内联命令表 ----------------
SYM = {
    "mu": "\u03bc", "Omega": "\u03a9", "omega": "\u03c9", "eta": "\u03b7",
    "Delta": "\u0394", "delta": "\u03b4", "phi": "\u03c6", "varphi": "\u03c6",
    "tau": "\u03c4", "lambda": "\u03bb", "pi": "\u03c0", "alpha": "\u03b1",
    "beta": "\u03b2", "theta": "\u03b8", "gamma": "\u03b3", "sigma": "\u03c3",
    "rho": "\u03c1", "varepsilon": "\u03b5", "epsilon": "\u03b5",
    "times": "\u00d7", "cdot": "\u00b7", "pm": "\u00b1", "mp": "\u2213",
    "leq": "\u2264", "le": "\u2264", "geq": "\u2265", "ge": "\u2265",
    "neq": "\u2260", "ne": "\u2260", "approx": "\u2248", "equiv": "\u2261",
    "sim": "\u223c", "propto": "\u221d", "to": "\u2192", "rightarrow": "\u2192",
    "leftarrow": "\u2190", "leftrightarrow": "\u2194", "Rightarrow": "\u21d2",
    "infty": "\u221e", "partial": "\u2202", "nabla": "\u2207",
    "circ": "\u00b0", "degree": "\u00b0", "prime": "\u2032",
    "ldots": "\u2026", "cdots": "\u22ef", "pm_": "\u00b1",
    "sum": "\u2211", "int": "\u222b", "sqrt_": "\u221a",
    "parallel": "\u2225", "angle": "\u2220", "per": "\u2032",
    "gg": "\u226b", "ll": "\u226a", "star": "\u2605", "bullet": "\u2022",
}
SPACE = {",": "\u2009", ";": "\u2005", ":": "\u2005", "!": "", " ": " ",
         "quad": "\u2003", "qquad": "\u2003\u2003", "enspace": "\u2002"}


def esc(s):
    return html.escape(s, quote=False)


class MathParser:
    """递归下降解析 LaTeX 数学子集 -> HTML"""

    def __init__(self, s):
        self.s = s
        self.i = 0

    def group(self):
        """读一个 {...} 组或单个 token，返回 HTML"""
        self.skip_space()
        if self.i >= len(self.s):
            return ""
        if self.s[self.i] == "{":
            self.i += 1
            out = self.run(stop="}")
            self.i += 1
            return out
        if self.s[self.i] == "\\":
            return self.command()
        c = self.s[self.i]
        self.i += 1
        return esc(c)

    def skip_space(self):
        while self.i < len(self.s) and self.s[self.i] in " \t\n":
            self.i += 1

    def command(self):
        self.i += 1  # 吃掉反斜杠
        if self.i >= len(self.s):
            return ""
        if not self.s[self.i].isalpha():
            c = self.s[self.i]
            self.i += 1
            return SPACE.get(c, esc(c))
        j = self.i
        while j < len(self.s) and self.s[j].isalpha():
            j += 1
        name = self.s[self.i:j]
        self.i = j

        if name in ("frac", "dfrac", "tfrac"):
            num = self.group()
            den = self.group()
            return ('<span class="frac"><span class="n">%s</span>'
                    '<span class="d">%s</span></span>' % (num, den))
        if name in ("mathrm", "text", "textbf", "mathit", "mathsf", "mathcal",
                    "operatorname", "textnormal", "mbox"):
            return self.group()
        if name in ("overline", "bar"):
            return '<span style="text-decoration:overline">%s</span>' % self.group()
        if name == "sqrt":
            return "√(%s)" % self.group()
        if name in ("left", "right", "big", "Big", "bigg", "Bigg"):
            self.skip_space()
            if self.i < len(self.s) and self.s[self.i] == ".":
                self.i += 1
                return ""
            return self.group()
        if name in ("textsuperscript", "textsubscript"):
            tag = "sup" if name == "textsuperscript" else "sub"
            return "<%s>%s</%s>" % (tag, self.group(), tag)
        if name in SPACE:
            return SPACE[name]
        if name in SYM:
            return SYM[name]
        # 未知命令：丢弃名字，保留后续内容
        return ""

    def run(self, stop=None):
        out = []
        while self.i < len(self.s):
            c = self.s[self.i]
            if stop and c == stop:
                break
            if c == "\\":
                out.append(self.command())
                continue
            if c in "^_":
                self.i += 1
                arg = self.group()
                tag = "sup" if c == "^" else "sub"
                out.append("<%s>%s</%s>" % (tag, arg, tag))
                continue
            if c == "{":
                out.append(self.group())
                continue
            if c == "~":
                self.i += 1
                out.append("&nbsp;")
                continue
            if c == "-" and self.s[self.i:self.i + 2] == "--":
                self.i += 2
                out.append("\u2013")
                continue
            out.append(esc(c))
            self.i += 1
        return "".join(out)


def math_inline(expr):
    return '<span class="m">%s</span>' % MathParser(expr.strip()).run()


def math_display(expr):
    return '<div class="eq"><span class="m">%s</span></div>' % MathParser(expr.strip()).run()


# ---------------- 正文内联转换 ----------------
def inline(s):
    # 数学 $...$（先保护，避免后续处理误伤）
    store = []

    def keep(html_frag):
        store.append(html_frag)
        return "\x00%d\x00" % (len(store) - 1)

    s = re.sub(r"\$\$(.+?)\$\$", lambda m: keep(math_display(m.group(1))), s, flags=re.S)
    s = re.sub(r"(?<!\\)\$(.+?)(?<!\\)\$", lambda m: keep(math_inline(m.group(1))), s, flags=re.S)

    s = s.replace("\\%", "%").replace("\\_", "_").replace("\\&", "&amp;")
    s = s.replace("\\#", "#").replace("\\{", "{").replace("\\}", "}")
    s = s.replace("\\LaTeX{}", "LaTeX").replace("\\LaTeX", "LaTeX")
    s = re.sub(r"\\textsuperscript\{([^{}]*)\}", r"<sup>\1</sup>", s)
    s = re.sub(r"\\textbf\{([^{}]*)\}", r"<strong>\1</strong>", s)
    s = re.sub(r"\\emph\{([^{}]*)\}", r"<em>\1</em>", s)
    s = re.sub(r"\\texttt\{([^{}]*)\}", r'<code>\1</code>', s)
    s = re.sub(r"\\underline\{([^{}]*)\}", r'<u>\1</u>', s)
    s = re.sub(r"\\href\{[^{}]*\}\{([^{}]*)\}", r"\1", s)
    s = re.sub(r"\\ref\{([^}]*)\}", lambda m: REFS.get(m.group(1), "?"), s)
    s = re.sub(r"\\eqref\{([^}]*)\}", lambda m: "(" + REFS.get(m.group(1), "?") + ")", s)
    s = s.replace("~", "&nbsp;")
    s = s.replace("---", "\u2014").replace("--", "\u2013")
    s = s.replace("\\\\", "<br>")
    s = re.sub(r"\\[a-zA-Z]+\*?(\[[^\]]*\])?", "", s)  # 其余命令丢弃
    s = s.replace("{", "").replace("}", "")
    # 还原数学
    s = re.sub(r"\x00(\d+)\x00", lambda m: store[int(m.group(1))], s)
    return s


REFS = {}
COUNTERS = {"sec": 0, "sub": 0, "tab": 0, "fig": 0, "eq": 0, "app": 0}
SEC_LABEL = "0"


def next_num(kind):
    if kind == "tab":
        COUNTERS["tab"] += 1
        return "%s-%d" % (SEC_LABEL, COUNTERS["tab"])
    if kind == "fig":
        COUNTERS["fig"] += 1
        return "%s-%d" % (SEC_LABEL, COUNTERS["fig"])
    if kind == "eq":
        COUNTERS["eq"] += 1
        return "%d" % COUNTERS["eq"]
    return ""


# ---------------- 结构扫描 ----------------
BEGIN = re.compile(r"\\begin\{(\w+\*?)\}")
HEAD = re.compile(r"\\(section|subsection|subsubsection)\*?\{")
CAP = re.compile(r"\\caption\{((?:[^{}]|\{[^{}]*\})*)\}")


def find_env(s, i):
    """从 i（指向 \\begin{name}）返回 (inner, end_pos)。支持同名环境嵌套。"""
    m = BEGIN.match(s, i)
    name = m.group(1)
    depth = 1
    j = m.end()
    pat = re.compile(r"\\(begin|end)\{%s\}" % re.escape(name))
    while True:
        mm = pat.search(s, j)
        if not mm:
            return s[m.end():], len(s)
        if mm.group(1) == "begin":
            depth += 1
        else:
            depth -= 1
            if depth == 0:
                return s[m.end():mm.start()], mm.end()
        j = mm.end()


def brace_arg(s, i):
    """读 {..}，返回 (内容, 结尾位置)。i 指向 { """
    depth = 0
    j = i
    while j < len(s):
        if s[j] == "{":
            depth += 1
        elif s[j] == "}":
            depth -= 1
            if depth == 0:
                return s[i + 1:j], j + 1
        j += 1
    return s[i + 1:], len(s)


def parse_rows(body, ncol):
    body = re.sub(r"\\(toprule|midrule|bottomrule|hline)", "", body)
    body = re.sub(r"\\cmidrule(\([^)]*\))?\{[^}]*\}", "", body)
    body = re.sub(r"\\addlinespace(\[[^\]]*\])?", "", body)
    body = re.sub(r"\\(small|footnotesize|scriptsize|centering|arraystretch)", "", body)
    body = re.sub(r"\\setlength\{[^}]*\}\{[^}]*\}", "", body)
    rows = []
    for raw in re.split(r"\\\\(?:\s*\[[^\]]*\])?", body):
        raw = raw.strip()
        if not raw or raw in ("\\",):
            continue
        cells = []
        for c in re.split(r"(?<!\\)&", raw):
            c = c.strip()
            mc = re.match(r"\\multicolumn\{(\d+)\}\{[^}]*\}\{(.*)\}$", c, re.S)
            if mc:
                cells.extend([mc.group(2)] * 1)
                cells[-1] = mc.group(2)
                for _ in range(int(mc.group(1)) - 1):
                    cells.append("")
                continue
            mr = re.match(r"\\multirow\{(\d+)\}\{[^}]*\}\{(.*)\}$", c, re.S)
            if mr:
                c = mr.group(2)
            cells.append(c)
        while len(cells) < ncol:
            cells.append("")
        rows.append(cells[:ncol])
    return rows


def col_spec(spec):
    """返回 (列数, [对齐方式])"""
    aligns = []
    i = 0
    while i < len(spec):
        c = spec[i]
        if c in "lcrX":
            aligns.append({"l": "left", "c": "center", "r": "right", "X": "left"}[c])
            i += 1
        elif c in "pmb":
            # 跳过参数
            j = spec.find("{", i)
            if j < 0:
                i += 1
                continue
            _, e = brace_arg(spec, j)
            i = e
            aligns.append("left")
        elif c in ">@!|":
            j = spec.find("{", i)
            if j < 0:
                i += 1
                continue
            _, e = brace_arg(spec, j)
            i = e
        elif c == "*":
            m = re.match(r"\*\{(\d+)\}", spec[i:])
            if not m:
                i += 1
                continue
            i += m.end()
            j = spec.find("{", i)
            sub, e = brace_arg(spec, j)
            n2, a2 = col_spec(sub)
            aligns.extend(a2 * int(m.group(1)))
            i = e
        else:
            i += 1
    return len(aligns), aligns


def render_table(inner, kind, caption, label, spec=None):
    if spec is None:
        spec_m = re.search(r"\\begin\{%s\}\{((?:[^{}]|\{[^{}]*\})*)\}" % kind, inner)
        if not spec_m:
            return ""
        spec = spec_m.group(1)
        inner = inner[spec_m.end():]
    if spec is not None:
        inner = re.sub(r"^\s*\{((?:[^{}]|\{[^{}]*\})*)\}", "", inner, count=1)
    body = re.split(r"\\end\{%s\}" % kind, inner)[0]
    body = re.sub(r"\\caption\{((?:[^{}]|\{[^{}]*\})*)\}", "", body)
    body = re.sub(r"\\nonumber", "", body)
    if kind == "longtable":
        # longtable 结构：\caption ..\endfirsthead 表头 \endhead 页脚\endfoot 表体
        head = ""
        if "\\endfirsthead" in body:
            head, body = body.split("\\endfirsthead", 1)
        if "\\endhead" in body:
            pre, body = body.split("\\endhead", 1)
            if not head.strip():
                head = pre
            if "\\endfoot" in body:
                body = body.split("\\endfoot", 1)[-1]
            if "\\endlastfoot" in body:
                body = body.split("\\endlastfoot", 1)[-1]
        body = head + body
    body = re.sub(r"\\label\{[^}]*\}", "", body)
    ncol, aligns = col_spec(spec)
    rows = parse_rows(body, ncol)
    if not rows:
        return ""
    num = next_num("tab")
    if label:
        REFS[label] = num
    width = "100%"
    colgroup = ""
    pw = [float(x) for x in re.findall(r"p\{([\d.]+)cm\}", spec)]
    if pw and len(pw) == ncol:
        tot = sum(pw)
        colgroup = "<colgroup>" + "".join('<col style="width:%.1f%%">' % (w / tot * 100) for w in pw) + "</colgroup>"
    th = "".join('<th style="text-align:%s">%s</th>' % (a, inline(c)) for a, c in zip(aligns, rows[0]))
    tb = ""
    for r in rows[1:]:
        tb += "<tr>" + "".join('<td style="text-align:%s">%s</td>' % (a, inline(c)) for a, c in zip(aligns, r)) + "</tr>"
    cap = ('<div class="cap">表 %s&nbsp;&nbsp;%s</div>' % (num, inline(caption))) if caption else ""
    cls = "lt" if kind == "longtable" else "tb"
    if colgroup:
        cls += " fixed"
    return ('<div class="tblwrap">%s<table class="%s" style="width:%s">%s<thead><tr>%s</tr></thead>'
            '<tbody>%s</tbody></table></div>' % (cap, cls, width, colgroup, th, tb))


def img_data(path):
    for cand in (path, os.path.join(FIG, path)):
        if os.path.exists(cand):
            ext = os.path.splitext(cand)[1].lower().lstrip(".")
            mime = "image/png" if ext == "png" else ("image/jpeg" if ext in ("jpg", "jpeg") else "image/" + ext)
            with open(cand, "rb") as f:
                return "data:%s;base64,%s" % (mime, base64.b64encode(f.read()).decode())
    return ""


def render_figure(inner, caption, label):
    m = re.search(r"\\includegraphics(?:\[([^\]]*)\])?\{([^}]+)\}", inner)
    num = next_num("fig")
    if label:
        REFS[label] = num
    if not m:
        return ""
    opt, path = m.group(1) or "", m.group(2)
    w = 0.85
    wm = re.search(r"width\s*=\s*([\d.]+)\s*\\(?:text|line)width", opt)
    if wm:
        w = float(wm.group(1))
    data = img_data(path)
    if not data:
        return '<div class="fig"><div class="missing">［缺图：%s］</div></div>' % esc(path)
    cap = ('<div class="figcap">图 %s&nbsp;&nbsp;%s</div>' % (num, inline(caption))) if caption else ""
    return ('<div class="fig"><img src="%s" style="width:%.0f%%">%s</div>' % (data, w * 100, cap))


def render_list(inner, kind):
    tag = "ol" if kind == "enumerate" else "ul"
    parts = re.split(r"\\item(?=\s|\[)", inner)
    items = []
    for p in parts[1:]:
        p = p.strip()
        lab = ""
        if p.startswith("["):
            e = p.find("]")
            lab, p = p[1:e], p[e + 1:]
        body = inline(p).strip()
        if kind == "description" and lab:
            items.append("<li><strong>%s</strong>&nbsp;%s</li>" % (inline(lab), body))
        else:
            items.append("<li>%s</li>" % body)
    cls = ' class="desc"' if kind == "description" else ""
    return "<%s%s>%s</%s>" % (tag, cls, "".join(items), tag)


def body_to_html(src, appendix=False):
    if (not appendix) and "\\appendix" in src:
        a, b = src.split("\\appendix", 1)
        return body_to_html(a) + body_to_html(b, True)
    out = []
    i = 0
    sec_no = 0
    app_no = 0

    while i < len(src):
        if src.startswith("\\appendix", i):
            appendix = True
            i += len("\\appendix")
            continue

        if src.startswith("\\section", i):
            m = HEAD.match(src, i)
            if not m:
                out.append(inline(src[i]))
                i += 1
                continue
            j = m.end() - 1
            title, j = brace_arg(src, j)
            i = j
            # 吃掉同行的 \label
            lm = re.match(r"\s*\\label\{([^}]*)\}", src[i:])
            label = None
            if lm:
                label = lm.group(1)
                i += lm.end()
            if appendix:
                app_no += 1
                title_id = chr(64 + app_no)
            else:
                sec_no += 1
                title_id = str(sec_no)
            COUNTERS["tab"] = 0
            COUNTERS["fig"] = 0
            COUNTERS["sub"] = 0
            SEC_LABEL = title_id
            globals()["SEC_LABEL"] = title_id
            if label:
                REFS[label] = title_id
            out.append('<h1 id="s%s">%s&nbsp;&nbsp;%s</h1>' % (title_id, title_id, inline(title)))
            continue

        if src.startswith("\\subsection", i):
            m = HEAD.match(src, i)
            if not m:
                out.append(inline(src[i]))
                i += 1
                continue
            j = m.end() - 1
            title, j = brace_arg(src, j)
            i = j
            lm = re.match(r"\s*\\label\{([^}]*)\}", src[i:])
            label = None
            if lm:
                label = lm.group(1)
                i += lm.end()
            COUNTERS["sub"] += 1
            sub = "%s.%d" % (SEC_LABEL, COUNTERS["sub"])
            if label:
                REFS[label] = sub
            out.append("<h2>%s&nbsp;&nbsp;%s</h2>" % (sub, inline(title)))
            continue

        if src.startswith("\\begin", i):
            inner, end = find_env(src, i)
            kind = BEGIN.match(src, i).group(1)
            cap = CAP.search(inner)
            caption = cap.group(1) if cap else ""
            lm = re.search(r"\\label\{([^}]*)\}", inner)
            label = lm.group(1) if lm else None

            if kind == "table":
                out.append(render_table(inner, "tabular", caption, label))
            elif kind == "longtable":
                bm = BEGIN.match(src, i)
                _, se = brace_arg(src, bm.end())
                spec_l = src[bm.end() + 1:se - 1]
                out.append(render_table(inner, "longtable", caption, label, spec_l))
            elif kind == "figure":
                out.append(render_figure(inner, caption, label))
            elif kind == "equation":
                num = next_num("eq")
                if label:
                    REFS[label] = num
                txt = re.sub(r"\\label\{[^}]*\}", "", inner)
                out.append('<div class="eqrow"><span class="m">%s</span><span class="eqno">(%s)</span></div>'
                           % (MathParser(txt.strip()).run(), num))
            elif kind in ("itemize", "enumerate", "description"):
                out.append(render_list(inner, kind))
            elif kind == "abstract":
                out.append('<div class="abstract"><div class="abstitle">摘&nbsp;&nbsp;要</div>%s</div>'
                           % inline(inner))
            elif kind == "titlepage":
                out.append('<div class="cover">%s</div>' % inline(inner))
            elif kind == "thebibliography":
                items = re.split(r"\\bibitem\{[^}]*\}", inner)
                li = "".join("<li>%s</li>" % inline(x.strip()) for x in items[1:])
                out.append('<h1>参考文献</h1><ol class="bib">%s</ol>' % li)
            elif kind == "tableofcontents":
                out.append("<!--TOC-->")
            elif kind == "center":
                out.append(render_table(inner, "tabular", "", None) if "\\begin{tabular}" in inner else inline(inner))
            elif kind == "tabular":
                out.append(render_table(inner, "tabular", "", None))
            else:
                out.append(inline(inner))
            i = end
            continue

        # 普通段落：累积到下一个结构
        nxt = min([p for p in (
            src.find("\\begin", i), src.find("\\section", i),
            src.find("\\subsection", i), len(src)) if p >= 0])
        chunk = src[i:nxt]
        i = nxt
        para = inline(chunk).strip()
        if not para:
            continue
        if para.startswith("<!--TOC"):
            out.append(para)
            continue
        out.append("<p>%s</p>" % para)
    return "\n".join(out)


def build_toc(html_body):
    items = []
    for m in re.finditer(r'<h([12])(?:\s+id="s[^"]*")?>(.*?)</h\1>', html_body, re.S):
        lvl = int(m.group(1))
        txt = re.sub(r"<[^>]+>", "", m.group(2)).replace("&nbsp;", " ")
        txt = re.sub(r"\s+", " ", txt).strip()
        if lvl == 1:
            items.append('<li class="l1">%s</li>' % txt)
        else:
            items.append('<li class="l2">%s</li>' % txt)
    return '<div class="tocpage"><h1 class="toc">目&nbsp;&nbsp;录</h1><ul class="toc">%s</ul>' \
           '<p class="tocnote">（本预览版不显示页码；XeLaTeX 编译后目录页码自动生成）</p></div>' % "".join(items)


CSS = """
@page { size: A4; margin: 22mm 20mm 20mm 20mm; }
* { box-sizing: border-box; }
body { font-family: "Times New Roman", "SimSun", "宋体", serif; font-size: 10.8pt;
       line-height: 1.75; color: #111; margin: 0; text-align: justify; }
p { margin: 0 0 0.45em 0; text-indent: 2em; }
h1 { font-family: "SimHei", "黑体", sans-serif; font-size: 15pt; margin: 1.1em 0 0.5em 0;
     page-break-after: avoid; border-left: 4px solid #1a4c8b; padding-left: 0.5em; }
h2 { font-family: "SimHei", "黑体", sans-serif; font-size: 12pt; margin: 0.95em 0 0.4em 0;
     page-break-after: avoid; }
ul, ol { margin: 0.3em 0 0.6em 0; padding-left: 1.7em; }
li { margin-bottom: 0.22em; }
ul.desc { list-style: none; padding-left: 0.4em; }
code { font-family: Consolas, monospace; font-size: 9pt; background: #f4f4f4; padding: 0 2px; }
.tblwrap { margin: 0.7em 0 0.9em 0; page-break-inside: auto; }
.cap { font-size: 9.6pt; font-weight: bold; text-align: center; margin-bottom: 0.25em;
       font-family: "SimHei", "黑体", sans-serif; page-break-after: avoid; }
table { border-collapse: collapse; font-size: 9.1pt; line-height: 1.45; }
table thead th { border-top: 1.6px solid #000; border-bottom: 1.1px solid #000;
                 padding: 3px 4px; font-weight: bold; }
table tbody td { padding: 2.6px 4px; border-bottom: 0.4px solid #d8d8d8; vertical-align: top; }
table tbody tr:last-child td { border-bottom: 1.4px solid #000; }
table.fixed { table-layout: fixed; word-break: break-word; }
table.lt thead { display: table-header-group; }
table.lt tr { page-break-inside: avoid; }
.fig { text-align: center; margin: 0.8em 0 0.9em 0; page-break-inside: avoid; }
.fig img { max-width: 100%; max-height: 218mm; border: 0.5px solid #eee; }
.figcap { font-size: 9.4pt; margin-top: 0.3em; font-family: "SimHei", "黑体", sans-serif; }
.missing { color: #c00; font-size: 9pt; }
.eq, .eqrow { text-align: center; margin: 0.55em 0; position: relative; }
.eqrow .eqno { position: absolute; right: 0; top: 0; font-size: 10pt; }
.m { font-family: "Cambria Math", "Times New Roman", serif; }
.frac { display: inline-block; vertical-align: middle; text-align: center; font-size: 0.92em; }
.frac .n { display: block; border-bottom: 0.8px solid #111; padding: 0 3px; }
.frac .d { display: block; padding: 0 3px; }
.abstract { margin: 1.4em 0 1em 0; padding: 0.8em 1.1em; background: #f7f9fc;
            border: 0.5px solid #dbe3ee; page-break-inside: avoid; }
.abstract p { font-size: 10.2pt; }
.abstitle { text-align: center; font-family: "SimHei", "黑体", sans-serif;
            font-size: 12pt; margin-bottom: 0.5em; letter-spacing: 0.3em; }
.cover { height: 235mm; page-break-after: always; text-align: center; padding-top: 45mm; }
.cover p { text-indent: 0; }
.cover .t1 { font-family: "SimHei", "黑体", sans-serif; font-size: 27pt; letter-spacing: 0.12em; }
.cover .t2 { font-family: "SimHei", "黑体", sans-serif; font-size: 20pt; letter-spacing: 0.5em;
             margin-top: 0.7em; }
.cover .t3 { font-size: 13pt; margin-top: 0.7em; color: #333; }
.cover table { margin: 30mm auto 0 auto; font-size: 12pt; }
.cover table td { border: none !important; padding: 5px 8px; }
.tocpage { page-break-after: always; }
h1.toc { border: none; text-align: center; letter-spacing: 0.4em; font-size: 15pt; }
ul.toc { list-style: none; padding-left: 0; font-size: 10.6pt; }
ul.toc li.l1 { font-weight: bold; margin-top: 0.45em; }
ul.toc li.l2 { padding-left: 2em; font-weight: normal; }
.tocnote { text-align: center; color: #777; font-size: 9pt; margin-top: 1.5em; }
ol.bib { padding-left: 1.9em; font-size: 9.8pt; }
ol.bib li { margin-bottom: 0.35em; }
"""


def main():
    src = open(SRC, encoding="utf-8").read()
    body = src[src.index("\\begin{document}") + len("\\begin{document}"):]
    body = body[:body.rindex("\\end{document}")]
    body = re.sub(r"(?m)^%.*$", "", body)
    # 预处理：封面与目录
    cover = ""
    m = re.search(r"\\begin\{titlepage\}(.*?)\\end\{titlepage\}", body, flags=re.S)
    if m:
        cover_src = m.group(1)
        body = body.replace(m.group(0), "")
        t = re.findall(r"\\\\(?:Huge|LARGE|large)?", cover_src)
        title = re.search(r"\{\\Huge\\bfseries ([^}]*)\\par\}", cover_src)
        sub = re.search(r"\{\\LARGE ([^}]*)\\par\}", cover_src)
        ev = re.search(r"\{\\large (E[^}]*)\\par\}", cover_src)
        rows = re.findall(r"^([^&\\]+?)\s*&\s*(.*?)\s*\\\\", cover_src, flags=re.M)
        table = "".join("<tr><td style='text-align:right'>%s</td><td style='text-align:left'>%s</td></tr>"
                        % (inline(a.strip()), inline(b.strip())) for a, b in rows)
        cover = ('<div class="cover"><div class="t1">%s</div><div class="t2">%s</div>'
                 '<div class="t3">%s</div><table>%s</table></div>'
                 % (inline(title.group(1)) if title else "", "设 计 报 告",
                    inline(ev.group(1)) if ev else "", table))
    body = body.replace("\\tableofcontents", "")
    # 第一遍：只用于给全部 label 定编号（正文里存在大量前置引用）
    body_to_html(body)
    COUNTERS.update({"sec": 0, "sub": 0, "tab": 0, "fig": 0, "eq": 0, "app": 0})
    globals()["SEC_LABEL"] = "0"
    # 第二遍：正式渲染，此时 REFS 已完整
    html_body = body_to_html(body)
    toc = build_toc(html_body)
    doc = ("<!DOCTYPE html><html lang='zh-CN'><head><meta charset='utf-8'>"
           "<title>可调直流降压稳压电源 设计报告</title><style>%s</style></head><body>%s%s%s"
           "<script>if(location.hash){var e=document.querySelector(location.hash);"
           "if(e)e.scrollIntoView({block:'start'});}</script></body></html>"
           % (CSS, cover, toc, html_body))
    open(OUT, "w", encoding="utf-8").write(doc)
    print("生成", OUT, len(doc), "字节")


if __name__ == "__main__":
    main()
