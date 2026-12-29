"""Таблицы и подрисунки в PDF и DOCX (обращения агентов 03.11 и 11.11.2026).

    toolchain/venv/bin/python tests/test_tables_figures.py

- ширины столбцов — по выведенному тексту, столбец не уже самого длинного слова/числа; явно — widths=;
  те же ширины в DOCX (сетка, фиксированная раскладка);
- ::: figure cols=2 в DOCX — сетка без рамок: подрисунки рядом, подписи а)/б), общая подпись вслед,
  ширина подрисунка — доля колонки, как в PDF.
"""
import json
import subprocess
import sys
import tempfile
import zipfile
import re
from pathlib import Path
from unittest.mock import patch

import pymupdf
from PIL import Image

REPO = Path(__file__).resolve().parents[1]
LDE = str(REPO / "bin" / "lde")
sys.path.insert(0, str(REPO))
from lde.docx_export import qa_docx, qa_profile_json  # noqa: E402
from lde.emit_latex import read_csv_table  # noqa: E402
from lde.project import Project  # noqa: E402
ok = True


def run(*a):
    return subprocess.run([LDE, *a], capture_output=True, text=True, timeout=900)


def step(name, cond, detail=""):
    global ok
    print(("PASS " if cond else "FAIL ") + name + (f" — {detail}" if detail and not cond else ""))
    ok = ok and bool(cond)


TEXT = r'''

## Таблицы и подрисунки {#sec:tf}

Результаты приведены в таблицах @tab:s и @tab:w, вид — на рисунке @fig:two.

: Результаты {#tab:s}
| Показатель | Обозначение | ДД | ЧММ | ОК |
|---|---|---|---|---|
| Норма ошибки решения системы | {R} | 0,9998 | 0,9997 | {=afc.K_at_fc} |
| Время | {C} | 0,9996 | 0,9995 | {=afc.f_c} |

: Явные ширины {#tab:w widths=4,1,1}
| Описание | А | Б |
|---|---|---|
| Длинное описание алгоритма | 1 | 2 |

::: figure {#fig:two cols=2}
![а) первый](figures/a.png){width=0.5}
![б) второй](figures/b.png)

Два подрисунка
:::
'''

with tempfile.TemporaryDirectory(prefix="lde-tf-") as td:
    root = Path(td) / "r"
    run("init", str(root), "--no-build")
    for n, c in (("a", "red"), ("b", "blue")):
        Image.new("RGB", (400, 300), c).save(root / "figures" / f"{n}.png")
    f = root / "text" / "02-model.md"
    f.write_text(f.read_text(encoding="utf-8") + TEXT, encoding="utf-8")
    run("update", "-C", str(root))
    r = run("build", "-C", str(root))
    step("PDF собран", r.returncode == 0, r.stdout + r.stderr)
    canonical = (root / "out" / "report.pdf").read_bytes()
    r = run("docx", "-C", str(root))
    step("экспорт DOCX сохраняет LaTeX-PDF байт в байт", canonical == (root / "out" / "report.pdf").read_bytes())
    step("DOCX собран без ошибок проверки", r.returncode == 0 and "0 ошибок" in r.stdout, r.stdout + r.stderr)

    # --- PDF: ни одно слово таблицы не налезает на соседний столбец (слова не пересекаются)
    d = pymupdf.open(str(root / "out" / "report.pdf"))
    pg = next(p for p in d if "Таблица" in p.get_text() and "ЧММ" in p.get_text())
    words = pg.get_text("words")
    row = [w for w in words if abs(w[1] - next(x for x in words if x[4] == "Показатель")[1]) < 3]
    row.sort(key=lambda w: w[0])
    overl = [(a[4], b[4]) for a, b in zip(row, row[1:]) if a[2] > b[0] + 0.5]
    step("PDF: шапка таблицы — слова не налезают друг на друга", not overl and len(row) == 5, (overl, [w[4] for w in row]))
    nums = sorted([w for w in words if w[4].startswith("0,999")], key=lambda w: (round(w[1]), w[0]))
    step("PDF: числа соседних столбцов не слипаются", len(nums) == 4 and all(len(w[4]) == 6 for w in nums), [w[4] for w in nums])
    x0 = {w[4]: w[0] for w in words}
    lw = pg.rect.width
    step("PDF: widths=4,1,1 — первый столбец ~4/6 строки", "А" in x0 and 0.5 < (x0["А"] - x0["Описание"]) / (lw * 0.8) < 0.8,
         (x0.get("А"), x0.get("Описание")))

    # --- DOCX: ширины столбцов и сетка подрисунков
    x = zipfile.ZipFile(root / "out" / "report.docx").read("word/document.xml").decode()
    tbls = re.findall(r"<w:tbl>.*?</w:tbl>(?=\s*<w:p)", x, re.S)
    res = next(t for t in tbls if "ЧММ" in t)
    grid = [int(g) for g in re.findall(r'<w:gridCol w:w="(\d+)"', res)]
    step("DOCX: столбцы разной ширины, раскладка фиксированная",
         len(set(grid)) > 1 and 'w:tblLayout w:type="fixed"' in res and grid[0] == max(grid), grid)
    import docx
    from docx.oxml.ns import qn
    doc = docx.Document(str(root / "out" / "report.docx"))
    gt = next(t for t in doc.tables if t._tbl.find(".//" + qn("a:blip")) is not None)
    rows = gt._tbl.findall(qn("w:tr"))
    step("DOCX: подрисунки рядом (одна строка — две картинки)", len(rows) == 2 and len(rows[0].findall(".//" + qn("a:blip"))) == 2, len(rows))
    cap_row = "".join(t.text or "" for t in rows[1].iter(qn("w:t"))) if len(rows) > 1 else ""
    step("DOCX: подписи а) и б) под картинками", "а) первый" in cap_row and "б) второй" in cap_row, cap_row)
    top = gt._tbl.find(qn("w:tblPr") + "/" + qn("w:tblBorders") + "/" + qn("w:top"))
    step("DOCX: сетка без рамок", top is not None and top.get(qn("w:val")) == "nil")
    nxt = gt._tbl.getnext()
    step("DOCX: общая подпись сразу после сетки", nxt is not None and "Два подрисунка" in "".join(t.text or "" for t in nxt.iter(qn("w:t"))))
    sub = gt._tbl.xml
    ext = [int(e) for e in re.findall(r'<wp:extent cx="(\d+)"', sub)]
    step("DOCX: width=0.5 у подрисунка — вдвое уже соседнего", len(ext) == 2 and abs(ext[0] / ext[1] - 0.5) < 0.05, ext)
    dd = pymupdf.open(str(root / "out" / "report.docx.pdf"))
    pg = next(p for p in dd if "Два подрисунка" in p.get_text())
    ims = [i["bbox"] for i in pg.get_image_info()]
    other = next(p for p in d if "Два подрисунка" in p.get_text())
    tex_ims = [i["bbox"] for i in other.get_image_info()]
    for label, boxes in (("PDF", tex_ims), ("DOCX", ims)):
        step(f"{label}: подрисунки рядом, низ на одной высоте, подпись на той же странице",
             len(boxes) == 2 and boxes[0][2] < boxes[1][0] and abs(boxes[0][3] - boxes[1][3]) < 1, boxes)
    step("ширина каждого подрисунка одинакова в PDF и DOCX",
         all(abs((a[2] - a[0]) - (b[2] - b[0])) < 1 for a, b in zip(tex_ims, ims)), (tex_ims, ims))
    step("сетка подрисунков не сливается с предыдущей таблицей", gt._tbl.getprevious().tag == qn("w:p"))
    step("каждая строка сетки сцеплена с последующей до общей подписи",
         all(p.find(qn("w:pPr") + "/" + qn("w:keepNext")) is not None for p in gt._tbl.iter(qn("w:p"))))
    table = next(t for t in doc.tables if "ЧММ" in t._tbl.xml)
    cells = [p for row in table.rows[1:] for cell in row.cells for p in cell.paragraphs]
    step("DOCX: в ячейках нет красной строки, выравнивание влево",
         cells and all(p.paragraph_format.first_line_indent == 0 and p.alignment == 0 for p in cells))
    step("рендер DOCX: десятичные дроби не разорваны",
         all(n in " ".join(p.get_text() for p in dd) for n in ("0,9998", "0,9997", "0,9996", "0,9995")))
    d.close()
    dd.close()

    # Отдельный проход ремонта даже если исходный DOCX не потребовал исправлений.
    result = subprocess.run([sys.executable, str(REPO / "qa" / "fix_docx.py"), "--project", str(root),
                             "--docx", str(root / "out" / "report.docx"), "--in-place",
                             "--profile-json", qa_profile_json(Project(root))], capture_output=True, timeout=300)
    report = json.loads((root / "out" / "docx-fixes.json").read_text())
    step("ремонт пишет только *.docx.pdf и не заменяет LaTeX-PDF", result.returncode == 0 and
         report["rendered_pdf"] == str(root / "out" / "report.docx.pdf") and
         canonical == (root / "out" / "report.pdf").read_bytes(), result.stderr)
    with patch("lde.docx_export._render", return_value=False):
        rep = qa_docx(Project(root), root / "out" / "report.docx")
    step("неудачный рендер не засчитывает прошлую проверку", rep["errors"] and rep["coverage"] is None and
         (root / "out" / "report.docx.pdf").exists() and any(i["code"] == "RENDER" for i in rep["issues"]), rep)

    # Дополнительный документ профиля guap с отключёнными переносами и библиографией.
    speech = root / "documents" / "speech"
    speech.mkdir(parents=True)
    (speech / "document.toml").write_text('[document]\nname="speech"\nprofile="guap"\nhyphenation=false\ntoc=false\nbibliography=false\n')
    key = next(iter(Project(root).bib))
    (speech / "01.md").write_text("""# Введение {-}

Параметры из [@KEY] даны в таблицах @tab:csv, @tab:bands и @tab:bad.

: Параметры {#tab:csv file=data.csv}

: Диапазоны {#tab:bands}
| Поддиапазон | Обозначение | Показатель |
|---|---|---|
| Коротковолновый | КВ | Длинное название диапазона с довольно длинным описанием и уточнением величины |

: Проверка предельно узких столбцов {#tab:bad widths=10,1,1}
| Описание | А | Б |
|---|---|---|
| Контроль переполнения | 0,1234567 | 0,1234568 |

# Заключение {-}

Завершение проверки.
""".replace("@KEY", "@" + key))
    data = root / "data.csv"
    data.write_text('Наименование;Значение;Доля\n"Время; с";298,3;1,5\n"Две\nстроки";0,376;2,25\n')
    parsed, error = read_csv_table(data)
    step("CSV: разделители и переводы строки в кавычках сохранены",
         not error and [[c[0] for c in r] for r in parsed[1]] == [["Время; с", "298,3", "1,5"], ["Две\nстроки", "0,376", "2,25"]], error)
    data.write_text('Имя,"Поле; значение"\nА,"Текст; число"\n')
    parsed, error = read_csv_table(data)
    step("CSV: точка с запятой внутри каждого значения в кавычках",
         not error and parsed[1][0][1][0] == "Текст; число", error)
    data.write_text("Обозначение;Простые;Время, с;ДД;ЧММ;ОК;Норма\n"
                    "Алгоритм с очень длинным названием;42 ГБ/с;298,3;0,9990;0,9991;0,9992;0,9993\n"
                    "Другой метод;16;0,376;0,9994;0,9995;0,9996;0,9997\n")
    for cmd in ["build", "docx"]:
        r = run("-C", str(root), "-D", "speech", cmd)
        step(f"speech: {cmd} с bibliography=false, toc=false и «42 ГБ/с»", r.returncode == 0, r.stdout + r.stderr)
    log = (root / ".lde" / "build-speech" / "main.log").read_text(errors="replace")
    overflow = re.findall(r"Overfull .*?\n([^\n]*)", log)
    step("PDF: «Простые» и «Коротковолновый» помещаются без переносов",
         not any("Простые" in t or "Коротковолновый" in t for t in overflow), overflow)
    for name in ("speech.pdf", "speech.docx.pdf"):
        with pymupdf.open(root / "out" / name) as rendered:
            txt = " ".join(pg.get_text() for pg in rendered).replace("\xa0", " ")
            step(f"{name}: сохранены слова и числа из CSV",
                 all(v in txt for v in ("Простые", "Коротковолновый", "42 ГБ/с", "298,3", "0,9990", "0,9993", "0,376")), txt)
            step(f"{name}: библиография выключена, несмотря на цитату", "СПИСОК ИСПОЛЬЗОВАННЫХ" not in txt)
    rep = json.loads((root / "out" / "qa-check.json").read_text())
    step("DOCX: предупреждения о двух разорванных числах в предельно узких столбцах",
         rep["counts"].get("wrapped_numbers") == 2, rep["issues"])

print("ИТОГ:", "все проверки пройдены" if ok else "есть провалы")
sys.exit(0 if ok else 1)
