"""Шаблон тезисов форума «Математические методы и модели…» (профиль fmath-2026): `lde init --template fmath`
собирает PDF и DOCX, и оба соответствуют правилам информационного письма (Р41).

    toolchain/venv/bin/python tests/test_template_fmath.py

Проверяется по факту, измерением готовых файлов (pymupdf, python-docx): A4; поля 2 см; Times New Roman
12 pt; шаг строк «полуторного» интервала Word (1,5 × 1,15 × 12 = 20,7 pt); отступ 1,25 см; все страницы
пронумерованы (и первая); объём 4–6 страниц — в PDF и в DOCX (рендер LibreOffice); шапка (УДК, авторы,
НАЗВАНИЕ, аннотация, ключевые слова на двух языках), «Библиографический список» в порядке цитирования;
формулы в тексте DOCX — шрифтом Word (не объектами), выключные — объектами с номером.
"""
import collections
import json
import re
import statistics
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

import pymupdf

REPO = Path(__file__).resolve().parents[1]
LDE = str(REPO / "bin" / "lde")
MM = 72 / 25.4                      # пунктов в миллиметре
A4 = (210 * MM, 297 * MM)
MARGIN = 20 * MM                    # «Все поля – 2 см»
INDENT = 12.5 * MM                  # отступ 1,25 см
PITCH = 1.5 * 1.15 * 12             # «междустрочный интервал – полуторный» (как в Word), пт
TOL = 1.5                           # допуск измерения, пт (~0,5 мм)
ok = True


def run(*a, cwd=None):
    return subprocess.run([LDE, *a], cwd=cwd, capture_output=True, text=True, timeout=900)


def step(name, cond, detail=""):
    global ok
    print(("PASS " if cond else "FAIL ") + name + (f" — {detail}" if detail and not cond else ""))
    ok = ok and bool(cond)


def measure(pdf: Path) -> dict:
    """Геометрия по тексту: поля — по началам/концам полных строк, кегль и шрифт — по большинству знаков."""
    d = pymupdf.open(str(pdf))
    sizes, fonts = collections.Counter(), collections.Counter()
    x0s, x1s, y0s, y1s, pitches, pnums, indents = [], [], [], [], [], [], []
    for i, pg in enumerate(d):
        lines = []
        for b in pg.get_text("dict")["blocks"]:
            for ln in b.get("lines", []):
                sp = [s for s in ln["spans"] if s["text"].strip()]
                if sp:
                    lines.append((ln, sp))
        last = max(lines, key=lambda x: x[0]["bbox"][3])           # номер страницы — ниже всего
        pnums.append((last[1][0]["text"].strip(), (last[0]["bbox"][0] + last[0]["bbox"][2]) / 2))
        body = [x for x in lines if x is not last]
        for ln, sp in body:
            for s in sp:
                sizes[round(s["size"], 1)] += len(s["text"])
                fonts[s["font"]] += len(s["text"])
            x0s.append(round(ln["bbox"][0], 1))
            x1s.append(round(ln["bbox"][2], 1))
            y0s.append(ln["bbox"][1])
            y1s.append(ln["bbox"][3])
        base = sorted(sp[0]["origin"][1] for ln, sp in body if abs(sp[0]["size"] - 12) < 0.2)
        pitches += [b2 - b1 for b1, b2 in zip(base, base[1:]) if 15 < b2 - b1 < 25]
    # левое поле — самое частое начало строки (продолжения абзацев), отступ — второе по частоте
    starts = collections.Counter(x0s).most_common()
    left = starts[0][0]
    indents = [x for x, _ in starts[1:] if 30 < x - left < 40]
    w, h = d[0].rect.width, d[0].rect.height
    return {"pages": d.page_count, "w": w, "h": h, "size": sizes.most_common(1)[0][0],
            "font": fonts.most_common(1)[0][0], "left": left, "right": w - statistics.median(sorted(x1s)[-len(x1s) // 3:]),
            "top": min(y0s), "bottom": h - max(y1s), "pitch": statistics.median(pitches),
            "indent": (indents[0] - left) if indents else None, "pnums": pnums,
            "text": "\n".join(p.get_text() for p in d), "first": d[0].get_text()}


def check_geometry(kind: str, m: dict):
    print(f"  {kind}: {m['pages']} стр., {m['w']:.2f}×{m['h']:.2f} пт, {m['font']} {m['size']} пт, "
          f"поля по тексту: левое {m['left'] / MM:.2f} мм, правое {m['right'] / MM:.2f} мм, "
          f"верх {m['top'] / MM:.2f} мм, низ {m['bottom'] / MM:.2f} мм; шаг строк {m['pitch']:.2f} пт; "
          f"отступ {m['indent'] / MM if m['indent'] else 0:.2f} мм")
    step(f"{kind}: A4", abs(m["w"] - A4[0]) < 1 and abs(m["h"] - A4[1]) < 1, (m["w"], m["h"]))
    step(f"{kind}: 4–6 страниц", 4 <= m["pages"] <= 6, m["pages"])
    step(f"{kind}: Times New Roman 12 pt", "TimesNewRoman" in m["font"] and abs(m["size"] - 12) <= 0.1,
         (m["font"], m["size"]))
    step(f"{kind}: левое поле 20 мм", abs(m["left"] - MARGIN) <= TOL, m["left"] / MM)
    # правый край строк по ширине: глиф может выступать за поле на ширину боковой линии знака
    step(f"{kind}: правое поле 20 мм", -TOL <= MARGIN - m["right"] <= 3.5, m["right"] / MM)
    # верхнее: первая строка начинается не выше поля (над строкой — интерлиньяж, до 1 строки)
    step(f"{kind}: верхнее поле 20 мм", MARGIN - TOL <= m["top"] <= MARGIN + 12, m["top"] / MM)
    # нижнее: текст не заходит в поле больше выносного элемента строки
    step(f"{kind}: нижнее поле 20 мм", m["bottom"] >= MARGIN - 4, m["bottom"] / MM)
    step(f"{kind}: интервал полуторный ({PITCH:.1f} пт)", abs(m["pitch"] - PITCH) <= 0.3, m["pitch"])
    step(f"{kind}: абзацный отступ 1,25 см", m["indent"] is not None and abs(m["indent"] - INDENT) <= TOL, m["indent"])
    nums = [n for n, _ in m["pnums"]]
    step(f"{kind}: все страницы пронумерованы (и первая), номер по центру",
         nums == [str(i + 1) for i in range(m["pages"])] and all(abs(x - m["w"] / 2) < 8 for _, x in m["pnums"]),
         m["pnums"])


with tempfile.TemporaryDirectory(prefix="lde-fmath-") as td:
    p = Path(td) / "abstract"
    r = run("init", str(p), "--template", "fmath")
    pdf = p / "out" / "Иванов_АБ_тезисы.pdf"
    step("init --template fmath: проект создан, расчёт выполнен, PDF собран", r.returncode == 0 and pdf.exists(),
         r.stdout + r.stderr)
    toml = (p / "lde.toml").read_text(encoding="utf-8")
    step("профиль fmath-2026 в lde.toml", 'profile = "fmath-2026"' in toml)
    r = run("check", "-C", str(p))
    step("check на чистом шаблоне: замечаний нет", "Замечаний нет" in r.stdout, r.stdout)

    m = measure(pdf)
    check_geometry("PDF", m)
    first = m["first"]
    order = ["УДК 519.633", "А.Б. Иванов*", "Научный руководитель", "*Санкт-Петербургский",
             "СРАВНЕНИЕ ЯВНОЙ И НЕЯВНОЙ", "Рассмотрено", "Ключевые слова:", "A.B. Ivanov*", "Scientific supervisor",
             "*Saint-Petersburg", "COMPARISON OF EXPLICIT", "The numerical solution"]
    pos = [first.find(s) for s in order]
    step("шапка: УДК → авторы → руководитель → организация → НАЗВАНИЕ → аннотация → ключевые слова → то же на "
         "английском", all(x >= 0 for x in pos) and pos == sorted(pos), list(zip(order, pos)))
    step("нет титульного листа и СОДЕРЖАНИЯ: текст на первой странице, оглавления нет",
         "Содержание" not in m["text"] and "СОДЕРЖАНИЕ" not in m["text"])
    d = pymupdf.open(str(pdf))
    spans = [s for b in d[0].get_text("dict")["blocks"] for ln in b.get("lines", []) for s in ln["spans"]]
    tl = [s for s in spans if s["text"].startswith("СРАВНЕНИЕ") or s["text"].strip() == "ТЕПЛОПРОВОДНОСТИ"]
    step("название — прописными, полужирным, по центру (обе строки)", len(tl) == 2
         and all("Bold" in s["font"] and abs((s["bbox"][0] + s["bbox"][2]) / 2 - A4[0] / 2) < 3 for s in tl),
         [(s["text"], s["font"], s["bbox"]) for s in tl])
    kw = next(s for s in spans if s["text"].startswith("Ключевые"))
    step("«Ключевые слова» — полужирным", "Bold" in kw["font"], kw["font"])
    aff = next(s for s in spans if "Санкт-Петербургский" in s["text"])
    step("организация — курсивом", "Italic" in aff["font"], aff["font"])
    step("в конце «Библиографический список» (не «Список литературы»)",
         "Библиографический список" in m["text"] and "Список литературы" not in m["text"])
    bib = m["text"][m["text"].find("Библиографический список"):]
    order = ["Самарский А.А.", "Crank J., Nicolson P.", "Калиткин Н.Н."]
    pos = [bib.find(s) for s in order]
    step("источники — в порядке цитирования, «Фамилия И.О.»", all(x >= 0 for x in pos) and pos == sorted(pos), pos)
    step("номера формул справа в скобках, рисунок и таблица с подписями",
         all(f"({i})" in m["text"] for i in range(1, 6)) and "Рисунок 1 —" in m["text"] and "Таблица 1 —" in m["text"])

    r = run("docx", "-C", str(p))
    docx = p / "out" / "Иванов_АБ_тезисы.docx"
    step("DOCX собран, проверка без ошибок", r.returncode == 0 and docx.exists() and "0 ошибок" in r.stdout, r.stdout + r.stderr)
    from docx import Document
    from docx.oxml.ns import qn
    doc = Document(str(docx))
    sect = doc.element.body.find(qn("w:sectPr"))
    mar = sect.find(qn("w:pgMar"))
    tw = {k: int(mar.get(qn("w:" + k))) for k in ("left", "right", "top", "bottom")}
    print(f"  DOCX: поля {', '.join(f'{k} {v / 56.6929:.2f} мм' for k, v in tw.items())}")
    step("DOCX: все поля 20 мм", all(abs(v - 1134) <= 2 for v in tw.values()), tw)
    pgsz = sect.find(qn("w:pgSz"))
    step("DOCX: A4", (int(pgsz.get(qn("w:w"))), int(pgsz.get(qn("w:h")))) == (11906, 16838))
    step("DOCX: номер и на первой странице (нет titlePg)", sect.find(qn("w:titlePg")) is None)
    normal = doc.styles["Normal"].element
    rpr, ppr = normal.find(qn("w:rPr")), normal.find(qn("w:pPr"))
    font = rpr.find(qn("w:rFonts")).get(qn("w:ascii"))
    sz = int(rpr.find(qn("w:sz")).get(qn("w:val")))
    sp = ppr.find(qn("w:spacing"))
    ind = ppr.find(qn("w:ind"))
    jc = ppr.find(qn("w:jc")).get(qn("w:val"))
    step("DOCX: стиль Normal — Times New Roman 12 pt, интервал 1,5, отступ 1,25 см, по ширине",
         font == "Times New Roman" and sz == 24 and int(sp.get(qn("w:line"))) == 360
         and abs(int(ind.get(qn("w:firstLine"))) - 709) <= 1 and jc == "both", (font, sz, sp.attrib, ind.attrib, jc))
    xml = zipfile.ZipFile(docx).read("word/document.xml").decode("utf-8")
    n_math = xml.count("<m:oMath>") + xml.count("<m:oMath ")
    step("DOCX: в тексте нет объектов-формул — только 5 выключных формул (п. 12: короткие — средствами Word)",
         n_math == 5, n_math)
    step("DOCX: «u(0, t) = u(1, t) = 0» набрано текстом, u — курсивом",
         "u(0, t) = u(1, t) = 0" in "".join(pp.text for pp in doc.paragraphs)
         and any(r.text == "u" and r.italic for pp in doc.paragraphs for r in pp.runs))
    dpdf = p / "out" / "Иванов_АБ_тезисы.docx.pdf"
    step("DOCX отрендерен LibreOffice", dpdf.exists())
    if dpdf.exists():
        md = measure(dpdf)
        check_geometry("DOCX (LibreOffice)", md)
        step("DOCX: столько же страниц, что и PDF", md["pages"] == m["pages"], (md["pages"], m["pages"]))
        step("DOCX: шапка и «Библиографический список» на месте",
             md["first"].find("УДК 519.633") >= 0 and "Библиографический список" in md["text"])
    rep = json.loads((p / "out" / "Иванов_АБ_тезисы.docx.report.json").read_text(encoding="utf-8"))
    step("QA DOCX: 0 ошибок", rep["qa"]["errors"] == 0, rep["qa"])

    # профиль ловит нарушения правил
    t = toml.replace('topic = "Сравнение явной и неявной разностных схем для уравнения теплопроводности"',
                     'topic = "Сравнение схем."').replace('keywords_en = "', 'keywords_en_old = "')
    (p / "lde.toml").write_text(t, encoding="utf-8")
    r = run("check", "--json", "-C", str(p))
    rules = {i["rule"] for i in json.loads(r.stdout)["issues"]}
    step("check: точка в конце названия и пустые ключевые слова (англ.) — замечания",
         {"abstract-title-dot", "abstract-field"} <= rules, rules)
    (p / "lde.toml").write_text(toml, encoding="utf-8")

    # объём: 7 страниц — сдавать нельзя
    f = p / "text" / "01-tezisy.md"
    src = f.read_text(encoding="utf-8")
    long = src.split("\n\n")[0]
    f.write_text(src + ("\n\n" + long) * 25 + "\n", encoding="utf-8")
    r = run("submit", "-C", str(p))
    sub = json.loads((p / "out" / "submit.json").read_text(encoding="utf-8"))
    step("submit: больше 6 страниц — «нельзя сдавать» с объяснением",
         not sub["ok"] and any("объём" in b and "4–6" in b for b in sub["blockers"]), sub["blockers"])

print("ИТОГ:", "все проверки пройдены" if ok else "есть провалы")
sys.exit(0 if ok else 1)
