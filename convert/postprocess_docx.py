#!/usr/bin/env python3
"""postprocess_docx.py — детерминированная постобработка DOCX после pandoc.

Делает то, что pandoc не умеет для ГОСТ-документа:
  1) титульный лист (центрирование/жирность/разрывы по плану);
  2) СОДЕРЖАНИЕ: статические строки с отточием и номерами страниц (п.6.13);
  3) структурные заголовки — по центру, ПРОПИСНЫМИ, с новой страницы (п.6.2.1);
  4) подписи рисунков/таблиц — keepNext/keepLines (дефекты D1/D2);
  5) таблицы — повтор шапки (tblHeader), запрет разрыва строк, линии (D3, п.6.6.6);
  6) формулы — нумерация справа в круглых скобках (п.6.8.3, дефект D6/D5);
  7) перенос СПИСКА ИСПОЛЬЗОВАННЫХ ИСТОЧНИКОВ перед приложениями (п.6.16);
  8) PNG-fallback для SVG (D7) — выполняется в latex2docx.sh отдельным шагом,
     если включён режим --math=svg (см. embeds.py).

Использование:
    postprocess_docx.py --docx out/main.raw.docx --plan out/docx-source.plan.json \
        --out out/main.docx [--toc-pages out/toc-pages.json] [--report out/main.docx.report.json]
"""
from __future__ import annotations

import argparse
import copy
import json
import re
import sys
from pathlib import Path

from docx import Document
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Cm, Pt, Twips

try:
    from embeds import add_svg_png_fallbacks
except Exception:  # запуск не из каталога convert/
    add_svg_png_fallbacks = None

FONT = "Times New Roman"
TEXT_WIDTH_TWIPS = 9354  # A4 (210мм) - 30мм - 15мм = 165мм ≈ 9354 twips
ALIGN = {"center": "center", "right": "right", "left": "left", "both": "both"}


BLOCK_TW = "240"
BLOCK_TW_AFTER = "240"


def el(tag: str, **attrs) -> OxmlElement:
    e = OxmlElement(tag)
    for k, v in attrs.items():
        if k.startswith("w_") or k.startswith("m_"):
            e.set(qn(k.replace("_", ":", 1)), str(v))
        else:
            e.set(k, str(v))
    return e


def make_run(text: str, *, bold=False, size_pt: int | None = None,
             font: str = FONT, italic=False, lang: str = "") -> OxmlElement:
    r = OxmlElement("w:r")
    rpr = OxmlElement("w:rPr")
    rfonts = OxmlElement("w:rFonts")
    for a in ("w:ascii", "w:hAnsi", "w:cs"):
        rfonts.set(qn(a), font)
    rpr.append(rfonts)
    if bold:
        rpr.append(OxmlElement("w:b"))
    if italic:
        rpr.append(OxmlElement("w:i"))
    if size_pt:
        sz = OxmlElement("w:sz")
        sz.set(qn("w:val"), str(int(size_pt * 2)))
        rpr.append(sz)
        szcs = OxmlElement("w:szCs")
        szcs.set(qn("w:val"), str(int(size_pt * 2)))
        rpr.append(szcs)
    if lang:
        lg = OxmlElement("w:lang")
        lg.set(qn("w:val"), {"ru": "ru-RU", "en": "en-US"}.get(lang, lang))
        rpr.append(lg)
    r.append(rpr)
    t = OxmlElement("w:t")
    t.set(qn("xml:space"), "preserve")
    t.text = text
    r.append(t)
    return r


def make_para(*, style: str | None = None, runs: list[OxmlElement] | None = None,
              text: str | None = None, jc: str | None = None,
              left_cm: float | None = None, first_line_cm: float | None = None,
              line: float | None = None, before_pt: float | None = None,
              after_pt: float | None = None, keep_next=False, keep_lines=False,
              page_break=False, tabs: list[dict] | None = None,
              bold=False, size_pt: int | None = None) -> OxmlElement:
    p = OxmlElement("w:p")
    ppr = OxmlElement("w:pPr")
    if style:
        ppr.append(el("w:pStyle", w_val=style))
    if tabs:
        tabs_el = OxmlElement("w:tabs")
        for t in tabs:
            tab = OxmlElement("w:tab")
            tab.set(qn("w:val"), t.get("val", "left"))
            tab.set(qn("w:pos"), str(t["pos"]))
            if t.get("leader"):
                tab.set(qn("w:leader"), t["leader"])
            tabs_el.append(tab)
        ppr.append(tabs_el)
    if jc:
        ppr.append(el("w:jc", w_val=jc))
    if left_cm is not None or first_line_cm is not None:
        ind = OxmlElement("w:ind")
        ind.set(qn("w:left"), str(int(Cm(left_cm or 0).twips)))
        ind.set(qn("w:firstLine"), str(int(Cm(first_line_cm or 0).twips)))
        ppr.append(ind)
    if line is not None or before_pt is not None or after_pt is not None:
        sp = OxmlElement("w:spacing")
        sp.set(qn("w:before"), str(int((before_pt or 0) * 20)))
        sp.set(qn("w:after"), str(int((after_pt or 0) * 20)))
        sp.set(qn("w:line"), str(int((line or 1.5) * 240)))
        sp.set(qn("w:lineRule"), "auto")
        ppr.append(sp)
    for tag, flag in (("w:keepNext", keep_next), ("w:keepLines", keep_lines),
                      ("w:pageBreakBefore", page_break)):
        if flag:
            ppr.append(OxmlElement(tag))
    p.append(ppr)
    run_list = runs if runs is not None else ([make_run(text, bold=bold, size_pt=size_pt)]
                                              if text is not None else [])
    for r in run_list:
        p.append(r)
    return p


def para_text(p) -> str:
    el_ = p._p if hasattr(p, "_p") else p
    return "".join(t.text or "" for t in el_.iter(qn("w:t")))


def style_name(p) -> str:
    ps = p.find(qn("w:pPr"))
    if ps is not None:
        st = ps.find(qn("w:pStyle"))
        if st is not None:
            return st.get(qn("w:val"))
    return ""


def set_para_style(p_el, style_id: str) -> None:
    ppr = p_el.find(qn("w:pPr"))
    if ppr is None:
        ppr = OxmlElement("w:pPr")
        p_el.insert(0, ppr)
    for old in ppr.findall(qn("w:pStyle")):
        ppr.remove(old)
    st = OxmlElement("w:pStyle")
    st.set(qn("w:val"), style_id)
    ppr.insert(0, st)


def set_ppr_attr(p_el, tag: str, **attrs) -> None:
    ppr = p_el.find(qn("w:pPr"))
    if ppr is None:
        ppr = OxmlElement("w:pPr")
        p_el.insert(0, ppr)
    for old in ppr.findall(qn(tag)):
        ppr.remove(old)
    e = OxmlElement(tag)
    for k, v in attrs.items():
        e.set(qn(k), v)
    ppr.append(e)


def clear_indent(p_el) -> None:
    ppr = p_el.find(qn("w:pPr"))
    if ppr is None:
        ppr = OxmlElement("w:pPr")
        p_el.insert(0, ppr)
    for old in ppr.findall(qn("w:ind")):
        ppr.remove(old)


# ------------------------------------------------------------- title page ---
def title_signatures(doc, plan):
    """Титул профиля guap: линии и пояснения под каждой подписью, как в PDF.
    Вставляем после fix_tables, чтобы эти поля не получили оформление таблиц данных.
    """
    paras = doc.paragraphs
    for p, spec in zip(paras, plan.get("titlepage", [])):
        if not spec.get("signature") or para_text(p).split() != spec["text"].split():
            continue
        names, labels = spec["signature"]
        table = doc.add_table(rows=1, cols=5)
        tbl = table._tbl
        set_col_widths(tbl, [37, 5, 22, 5, 31], TEXT_WIDTH_TWIPS)
        borders = el("w:tblBorders")
        for edge in ("top", "left", "bottom", "right", "insideH", "insideV"):
            borders.append(el(f"w:{edge}", w_val="nil"))
        tbl.tblPr.append(borders)
        _order_children(tbl.tblPr, TBLPR_ORDER)
        row = table.rows[0]
        row._tr.get_or_add_trPr().append(el("w:cantSplit"))
        for cell, name, label in zip(row.cells[::2], names, labels):
            tc = cell._tc
            tc.get_or_add_tcPr().append(el("w:vAlign", w_val="bottom"))
            tc.remove(cell.paragraphs[0]._p)
            for index, (value, size) in enumerate(((name, 14), (label, 10))):
                para = make_para(text=value or "\u00a0", size_pt=size, jc="center", first_line_cm=0, line=1)
                if index == 0:
                    line = el("w:pBdr")
                    line.append(el("w:bottom", w_val="single", w_sz="4", w_space="1", w_color="000000"))
                    para.find(qn("w:pPr")).append(line)
                tc.append(para)
        p._p.getparent().replace(p._p, tbl)


def format_titlepage(paras, plan, report) -> None:
    specs = plan.get("titlepage", [])
    if not specs:
        return
    for i, spec in enumerate(specs):
        if i >= len(paras):
            report["warnings"].append("титул: в DOCX меньше абзацев, чем в плане")
            break
        p = paras[i]
        if para_text(p).strip() != spec["text"].strip():
            report["warnings"].append(
                f"титул: несовпадение текста абзаца {i}: {para_text(p)[:40]!r} != {spec['text'][:40]!r}")
        ppr = p._p.get_or_add_pPr()
        for old in ppr.findall(qn("w:jc")):
            ppr.remove(old)
        jc = OxmlElement("w:jc")
        jc.set(qn("w:val"), ALIGN.get(spec["align"], "center"))
        ppr.append(jc)
        clear_indent(p._p)
        ind = OxmlElement("w:ind")
        ind.set(qn("w:left"), "0")
        ind.set(qn("w:firstLine"), str(int(Cm(spec.get("indent_cm") or 0).twips)))
        ppr.append(ind)
        for tag in ("w:spacing", "w:keepNext", "w:keepLines"):
            for old in ppr.findall(qn(tag)):
                ppr.remove(old)
        sp = OxmlElement("w:spacing")
        sp.set(qn("w:before"), str(int(spec.get("space_before_pt", 0) * 20)))
        sp.set(qn("w:after"), str(int(spec.get("space_after_pt", 0) * 20)))
        sp.set(qn("w:line"), str(int(spec.get("line", 1.0) * 240)))
        sp.set(qn("w:lineRule"), "auto")
        ppr.append(sp)
        if spec.get("runs") is not None:
            # шапка тезисов: прогоны с полужирным/курсивом заново (pandoc дал один прогон текста)
            for r in p._p.findall(qn("w:r")):
                p._p.remove(r)
            for rr in spec["runs"]:
                p._p.append(make_run(rr.get("t", ""), bold=bool(rr.get("b")), italic=bool(rr.get("i")),
                                     size_pt=spec.get("size_pt"), lang=spec.get("lang", "")))
            continue
        for r in p._p.findall(qn("w:r")):
            rpr = r.find(qn("w:rPr"))
            if rpr is None:
                rpr = OxmlElement("w:rPr")
                r.insert(0, rpr)
            rfonts = rpr.find(qn("w:rFonts"))
            if rfonts is None:
                rfonts = OxmlElement("w:rFonts")
                rpr.insert(0, rfonts)
            for a in ("w:ascii", "w:hAnsi", "w:cs"):
                rfonts.set(qn(a), FONT)
            for old in rpr.findall(qn("w:b")):
                rpr.remove(old)
            if spec.get("bold"):
                rpr.append(OxmlElement("w:b"))
            sz = str(int(spec.get("size_pt", 14) * 2))
            for tag in ("w:sz", "w:szCs"):
                for old in rpr.findall(qn(tag)):
                    rpr.remove(old)
                s = OxmlElement(tag)
                s.set(qn("w:val"), sz)
                rpr.append(s)
    report["counts"]["titlepage_lines"] = len(specs)


# ------------------------------------------------------------------- TOC ----
def build_toc_elements(plan, toc_pages: dict[str, int] | None,
                       report) -> list[OxmlElement]:
    headings = plan.get("headings", [])
    if not headings or not plan.get("toc", True):
        return []          # содержание отключено: заголовки в плане — только для сверки и оформления
    elements: list[OxmlElement] = []
    # заголовок СОДЕРЖАНИЕ
    elements.append(make_para(style="StructuralHeading", text=plan.get("toc_heading", "СОДЕРЖАНИЕ"),
                              bold=True, size_pt=(plan.get("page") or {}).get("font_pt", 14), keep_next=True))
    missing = 0
    for h in headings:
        level = h.get("level", 1)
        text = h["text"]
        page = None
        if toc_pages:
            page = toc_pages.get(text)
            if page is None:
                page = toc_pages.get(_norm(text))
            if page is None:
                for k, v in toc_pages.items():
                    if _norm(k) == _norm(text):
                        page = v
                        break
            if page is None:
                missing += 1
        left = {1: 0.0, 2: 0.75, 3: 1.5}.get(level, 0.0)
        runs = [make_run(text)]
        runs.append(make_run("\t"))
        runs.append(make_run(str(page) if page is not None else ""))
        elements.append(make_para(
            runs=runs, jc="left", left_cm=left, first_line_cm=0,
            line=1.5, before_pt=0, after_pt=0, keep_lines=True,
            tabs=[{"val": "right", "pos": TEXT_WIDTH_TWIPS, "leader": "dot"}]))
    if toc_pages and missing:
        report["warnings"].append(f"СОДЕРЖАНИЕ: не определены страницы для {missing} пунктов")
    report["counts"]["toc_entries"] = len(headings)
    return elements


def _norm(s: str) -> str:
    return " ".join(s.replace("\u00a0", " ").split()).lower()


# -------------------------------------------------------------- headings ----
def fix_headings(doc, plan, report) -> None:
    # вставляемые постобработкой заголовки (СПИСОК ИСПОЛЬЗОВАННЫХ ИСТОЧНИКОВ)
    # не участвуют в сверке «заголовок DOCX <-> план»: их ещё нет в документе
    expected = [h for h in plan.get("headings", []) if not h.get("inserted")]
    idx = 0
    appendix_titles = {a["heading"]: a["title"] for a in plan.get("appendix_titles", [])
                       if a.get("heading")}
    last_appendix_heading = None
    for p in doc.paragraphs:
        if style_name(p._p) in ("Heading1", "Heading2", "Heading3", "StructuralHeading"):
            text = para_text(p).strip()
            if idx >= len(expected):
                report["warnings"].append(f"заголовок вне плана: {text!r}")
                continue
            exp = expected[idx]
            if _norm(text) != _norm(exp["text"]):
                report["warnings"].append(
                    f"заголовок не совпал с планом: DOCX={text!r} plan={exp['text']!r}")
            if exp.get("structural"):
                set_para_style(p._p, "StructuralHeading")
                if not text.isupper() and plan.get("structural_upper", True):
                    # привести текст к ПРОПИСНЫМ (п.6.2.1)
                    for t in p._p.iter(qn("w:t")):
                        if t.text:
                            t.text = t.text.upper()
                set_ppr_attr(p._p, "w:jc", **{"w:val": "center"})
                clear_indent(p._p)
                set_ppr_attr(p._p, "w:keepNext")
                if (plan.get("page") or {}).get("section_newpage", True):
                    set_ppr_attr(p._p, "w:pageBreakBefore")
                if exp.get("appendix"):
                    last_appendix_heading = exp["text"]
            else:
                # ensure keepNext для заголовка (D2)
                set_ppr_attr(p._p, "w:keepNext")
            idx += 1
    if last_appendix_heading:
        # первый абзац после заголовка приложения — название приложения
        title = appendix_titles.get(last_appendix_heading)
        if title:
            for p in doc.paragraphs:
                if _norm(para_text(p)) == _norm(title) and style_name(p._p) not in (
                        "Heading1", "StructuralHeading"):
                    set_para_style(p._p, "AppendixTitle")
                    set_ppr_attr(p._p, "w:jc", **{"w:val": "center"})
                    break
    report["counts"]["headings"] = idx


# ---------------------------------------------------------------- figures ---
def fix_figures(doc, report) -> None:
    paras = doc.paragraphs
    count = 0
    for i, p in enumerate(paras):
        sn = style_name(p._p)
        if sn == "CaptionedFigure" or (p._p.find(".//" + qn("a:blip")) is not None):
            set_ppr_attr(p._p, "w:keepNext")   # рисунок держится с подписью (D1)
            set_ppr_attr(p._p, "w:keepLines")
            set_ppr_attr(p._p, "w:jc", **{"w:val": "center"})
            clear_indent(p._p)
            count += 1
            if i + 1 < len(paras) and style_name(paras[i + 1]._p) == "ImageCaption":
                cap = paras[i + 1]._p
                set_ppr_attr(cap, "w:jc", **{"w:val": "center"})
                clear_indent(cap)
                set_ppr_attr(cap, "w:keepLines")
    report["counts"]["figures"] = count


# ---------------------------------------------------------------- tables ----
def _add_tbl_borders(tbl) -> None:
    tblPr = tbl.find(qn("w:tblPr"))
    if tblPr is None:
        tblPr = OxmlElement("w:tblPr")
        tbl.insert(0, tblPr)
    for old in tblPr.findall(qn("w:tblBorders")):
        tblPr.remove(old)
    borders = OxmlElement("w:tblBorders")
    for edge in ("top", "left", "bottom", "right", "insideH", "insideV"):
        e = OxmlElement(f"w:{edge}")
        e.set(qn("w:val"), "single")
        e.set(qn("w:sz"), "4")
        e.set(qn("w:space"), "0")
        e.set(qn("w:color"), "000000")
        borders.append(e)
    tblPr.append(borders)
    # ширина на всю полосу набора
    for old in tblPr.findall(qn("w:tblW")):
        tblPr.remove(old)
    w = OxmlElement("w:tblW")
    w.set(qn("w:w"), "5000")
    w.set(qn("w:type"), "pct")
    tblPr.append(w)
    for old in tblPr.findall(qn("w:jc")):
        tblPr.remove(old)
    jc = OxmlElement("w:jc")
    jc.set(qn("w:val"), "left")
    tblPr.append(jc)


def set_col_widths(tbl_el, fracs: list[float], text_twips: int) -> None:
    """Ширины столбцов (доли строки, как в PDF): сетка и ширина каждой ячейки; раскладка фиксированная —
    Word и LibreOffice не перераспределяют по содержимому."""
    tw = [max(200, int(text_twips * f / sum(fracs))) for f in fracs]
    grid = tbl_el.find(qn("w:tblGrid"))
    if grid is None or len(grid.findall(qn("w:gridCol"))) != len(tw):
        return
    for gc, w in zip(grid.findall(qn("w:gridCol")), tw):
        gc.set(qn("w:w"), str(w))
    tblPr = tbl_el.find(qn("w:tblPr"))
    if tblPr is not None:
        for old in tblPr.findall(qn("w:tblLayout")):
            tblPr.remove(old)
        lay = OxmlElement("w:tblLayout")
        lay.set(qn("w:type"), "fixed")
        tblPr.append(lay)
    for tr in tbl_el.findall(qn("w:tr")):
        for j, tc in enumerate(tr.findall(qn("w:tc"))):
            if j >= len(tw):
                break
            tcPr = tc.find(qn("w:tcPr"))
            if tcPr is None:
                tcPr = OxmlElement("w:tcPr")
                tc.insert(0, tcPr)
            for old in tcPr.findall(qn("w:tcW")):
                tcPr.remove(old)
            w = OxmlElement("w:tcW")
            w.set(qn("w:w"), str(tw[j]))
            w.set(qn("w:type"), "dxa")
            tcPr.insert(0, w)


TBLPR_ORDER = ["tblStyle", "tblpPr", "tblOverlap", "bidiVisual", "tblStyleRowBandSize", "tblStyleColBandSize", "tblW",
               "jc", "tblCellSpacing", "tblInd", "tblBorders", "shd", "tblLayout", "tblCellMar", "tblLook",
               "tblCaption", "tblDescription"]


def _order_children(el, order: list[str]) -> None:
    rank = {qn(f"w:{n}"): i for i, n in enumerate(order)}
    kids = list(el)
    kids.sort(key=lambda c: rank.get(c.tag, len(order)))
    for c in kids:
        el.remove(c)
        el.append(c)


def unwrap_figure_tables(doc, report) -> None:
    """pandoc кладёт рисунок, содержимое которого — таблица (сетка подрисунков), в таблицу-обёртку
    FigureTable 1×1. Обёртка снимается: сетка становится таблицей верхнего уровня на том же месте."""
    n = 0
    for tbl in list(doc.element.body.iterchildren(qn("w:tbl"))):
        st = tbl.find(qn("w:tblPr") + "/" + qn("w:tblStyle"))
        if st is None or st.get(qn("w:val")) != "FigureTable":
            continue
        inner = tbl.find(qn("w:tr") + "/" + qn("w:tc") + "/" + qn("w:tbl"))
        if inner is None:
            continue
        tbl.addprevious(inner)
        tbl.getparent().remove(tbl)
        n += 1
    report["counts"]["subfigure_grids"] = n


def fix_subfig_grid(tbl, report) -> None:
    """Сетка подрисунков: без рамок, по центру; всё сцеплено с общей подписью (keepNext), строки не рвутся."""
    # LibreOffice объединяет соседние таблицы одного стиля. Без разделителя сетка
    # подрисунков убирает границы и меняет ширины последней таблицы перед рисунком.
    prev = tbl.getprevious()
    if prev is not None and prev.tag == qn("w:tbl"):
        gap = make_para(keep_next=True)
        set_ppr_attr(gap, "w:spacing", **{"w:before": "0", "w:after": "0", "w:line": "120", "w:lineRule": "exact"})
        tbl.addprevious(gap)
    tblPr = tbl.find(qn("w:tblPr"))
    if tblPr is None:
        tblPr = OxmlElement("w:tblPr")
        tbl.insert(0, tblPr)
    for tag in ("w:tblBorders", "w:jc", "w:tblW", "w:tblCellMar"):
        for old in tblPr.findall(qn(tag)):
            tblPr.remove(old)
    borders = OxmlElement("w:tblBorders")
    for edge in ("top", "left", "bottom", "right", "insideH", "insideV"):
        e = OxmlElement(f"w:{edge}")
        e.set(qn("w:val"), "nil")
        borders.append(e)
    tblPr.append(borders)
    w = OxmlElement("w:tblW")
    w.set(qn("w:w"), "5000")
    w.set(qn("w:type"), "pct")
    tblPr.append(w)
    jc = OxmlElement("w:jc")
    jc.set(qn("w:val"), "center")
    tblPr.append(jc)
    # Отступ между картинками уже учтён в ширине подрисунка (0,98 ширины колонки).
    margins = OxmlElement("w:tblCellMar")
    for side in ("left", "right"):
        margin = OxmlElement(f"w:{side}")
        margin.set(qn("w:w"), "0")
        margin.set(qn("w:type"), "dxa")
        margins.append(margin)
    tblPr.append(margins)
    for tr in tbl.findall(qn("w:tr")):
        trPr = tr.find(qn("w:trPr"))
        if trPr is None:
            trPr = OxmlElement("w:trPr")
            tr.insert(0, trPr)
        if trPr.find(qn("w:cantSplit")) is None:
            trPr.append(OxmlElement("w:cantSplit"))
        # Как в minipage[t] с картинкой на первой строке, низ картинок совпадает.
        for tc in tr.findall(qn("w:tc")):
            props = tc.get_or_add_tcPr()
            props.get_or_add_vAlign().set(qn("w:val"), "bottom")
        for p in tr.iter(qn("w:p")):
            set_ppr_attr(p, "w:ind", **{"w:left": "0", "w:firstLine": "0"})
            set_ppr_attr(p, "w:jc", **{"w:val": "center"})
            set_ppr_attr(p, "w:keepNext")
            set_ppr_attr(p, "w:keepLines")
    cap = tbl.getnext()
    if cap is not None and cap.tag == qn("w:p") and style_name(cap) == "ImageCaption":
        set_ppr_attr(cap, "w:jc", **{"w:val": "center"})
        clear_indent(cap)
        set_ppr_attr(cap, "w:keepLines")
    report["counts"]["subfigure_grids_fixed"] = report["counts"].get("subfigure_grids_fixed", 0) + 1


def fix_tables(doc, report, plan=None) -> None:
    specs = (plan or {}).get("tables") or []
    if specs and len(specs) != len(doc.tables):
        report["warnings"].append(f"таблицы: в DOCX {len(doc.tables)}, в плане {len(specs)} — ширины столбцов не заданы")
        specs = []
    page = (plan or {}).get("page") or {}
    ml, mr = (page.get("margins_mm") or [30, 15])[:2]
    text_twips = int((210 - ml - mr) / 25.4 * 1440)
    for ti, tbl in enumerate(doc.tables):
        if ti < len(specs) and specs[ti].get("widths"):
            set_col_widths(tbl._tbl, specs[ti]["widths"], text_twips)
        if ti < len(specs) and specs[ti].get("kind") == "subfig":
            fix_subfig_grid(tbl._tbl, report)
            _order_children(tbl._tbl.find(qn("w:tblPr")), TBLPR_ORDER)
            continue
        _add_tbl_borders(tbl._tbl)
        if tbl._tbl.find(qn("w:tblPr")) is not None:
            _order_children(tbl._tbl.find(qn("w:tblPr")), TBLPR_ORDER)   # порядок свойств — по схеме OOXML
        rows = tbl.rows
        if not rows:
            continue
        # шапка повторяется на каждой странице (D3, п.6.6.3)
        first_tr = rows[0]._tr
        trPr = first_tr.find(qn("w:trPr"))
        if trPr is None:
            trPr = OxmlElement("w:trPr")
            first_tr.insert(0, trPr)
        if trPr.find(qn("w:tblHeader")) is None:
            trPr.append(OxmlElement("w:tblHeader"))
        # строки не разрываются между страницами
        for row in rows:
            trPr = row._tr.find(qn("w:trPr"))
            if trPr is None:
                trPr = OxmlElement("w:trPr")
                row._tr.insert(0, trPr)
            if trPr.find(qn("w:cantSplit")) is None:
                trPr.append(OxmlElement("w:cantSplit"))
        # формат ячеек: без абзацного отступа, одинарный интервал, 12 pt
        for ri, row in enumerate(rows):
            for cell in row.cells:
                for p in cell.paragraphs:
                    # без абзацного отступа: у стилей Compact/Body Text он 1,25 см — явный ноль
                    set_ppr_attr(p._p, "w:ind", **{"w:left": "0", "w:firstLine": "0"})
                    set_ppr_attr(p._p, "w:spacing", **{"w:line": "240", "w:lineRule": "auto"})
                    if ri == 0:
                        set_ppr_attr(p._p, "w:jc", **{"w:val": "center"})
                    else:
                        set_ppr_attr(p._p, "w:jc", **{"w:val": "left"})
                    for r in p._p.findall(qn("w:r")):
                        rpr = r.find(qn("w:rPr"))
                        if rpr is None:
                            rpr = OxmlElement("w:rPr")
                            r.insert(0, rpr)
                        for tag in ("w:sz", "w:szCs"):
                            for old in rpr.findall(qn(tag)):
                                rpr.remove(old)
                            s = OxmlElement(tag)
                            s.set(qn("w:val"), "24")  # 12 pt — допустимо меньше текста (п.6.6.7)
                            rpr.append(s)
        # подпись таблицы — над таблицей, keepNext (D1-аналог)
        prev = tbl._tbl.getprevious()
        while prev is not None:
            if prev.tag == qn("w:p"):
                if style_name(prev) == "TableCaption" or para_text(prev).strip():
                    if style_name(prev) == "TableCaption":
                        set_ppr_attr(prev, "w:keepNext")
                        set_ppr_attr(prev, "w:keepLines")
                        set_ppr_attr(prev, "w:jc", **{"w:val": "left"})
                        clear_indent(prev)
                    break
            prev = prev.getprevious()
    report["counts"]["tables"] = len(doc.tables)


# -------------------------------------------------------------- equations ---
def fix_equations(doc, plan, report) -> None:
    seq = plan.get("display_math", [])
    paras = [p for p in doc.paragraphs if p._p.find(qn("m:oMathPara")) is not None]
    report["counts"]["equations_total"] = len(paras)
    report["counts"]["equations_numbered"] = sum(1 for e in seq if e.get("numbered"))
    if len(paras) != len(seq):
        report["warnings"].append(
            f"формулы: в DOCX {len(paras)} display-math, в плане {len(seq)} — нумерация может съехать")
    for p, meta in zip(paras, seq):
        p_el = p._p
        omml_para = p_el.find(qn("m:oMathPara"))
        if omml_para is None:
            continue
        math_children = [c for c in omml_para if c.tag == qn("m:oMath")]
        if not meta.get("numbered"):
            # без номера: по центру, с отбивками (п.6.8.1)
            jc = omml_para.find(qn("m:oMathParaPr"))
            if jc is not None:
                j = jc.find(qn("m:jc"))
                if j is not None:
                    j.set(qn("m:val"), "center")
            set_ppr_attr(p_el, "w:spacing", **{"w:before": BLOCK_TW, "w:after": BLOCK_TW_AFTER,
                                               "w:line": "240", "w:lineRule": "auto"})
            clear_indent(p_el)
            continue
        number = meta.get("number") or ""
        # новая нумерованная строка: таб-стопы center/right + формула + (N)
        new_p = OxmlElement("w:p")
        ppr = OxmlElement("w:pPr")
        tabs = OxmlElement("w:tabs")
        for val, pos in (("center", TEXT_WIDTH_TWIPS // 2), ("right", TEXT_WIDTH_TWIPS)):
            tab = OxmlElement("w:tab")
            tab.set(qn("w:val"), val)
            tab.set(qn("w:pos"), str(pos))
            tabs.append(tab)
        ppr.append(tabs)
        ind = OxmlElement("w:ind")
        ind.set(qn("w:left"), "0")
        ind.set(qn("w:firstLine"), "0")
        ppr.append(ind)
        sp = OxmlElement("w:spacing")
        sp.set(qn("w:before"), BLOCK_TW)
        sp.set(qn("w:after"), BLOCK_TW_AFTER)
        sp.set(qn("w:line"), "240")
        sp.set(qn("w:lineRule"), "auto")
        ppr.append(sp)
        new_p.append(ppr)
        run_tab1 = OxmlElement("w:r")
        run_tab1.append(OxmlElement("w:tab"))
        new_p.append(run_tab1)
        for mc in math_children:
            new_p.append(copy.deepcopy(mc))
        run_tab2 = OxmlElement("w:r")
        run_tab2.append(OxmlElement("w:tab"))
        new_p.append(run_tab2)
        new_p.append(make_run(f"({number})"))
        p_el.addprevious(new_p)
        p_el.getparent().remove(p_el)


# ------------------------------------------------- svg-формулы (--math=svg) --
def fix_svg_equations(doc, plan, report) -> None:
    """Нумерация display-формул, отрендеренных в SVG (math2svg.lua).

    pandoc переименовывает картинки в word/media/rIdNN.svg, поэтому номер
    формулы восстанавливается по порядку абзацев-картинок: рисунки (стиль
    CaptionedFigure/Figure) пропускаются, остальные картинки идут в том же
    порядке, что display-формулы в плане.
    """
    seq = plan.get("display_math", [])
    if not seq:
        return
    eq_paras = []
    for p in doc.paragraphs:
        if p._p.find(".//" + qn("a:blip")) is None:
            continue
        if style_name(p._p) in ("CaptionedFigure", "Figure"):
            continue
        eq_paras.append(p)
    if len(eq_paras) != len(seq):
        report["warnings"].append(
            f"SVG-формулы: найдено {len(eq_paras)} картинок-формул, в плане {len(seq)}")
    found = 0
    for p, meta in zip(eq_paras, seq):
        p_el = p._p
        if not meta.get("numbered"):
            set_ppr_attr(p_el, "w:jc", **{"w:val": "center"})
            clear_indent(p_el)
            set_para_style(p_el, "EquationImage")
            found += 1
            continue
        number = meta.get("number") or ""
        new_p = OxmlElement("w:p")
        ppr = OxmlElement("w:pPr")
        tabs = OxmlElement("w:tabs")
        for val, pos in (("center", TEXT_WIDTH_TWIPS // 2), ("right", TEXT_WIDTH_TWIPS)):
            tab = OxmlElement("w:tab")
            tab.set(qn("w:val"), val)
            tab.set(qn("w:pos"), str(pos))
            tabs.append(tab)
        ppr.append(tabs)
        ind = OxmlElement("w:ind")
        ind.set(qn("w:left"), "0")
        ind.set(qn("w:firstLine"), "0")
        ppr.append(ind)
        sp = OxmlElement("w:spacing")
        sp.set(qn("w:before"), BLOCK_TW)
        sp.set(qn("w:after"), BLOCK_TW_AFTER)
        sp.set(qn("w:line"), "240")
        sp.set(qn("w:lineRule"), "auto")
        ppr.append(sp)
        new_p.append(ppr)
        set_para_style(new_p, "EquationImage")
        tab_run = OxmlElement("w:r")
        tab_run.append(OxmlElement("w:tab"))
        new_p.append(tab_run)
        for child in list(p_el):
            if child.tag == qn("w:pPr"):
                continue
            new_p.append(copy.deepcopy(child))
        tab_run2 = OxmlElement("w:r")
        tab_run2.append(OxmlElement("w:tab"))
        new_p.append(tab_run2)
        new_p.append(make_run(f"({number})"))
        p_el.addprevious(new_p)
        p_el.getparent().remove(p_el)
        found += 1
    report["counts"]["equations_from_svg"] = found


# ----------------------------------------------------------- bibliography ---# ----------------------------------------------------------- bibliography ---
def relocate_bibliography(doc, plan, report) -> None:
    if plan.get("bibliography_inline"):
        # LDE v2: список источников уже стоит на своём месте (формирует сам LDE, не citeproc)
        report["counts"]["bibliography_entries"] = plan.get("bibliography_count", 0)
        return
    paras = doc.paragraphs
    bib = [p._p for p in paras if style_name(p._p) == "Bibliography"]
    anchor = None
    for p in paras:
        t = para_text(p).strip()
        if t.upper().startswith("ПРИЛОЖЕНИЕ"):
            anchor = p._p
            break
    heading = make_para(style="StructuralHeading",
                        text=plan.get("bibliography_heading",
                                      "СПИСОК ИСПОЛЬЗОВАННЫХ ИСТОЧНИКОВ"),
                        bold=True, size_pt=14, keep_next=True)
    if not bib:
        report["warnings"].append(
            "список использованных источников пуст (нет \\RdeCite в тексте?)")
    if anchor is not None:
        anchor.addprevious(heading)
        for b in bib:
            anchor.addprevious(b)
    else:
        last = paras[-1]._p if paras else None
        if last is not None:
            last.addnext(heading)
            cursor = heading
            for b in bib:
                cursor.addnext(b)
                cursor = b
    report["counts"]["bibliography_entries"] = len(bib)


# ------------------------------------------------------------ svg fallback --
def svg_fallback(docx_path: Path, report) -> None:
    """Добавить PNG-fallback к SVG-картинкам (D7, MS-ODRAWXML).

    Реализация минимальная: если SVG вставлен как image part без fallback,
    конвертируем SVG -> PNG через ImageMagick и заменяем blip на PNG,
    сохраняя SVG в asvg:svgBlip (Word 2016+ покажет SVG).
    """
    try:
        import zipfile
        import re as _re
        import subprocess
        import tempfile
    except Exception:  # pragma: no cover
        return
    with zipfile.ZipFile(docx_path) as z:
        names = z.namelist()
        svgs = [n for n in names if n.startswith("word/media/") and n.lower().endswith(".svg")]
        if not svgs:
            return
    report["warnings"].append(
        f"SVG в DOCX: {len(svgs)} шт.; PNG-fallback выполняет qa/fix_docx.py "
        "(D7) — постобработка не дублирует эту операцию")
    report["counts"]["svg_images"] = len(svgs)


# ------------------------------------------------------------- переносы ----
# Порядок дочерних элементов w:settings (ECMA-376, CT_Settings) — до и после autoHyphenation.
_SETTINGS_BEFORE = ("writeProtection", "view", "zoom", "removePersonalInformation", "removeDateAndTime",
                    "doNotDisplayPageBoundaries", "displayBackgroundShape", "printPostScriptOverText",
                    "printFractionalCharacterWidth", "printFormsData", "embedTrueTypeFonts", "embedSystemFonts",
                    "saveSubsetFonts", "saveFormsData", "mirrorMargins", "alignBordersAndEdges",
                    "bordersDoNotSurroundHeader", "bordersDoNotSurroundFooter", "gutterAtTop", "hideSpellingErrors",
                    "hideGrammaticalErrors", "activeWritingStyle", "proofState", "formsDesign", "attachedTemplate",
                    "linkStyles", "stylePaneFormatFilter", "stylePaneSortMethod", "documentType", "mailMerge",
                    "revisionView", "trackRevisions", "doNotTrackMoves", "doNotTrackFormatting", "documentProtection",
                    "autoFormatOverride", "styleLockTheme", "styleLockQFSet", "defaultTabStop")


def set_hyphenation(doc, on: bool, report) -> None:
    """Настройка документа hyphenation: false — автоперенос в Word/LibreOffice выключен явно
    (w:autoHyphenation w:val="false"); true — как было (без элемента: решает программа)."""
    if on:
        return
    st = doc.settings.element
    for e in st.findall(qn("w:autoHyphenation")):
        st.remove(e)
    el = OxmlElement("w:autoHyphenation")
    el.set(qn("w:val"), "false")
    before = {qn("w:" + n) for n in _SETTINGS_BEFORE}
    last = None
    for ch in st:
        if ch.tag in before:
            last = ch
    if last is not None:
        last.addnext(el)
    else:
        st.insert(0, el)
    report["steps"].append("переносы слов выключены (autoHyphenation=false)")


# ------------------------------------------------------------------ main ----
def _gde_width_twips() -> int:
    """Ширина «где » в Times New Roman 14 pt (для выравнивания обозначений в пояснениях)."""
    try:
        import subprocess
        from PIL import ImageFont
        path = subprocess.run(["fc-match", "-f", "%{file}", "Times New Roman"], capture_output=True, text=True).stdout
        f = ImageFont.truetype(path, 1400)
        return int(round(f.getlength("где ") / 100 * 20))
    except Exception:
        return 460


def fix_explications(doc, report) -> None:
    """Пояснения к формуле: «где» без отступа, обозначения следующих строк — под обозначением первой."""
    w = str(_gde_width_twips())
    n = 0
    for p in doc.paragraphs:
        ts = list(p._p.iter(qn("w:t")))
        if not ts or not ts[0].text or ts[0].text[0] not in "\u2060\u2063":
            continue
        role = "gde" if ts[0].text[0] == "\u2060" else "cont"
        ts[0].text = ts[0].text[1:]
        ppr = p._p.get_or_add_pPr()
        for old in ppr.findall(qn("w:ind")):
            ppr.remove(old)
        ind = OxmlElement("w:ind")
        ind.set(qn("w:left"), "0")
        ind.set(qn("w:firstLine"), "0")
        ppr.append(ind)
        tabs = OxmlElement("w:tabs")
        tab = OxmlElement("w:tab")
        tab.set(qn("w:val"), "left")
        tab.set(qn("w:pos"), w)
        tabs.append(tab)
        ppr.insert(0, tabs) if ppr.find(qn("w:pStyle")) is None else ppr.find(qn("w:pStyle")).addnext(tabs)
        if role == "gde":
            t0 = ts[0]
            m = re.match(r"^\s*где\s+", t0.text or "")
            if m:
                rest = t0.text[m.end():]
                t0.text = "где"
                run = t0.getparent()
                tab_el = OxmlElement("w:tab")
                t0.addnext(tab_el)
                if rest:
                    t2 = OxmlElement("w:t")
                    t2.set("{http://www.w3.org/XML/1998/namespace}space", "preserve")
                    t2.text = rest
                    tab_el.addnext(t2)
        else:
            r = OxmlElement("w:r")
            r.append(OxmlElement("w:tab"))
            first = p._p.find(qn("w:r"))
            if first is None:
                first = next(iter(p._p.iterchildren(qn("m:oMath"))), None)
            if first is not None:
                first.addprevious(r)
            else:
                p._p.append(r)
            if ts[0].text is not None:
                ts[0].text = ts[0].text.lstrip()
        n += 1
    report["counts"]["explications"] = n


def _merge_ppr(p_el, tag: str, **attrs) -> None:
    """Дописать атрибуты в элемент свойств абзаца (не теряя прочих)."""
    ppr = p_el.find(qn("w:pPr"))
    if ppr is None:
        ppr = OxmlElement("w:pPr")
        p_el.insert(0, ppr)
    e = ppr.find(qn(tag))
    if e is None:
        e = OxmlElement(tag)
        ppr.append(e)
    for k, v in attrs.items():
        if v is None:
            e.attrib.pop(qn(k), None)
        else:
            e.set(qn(k), v)


def _style_spacing(doc, p_el, attr: str) -> int:
    """Интервал перед/после абзаца, twips: явный или из стиля абзаца (по цепочке basedOn)."""
    ppr = p_el.find(qn("w:pPr"))
    sp = ppr.find(qn("w:spacing")) if ppr is not None else None
    if sp is not None and sp.get(qn(attr)) is not None:
        return int(sp.get(qn(attr)))
    sid = style_name(p_el) or "Normal"
    styles = doc.styles.element
    seen = set()
    while sid and sid not in seen:
        seen.add(sid)
        st = next((x for x in styles.findall(qn("w:style")) if x.get(qn("w:styleId")) == sid), None)
        if st is None:
            break
        sppr = st.find(qn("w:pPr"))
        ssp = sppr.find(qn("w:spacing")) if sppr is not None else None
        if ssp is not None and ssp.get(qn(attr)) is not None:
            return int(ssp.get(qn(attr)))
        b = st.find(qn("w:basedOn"))
        sid = b.get(qn("w:val")) if b is not None else None
    return 0


def _set_run_props(r_el, st: dict) -> None:
    rpr = r_el.find(qn("w:rPr"))
    if rpr is None:
        rpr = OxmlElement("w:rPr")
        r_el.insert(0, rpr)
    def put(tag, val):
        for old in rpr.findall(qn(tag)):
            rpr.remove(old)
        e = OxmlElement(tag)
        if val is not None:
            e.set(qn("w:val"), val)
        rpr.append(e)
    if "bold" in st:
        put("w:b", None if st["bold"] else "0")
        put("w:bCs", None if st["bold"] else "0")
    if "italic" in st:
        put("w:i", None if st["italic"] else "0")
        put("w:iCs", None if st["italic"] else "0")
    if "size" in st:
        put("w:sz", str(int(round(st["size"] * 2))))
        put("w:szCs", str(int(round(st["size"] * 2))))


def apply_manual_styles(doc, plan, report) -> None:
    """Ручное оформление блоков ({style …}): параметры — абзацам между метками LDEFMTBEGINn/ENDn."""
    styles = plan.get("manual_styles") or []
    body = doc.element.body
    n_done = 0
    begin_re = re.compile(r"^LDEFMTBEGIN(\d+)$")
    for el_ in list(body):
        if el_.tag != qn("w:p"):
            continue
        m = begin_re.match(para_text(el_).strip())
        if not m:
            continue
        idx = int(m.group(1))
        span, cur = [], el_.getnext()
        while cur is not None and not (cur.tag == qn("w:p") and para_text(cur).strip() == f"LDEFMTEND{idx}"):
            span.append(cur)
            cur = cur.getnext()
        end = cur
        body.remove(el_)
        if end is not None:
            body.remove(end)
        else:
            report["warnings"].append(f"ручное оформление {idx}: нет конечной метки")
        if idx >= len(styles):
            continue
        st = styles[idx]
        paras = []
        for e in span:
            if e.tag == qn("w:p"):
                paras.append(e)
            elif e.tag == qn("w:tbl"):
                paras += list(e.iter(qn("w:p")))
        top = [e for e in span if e.tag == qn("w:p")]
        if not paras:
            continue
        first, last = (top[0] if top else paras[0]), (top[-1] if top else paras[-1])
        for p in (top if st.get("kind") != "table" else paras):
            if "align" in st and st.get("kind") != "table":
                _merge_ppr(p, "w:jc", **{"w:val": {"justify": "both"}.get(st["align"], st["align"])})
            ind = {}
            if "indent" in st:
                tw = int(round(st["indent"] * 567))
                ind.update({"w:firstLine": str(tw), "w:hanging": None} if tw >= 0 else {"w:hanging": str(-tw), "w:firstLine": None})
            elif st.get("align") in ("center", "right"):
                ind.update({"w:firstLine": "0", "w:hanging": None})
            if "left" in st:
                ind["w:left"] = str(int(round(st["left"] * 567)))
            if "right" in st:
                ind["w:right"] = str(int(round(st["right"] * 567)))
            if ind:
                _merge_ppr(p, "w:ind", **ind)
            if "line" in st:
                _merge_ppr(p, "w:spacing", **{"w:line": str(int(round(st["line"] * 240))), "w:lineRule": "auto"})
            if st.get("keep"):
                set_ppr_attr(p, "w:keepNext")
        if st.get("before"):
            v = max(0, _style_spacing(doc, first, "w:before") + int(round(st["before"] * 20)))
            _merge_ppr(first, "w:spacing", **{"w:before": str(v)})
        if st.get("after"):
            v = max(0, _style_spacing(doc, last, "w:after") + int(round(st["after"] * 20)))
            _merge_ppr(last, "w:spacing", **{"w:after": str(v)})
        if st.get("newpage"):
            set_ppr_attr(first, "w:pageBreakBefore")
        if any(k in st for k in ("size", "bold", "italic")):
            for p in paras:
                for r in p.iter(qn("w:r")):
                    _set_run_props(r, st)
                if "size" in st and p.find(".//" + qn("m:oMath")) is not None:
                    # кегль формулы: LibreOffice берёт его из знака абзаца, Word — из прогонов m:r
                    ppr = p.find(qn("w:pPr"))
                    if ppr is None:
                        ppr = OxmlElement("w:pPr")
                        p.insert(0, ppr)
                    prpr = ppr.find(qn("w:rPr"))
                    if prpr is None:
                        prpr = OxmlElement("w:rPr")
                        ppr.append(prpr)
                    for t in ("w:sz", "w:szCs"):
                        for old in prpr.findall(qn(t)):
                            prpr.remove(old)
                        e = OxmlElement(t)
                        e.set(qn("w:val"), str(int(round(st["size"] * 2))))
                        prpr.append(e)
                if "size" in st:
                    for r in p.iter(qn("m:r")):
                        rpr = r.find(qn("w:rPr"))
                        if rpr is None:
                            rpr = OxmlElement("w:rPr")
                            mrpr = r.find(qn("m:rPr"))
                            (mrpr.addnext(rpr) if mrpr is not None else r.insert(0, rpr))
                        for t in ("w:sz", "w:szCs"):
                            for old in rpr.findall(qn(t)):
                                rpr.remove(old)
                            e = OxmlElement(t)
                            e.set(qn("w:val"), str(int(round(st["size"] * 2))))
                            rpr.append(e)
        n_done += 1
    report["counts"]["manual_styles"] = n_done
    if n_done:
        report["steps"].append(f"ручное оформление: {n_done} элементов")


# ------------------------------------------- список источников «номер ⇥ текст» --
def bibliography_tab_layout(doc, plan, report) -> None:
    """Образец сборника: номер у левого поля, после него табуляция до 1,25 см, перенос строк — от поля."""
    head = _norm(plan.get("bibliography_heading", ""))
    n = int(plan.get("bibliography_count", 0) or 0)
    paras = doc.paragraphs
    idx = next((i for i, p in enumerate(paras) if style_name(p._p) in ("StructuralHeading", "Heading1")
                and _norm(para_text(p)) == head), None)
    if idx is None or not n:
        return
    done = 0
    for p in paras[idx + 1: idx + 1 + n]:
        ts = list(p._p.iter(qn("w:t")))
        if not ts:
            continue
        m = re.match(r"^(\d+\.?)\s+", ts[0].text or "")
        if not m:
            continue
        rest = ts[0].text[m.end():]
        ts[0].text = m.group(1)
        tab = OxmlElement("w:tab")
        ts[0].addnext(tab)
        if rest:
            t2 = OxmlElement("w:t")
            t2.set(qn("xml:space"), "preserve")
            t2.text = rest
            tab.addnext(t2)
        ppr = p._p.get_or_add_pPr()
        for old in ppr.findall(qn("w:tabs")):
            ppr.remove(old)
        tabs = OxmlElement("w:tabs")
        tb = OxmlElement("w:tab")
        tb.set(qn("w:val"), "left")
        tb.set(qn("w:pos"), str(int(Cm(1.25).twips)))
        tabs.append(tb)
        st = ppr.find(qn("w:pStyle"))
        (st.addnext(tabs) if st is not None else ppr.insert(0, tabs))
        _merge_ppr(p._p, "w:ind", **{"w:left": "0", "w:firstLine": "0", "w:hanging": None})
        done += 1
    report["counts"]["bibliography_tab"] = done


# ---------------------------------------- формулы в тексте → шрифт и формат Word --
class _NotSimple(Exception):
    pass


_PROPS = {"sSubPr", "sSupPr", "sSubSupPr", "dPr", "funcPr", "ctrlPr", "rPr", "oMathParaPr"}
_REL = set("=<>≤≥≈≠≡∼→∈")
_BIN = set("+−±×·")


def _omml_runs(el, vert, out):
    """OMML → [(текст, курсив, vert)]; только «простые» выражения: буквы, индексы, скобки, функции."""
    tag = el.tag.split("}")[1]
    ns = el.tag.split("}")[0][1:]
    if tag in _PROPS:
        return
    if tag == "r":
        rpr = el.find(qn("m:rPr"))
        sty = None
        if rpr is not None:
            s = rpr.find(qn("m:sty"))
            sty = s.get(qn("m:val")) if s is not None else None
            if rpr.find(qn("m:nor")) is not None:
                sty = "p"
        txt = "".join(x.text or "" for x in el.iter(qn("m:t")))
        txt = txt.replace("\u22c5", "·").replace("\u2009", " ")
        fn = sty == "p" and re.fullmatch(r"[A-Za-z]{2,}", txt)     # sin, exp, max — имя функции прямым
        for ch in txt:
            if sty == "p":
                it = False
            elif sty in ("i", "bi"):
                it = True
            else:
                it = bool(re.match(r"[A-Za-z\u03b1-\u03c9]", ch))
            out.append([ch, it, vert])
        if fn:
            out.append(["\x00", False, vert])          # пробел после имени функции, если дальше аргумент
        return
    if tag in ("sSub", "sSup", "sSubSup"):
        if vert:
            raise _NotSimple(tag)          # индекс у индекса шрифтом Word не набрать
        for ch in el:
            ct = ch.tag.split("}")[1]
            if ct == "e":
                _omml_runs(ch, vert, out)
            elif ct == "sub":
                _omml_runs(ch, "subscript", out)
            elif ct == "sup":
                _omml_runs(ch, "superscript", out)
        return
    if tag == "d":
        dpr = el.find(qn("m:dPr"))

        def chr_(name, default):
            e = dpr.find(qn("m:" + name)) if dpr is not None else None
            return e.get(qn("m:val"), "") if e is not None else default
        beg, end, sep = chr_("begChr", "("), chr_("endChr", ")"), chr_("sepChr", "|")
        if beg:
            out.append([beg, False, vert])
        es = [c for c in el if c.tag == qn("m:e")]
        for i, e in enumerate(es):
            if i:
                out.append([sep, False, vert])
            _omml_runs(e, vert, out)
        if end:
            out.append([end, False, vert])
        return
    if tag == "func":
        for ch in el:
            ct = ch.tag.split("}")[1]
            if ct == "fName":
                for c in ch:
                    _omml_runs(c, vert, out)
                out.append([" ", False, vert])
            elif ct == "e":
                _omml_runs(ch, vert, out)
        return
    if tag in ("e", "sub", "sup", "fName", "oMath"):
        for ch in el:
            _omml_runs(ch, vert, out)
        return
    if ns.endswith("wordprocessingml/2006/main") and tag in ("rPr", "bookmarkStart", "bookmarkEnd"):
        return
    raise _NotSimple(tag)


def _space_ops(chars):
    """Пробелы вокруг знаков отношений и бинарных операций (в формуле их ставит Word сам), после запятой."""
    out = []
    for i, c in enumerate(chars):
        ch = c[0]
        prev = next((x[0] for x in reversed(out) if x[0] != " "), "")
        nxt = chars[i + 1][0] if i + 1 < len(chars) else ""
        if ch == "\x00":
            if nxt.isalnum() and out and out[-1][0] != " ":
                out.append([" ", False, c[2]])
            continue
        if (ch in _REL or (ch in _BIN and prev and prev not in "([{" and prev not in _REL | _BIN)) and not c[2]:
            if out and out[-1][0] != " ":
                out.append([" ", False, c[2]])
            out.append(c)
            out.append([" ", False, c[2]])
            continue
        if ch == " " and out and out[-1][0] == " ":
            continue
        out.append(c)
        if ch == "," and not (prev.isdigit() and nxt.isdigit()) and nxt and nxt != " ":
            out.append([" ", False, c[2]])
    while out and out[-1][0] == " ":
        out.pop()
    return out


def inline_math_to_text(doc, report) -> None:
    """Правила сборника: короткие выражения в тексте — шрифтами и форматированием Word (курсив, индексы),
    не объектом-формулой. Сложные (дроби, корни, суммы) остаются объектами Word — их перечисляет отчёт."""
    body = doc.element.body
    done, kept = 0, []
    for om in list(body.iter(qn("m:oMath"))):
        if om.getparent() is None or om.getparent().tag == qn("m:oMathPara"):
            continue
        chars = []
        try:
            _omml_runs(om, None, chars)
        except _NotSimple:
            kept.append("".join(x.text or "" for x in om.iter(qn("m:t")))[:40])
            continue
        chars = _space_ops(chars)
        runs = []
        for ch, it, vert in chars:
            if runs and runs[-1][1] == it and runs[-1][2] == vert:
                runs[-1][0] += ch
            else:
                runs.append([ch, it, vert])
        new = []
        for txt, it, vert in runs:
            r = OxmlElement("w:r")
            rpr = OxmlElement("w:rPr")
            if it:
                rpr.append(OxmlElement("w:i"))
                rpr.append(OxmlElement("w:iCs"))
            if vert:
                va = OxmlElement("w:vertAlign")
                va.set(qn("w:val"), vert)
                rpr.append(va)
            if len(rpr):
                r.append(rpr)
            te = OxmlElement("w:t")
            te.set(qn("xml:space"), "preserve")
            te.text = txt
            r.append(te)
            new.append(r)
        for r in new:
            om.addprevious(r)
        om.getparent().remove(om)
        done += 1
    report["counts"]["inline_math_as_text"] = done
    report["counts"]["inline_math_kept"] = len(kept)
    if kept:
        report["warnings"].append(f"формулы в тексте, оставленные объектами Word ({len(kept)}): "
                                  + "; ".join(kept[:5]) + " — по правилам их набирают в MathType")


# порядок дочерних элементов w:pPr по схеме OOXML (CT_PPrBase): Word строже LibreOffice к порядку
_PPR_ORDER = ["pStyle", "keepNext", "keepLines", "pageBreakBefore", "framePr", "widowControl", "numPr",
              "suppressLineNumbers", "pBdr", "shd", "tabs", "suppressAutoHyphens", "kinsoku", "wordWrap",
              "overflowPunct", "topLinePunct", "autoSpaceDE", "autoSpaceDN", "bidi", "adjustRightInd",
              "snapToGrid", "spacing", "ind", "contextualSpacing", "mirrorIndents", "suppressOverlap", "jc",
              "textDirection", "textAlignment", "textboxTightWrap", "outlineLvl", "divId", "cnfStyle", "rPr",
              "sectPr", "pPrChange"]


def sort_ppr(doc) -> None:
    """Привести порядок свойств абзацев к схеме (правки постобработки дописывают их в конец)."""
    rank = {qn("w:" + n): i for i, n in enumerate(_PPR_ORDER)}
    for ppr in doc.element.body.iter(qn("w:pPr")):
        kids = list(ppr)
        if len(kids) < 2:
            continue
        srt = sorted(kids, key=lambda e: rank.get(e.tag, len(rank)))
        if srt != kids:
            for e in kids:
                ppr.remove(e)
            for e in srt:
                ppr.append(e)


def gost_bullets(doc, report) -> None:
    """Маркированные перечисления — тире (ГОСТ 7.32 п. 6.4.6), а не «•» шаблона pandoc."""
    try:
        numbering = doc.part.numbering_part.element
    except (NotImplementedError, AttributeError, KeyError):
        return
    n = 0
    for lvl in numbering.iter(qn("w:lvl")):
        fmt = lvl.find(qn("w:numFmt"))
        if fmt is None or fmt.get(qn("w:val")) != "bullet":
            continue
        txt = lvl.find(qn("w:lvlText"))
        if txt is not None:
            txt.set(qn("w:val"), "\u2013")
            n += 1
        rpr = lvl.find(qn("w:rPr"))
        if rpr is not None:
            for rf in rpr.findall(qn("w:rFonts")):
                rpr.remove(rf)
            rf = OxmlElement("w:rFonts")
            for a in ("w:ascii", "w:hAnsi", "w:cs"):
                rf.set(qn(a), FONT)
            rpr.insert(0, rf)
    report["counts"]["bullet_levels"] = n


def process(docx_path: Path, plan_path: Path, out_path: Path,
            toc_pages_path: Path | None, report_path: Path | None,
            math_mode: str = "omml") -> dict:
    plan = json.loads(plan_path.read_text(encoding="utf-8"))
    global BLOCK_TW, BLOCK_TW_AFTER, TEXT_WIDTH_TWIPS
    if plan.get("page"):
        ml, mr = plan["page"]["margins_mm"][:2]
        TEXT_WIDTH_TWIPS = int(round((210 - ml - mr) * 1440 / 25.4))
    # формула стоит «как следующая строка»: поправки подобраны замером по рендеру
    # LibreOffice; режим line добавляет ещё одну строку (420 twips = 21 pt)
    extra = 0 if plan.get("block_spacing", "line") == "none" else 420
    BLOCK_TW = str(40 + extra)
    BLOCK_TW_AFTER = str(184 + extra)
    toc_pages = None
    if toc_pages_path and toc_pages_path.exists():
        raw = json.loads(toc_pages_path.read_text(encoding="utf-8"))
        if isinstance(raw, list):
            toc_pages = {e["text"]: e["page"] for e in raw}
        elif isinstance(raw, dict) and "map" in raw:
            toc_pages = raw["map"]
        else:
            toc_pages = raw
    report = {"steps": [], "warnings": list(plan.get("warnings", [])), "counts": {}}
    doc = Document(str(docx_path))

    format_titlepage(doc.paragraphs, plan, report)
    report["steps"].append("титульный лист")

    # Якорь для СОДЕРЖАНИЯ: первый заголовок документа (после титула)
    paras0 = doc.paragraphs
    anchor = None
    for p in paras0:
        if style_name(p._p).startswith("Heading"):
            anchor = p._p
            break
    if anchor is None:
        n_tp = len(plan.get("titlepage", []))
        if n_tp and len(paras0) > n_tp:
            anchor = paras0[n_tp]._p
        else:
            report["warnings"].append("не найден якорь для вставки СОДЕРЖАНИЯ")

    gost_bullets(doc, report)
    fix_explications(doc, report)
    fix_headings(doc, plan, report)
    report["steps"].append("заголовки/структурные элементы")
    fix_figures(doc, report)
    report["steps"].append("рисунки/подписи (keepNext)")
    unwrap_figure_tables(doc, report)
    fix_tables(doc, report, plan)
    title_signatures(doc, plan)
    report["steps"].append("таблицы (tblHeader, границы, формат)")
    if plan.get("inline_math") == "text":
        # до нумерации выключных формул: пока они в m:oMathPara, их не спутать с формулами в тексте
        inline_math_to_text(doc, report)
        report["steps"].append("формулы в тексте — шрифтом и форматом Word")
    if math_mode == "svg":
        fix_svg_equations(doc, plan, report)
    else:
        fix_equations(doc, plan, report)
    report["steps"].append("нумерация формул")
    # листинги: keepLines на уровне абзаца (страховка от разрыва)
    for p in doc.paragraphs:
        if style_name(p._p) in ("SourceCode", "Source Code"):
            set_ppr_attr(p._p, "w:keepLines")
            # знаки листинга — шрифтом абзаца (Courier New): стиль знаков pandoc «Verbatim Char» задаёт
            # Consolas, которого нет в LibreOffice/Linux — подставлялся пропорциональный шрифт
            for rs in p._p.iter(qn("w:rStyle")):
                if rs.get(qn("w:val")) == "VerbatimChar":
                    rs.getparent().remove(rs)

    relocate_bibliography(doc, plan, report)
    report["steps"].append("перенос списка источников перед приложениями")
    if plan.get("bibliography_layout") == "tab":
        bibliography_tab_layout(doc, plan, report)
        report["steps"].append("список источников: номер у поля, текст после табуляции")

    # ручное оформление — последним: перекрывает автоматическое
    apply_manual_styles(doc, plan, report)

    # СОДЕРЖАНИЕ вставляем после всех правок — перед первым заголовком
    if anchor is not None:
        for e in build_toc_elements(plan, toc_pages, report):
            anchor.addprevious(e)
        report["steps"].append(
            f"СОДЕРЖАНИЕ: {report['counts'].get('toc_entries', 0)} пунктов")
    svg_fallback(docx_path, report)

    set_hyphenation(doc, plan.get("hyphenation", True), report)
    sort_ppr(doc)

    # свойства документа
    cp = doc.core_properties
    cp.title = plan.get("metadata", {}).get("title", "Отчёт")
    cp.author = plan.get("metadata", {}).get("author", "")
    cp.comments = "Сгенерировано LDE (pandoc + постобработка)"

    out_path.parent.mkdir(parents=True, exist_ok=True)
    doc.save(str(out_path))
    if add_svg_png_fallbacks is not None:
        emb = add_svg_png_fallbacks(out_path)
        if emb.get("svg_parts"):
            report["steps"].append(
                f"SVG->PNG ({emb.get('mode')}): {emb.get('fallbacks_added')}/"
                f"{emb.get('svg_parts')}")
            report["png_fallbacks"] = emb
            for e in emb.get("errors", []):
                report["warnings"].append(f"SVG fallback: {e}")
    report["steps"].append(f"сохранено: {out_path}")

    if report_path:
        report_path.parent.mkdir(parents=True, exist_ok=True)
        report_path.write_text(json.dumps(report, ensure_ascii=False, indent=2),
                               encoding="utf-8")
    return report


def main() -> int:
    ap = argparse.ArgumentParser(description="Postprocess pandoc DOCX for GOST report")
    ap.add_argument("--docx", required=True)
    ap.add_argument("--plan", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--toc-pages", default=None)
    ap.add_argument("--report", default=None)
    ap.add_argument("--math", default="omml", help="omml|svg (влияет на нумерацию картинок-формул)")
    args = ap.parse_args()
    report = process(Path(args.docx), Path(args.plan), Path(args.out),
                     Path(args.toc_pages) if args.toc_pages else None,
                     Path(args.report) if args.report else None,
                     math_mode=args.math)
    n_warn = len(report.get("warnings", []))
    print(f"postprocess: {args.out} (предупреждений: {n_warn})")
    for w in report.get("warnings", [])[:10]:
        print(f"  - {w}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
