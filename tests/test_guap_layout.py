"""Проверка профиля guap, листингов и единиц в готовых PDF и DOCX.

    toolchain/venv/bin/python tests/test_guap_layout.py
"""
import json
import os
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

import docx
import pymupdf
from docx.oxml.ns import qn

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO))

from lde.docx_export import DocxEmitter, qa_profile_json  # noqa: E402
from lde.profiles import profile_for  # noqa: E402
from lde.project import Project  # noqa: E402
from qa.gost_check import check_page  # noqa: E402

CONFIG = """[document]
profile = "guap"
margins_mm = [25, 15, 15, 15]
page_number = "right"
hyphenation = false
bibliography = false

[title]
ministry = "Министерство науки и высшего образования Российской Федерации"
org_full = "Федеральное государственное автономное образовательное учреждение высшего образования;Приборостроительный университет"
department = "Кафедра радиотехнических систем"
teacher_position = "доцент, канд. техн. наук"
teacher = "А. Б. Васильев"
doctype = "РЕФЕРАТ"
topic = "Устойчивость процессов в электрических цепях"
direction_code = "11.03.01"
direction_name = "Радиотехника"
profile_code = "11.03.01.01"
profile_name = "Радиотехнические системы"
author_instrumental = "И. И. Ивановым"
author = "И. И. Иванов"
group = "1234"
city = "Санкт-Петербург"
year = "2026"
"""
TEXT = """# Моделирование

Коэффициенты затухания и излучения равны {=demo.rate} и {=demo.sigma}.

Последняя строка перед листингом.

{style size=11}
```matlab file=calc/demo/example.m lines=2-4
```

""" + "Высокочастотные электромагнитные колебания характеризуются многочисленными взаимосвязанными параметрами. " * 5


class TestGuapLayout(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        temp = tempfile.TemporaryDirectory(prefix="lde-guap-")
        cls.addClassCleanup(temp.cleanup)
        cls.root = Path(temp.name)
        cls.out = cls.root / "out"
        (cls.root / "text").mkdir()
        (cls.root / "lde.toml").write_text(CONFIG, encoding="utf-8")
        (cls.root / "text/01.md").write_text(TEXT, encoding="utf-8")
        calc = cls.root / "calc/demo"
        calc.mkdir(parents=True)
        (calc / "calc.toml").write_text('script = "script.py"\noutputs = ["values.json"]\n[values]\n'
                                        'rate = { unit = "с⁻¹" }\nsigma = { unit = "Вт/(м²·К⁴)" }\n', encoding="utf-8")
        (calc / "script.py").write_text("import lde_calc\nlde_calc.save_values(rate=12, sigma=2)\n", encoding="utf-8")
        source = calc / "example.m"
        source.write_text("before()\n% устарело\n", encoding="utf-8")
        cls.project = Project(cls.root)
        cls.run_lde("update")
        cls.run_lde("build")
        source.write_text("before()\n% R_оп (основной) LU-разложение i-м (скаляр)\n% " + "длинная строка " * 14
                          + "\n" + "x" * 140 + " = 1;\nafter()\n", encoding="utf-8")
        cls.run_lde("build")
        cls.summary = cls.run_lde("docx")
        cls.pdf = pymupdf.open(cls.out / "report.pdf")
        cls.word = pymupdf.open(cls.out / "report.docx.pdf")
        cls.addClassCleanup(cls.pdf.close)
        cls.addClassCleanup(cls.word.close)

    @classmethod
    def run_lde(cls, cmd):
        r = subprocess.run([REPO / "bin/lde", "-C", cls.root, cmd], capture_output=True, text=True,
                           timeout=300, env=dict(os.environ, LDE_NO_RECENT="1"))
        if r.returncode:
            raise AssertionError(r.stdout + r.stderr)
        return r.stdout

    def test_check_reports_last_export_pages(self):
        from lde.cli import _last_export_pages
        expected = {"pdf": len(self.pdf), "docx": len(self.word)}
        self.assertEqual(_last_export_pages(self.project), expected)
        run = subprocess.run([REPO / "bin/lde", "-C", self.root, "check", "--json"],
                             text=True, capture_output=True, timeout=30)
        self.assertEqual(json.loads(run.stdout)["last_export_pages"], expected)
        pdf = self.out / "report.pdf"
        stamp = pdf.stat()
        try:
            os.utime(pdf, (stamp.st_atime, (self.out / "report.docx.report.json").stat().st_mtime + 10))
            self.assertIsNone(_last_export_pages(self.project))
        finally:
            os.utime(pdf, ns=(stamp.st_atime_ns, stamp.st_mtime_ns))

    def test_title_and_page_geometry(self):
        for d in (self.pdf, self.word):
            with self.subTest(d.name):
                title = " ".join(d[0].get_text().split())
                for field in ("Министерство", "Приборостроительный университет", "11.03.01 Радиотехника",
                              "11.03.01.01 Радиотехнические системы", "И. И. Ивановым", "Санкт-Петербург 2026"):
                    self.assertIn(field, title)
                self.assertEqual(title.count("подпись, дата"), 2)
                self.assertIn("Содержание", d[1].get_text())
                footer = [w for w in d[1].get_text("words") if w[4] == "2" and w[1] > 770]
                self.assertEqual(len(footer), 1)
                self.assertAlmostEqual(d[1].rect.width - footer[0][2], 15 * 72 / 25.4, delta=2)
        doc = docx.Document(self.out / "report.docx")
        self.assertEqual(len(doc.tables), 2)
        self.assertEqual(len(doc.element.body.findall(".//" + qn("w:pBdr") + "/" + qn("w:bottom"))), 6)
        self.assertIn(f"страниц: PDF {len(self.pdf)}, DOCX {len(self.word)}", self.summary)
        self.assertIn("0 ошибок", self.summary)

    def test_legacy_fields_and_no_cover(self):
        p = Project(self.root)
        p.config["title"] = {"direction": "Радиофизика", "profile": "Антенны", "author": "Студент"}
        profile = profile_for(p)
        for text in [profile.titlepage_latex(p), DocxEmitter(p).source()[0]]:
            self.assertIn("Радиофизика", text)
            self.assertIn("Антенны", text)
            self.assertIn("РАБОТУ ВЫПОЛНИЛ", text)
        p.doc_cfg["title_page"] = False
        self.assertEqual(profile.titlepage_latex(p), "")
        plan = DocxEmitter(p).source()[1]
        self.assertEqual(plan["titlepage"], [])
        self.assertFalse(plan["page"]["title_page"])

    def test_listing_fit_and_units(self):
        page = self.pdf[2]
        text = page.get_text()
        self.assertIn("R_оп (основной) LU-разложение i-м (скаляр)", text)
        self.assertEqual(text.count("длинная"), 14)
        self.assertEqual(text.count("x"), 140)
        self.assertNotRegex(text, r"before|after|устарело")
        self.assertNotRegex(text, r"[а-яё]-\n")
        units = re.sub(r"\s+", "", text).replace("∙", "·").replace("−", "-")
        self.assertIn("с-1", units)
        self.assertIn("Вт/(м2·К4)", units)
        words = page.get_text("words")
        frame = sorted((x["rect"] for x in page.get_drawings() if x["rect"].width > 250), key=lambda r: r.y0)
        self.assertEqual(len(frame), 2)
        self.assertGreater(frame[0].y0 - next(w[3] for w in words if w[4] == "листингом."), 2)
        code = [w for w in words if frame[0].y0 < w[1] < frame[1].y0]
        self.assertTrue(code and all(frame[0].x0 - 1 <= w[0] and w[2] <= frame[0].x1 + 1 for w in code))
        log = (self.root / ".lde/build/main.log").read_text(encoding="utf-8")
        self.assertNotRegex(log, r"Missing character|Overfull \\hbox")

    def test_hyphenation_qa(self):
        doc = docx.Document(self.out / "report.docx")
        profile = json.loads(qa_profile_json(self.project))
        issues = []
        check_page(doc, issues, profile)
        self.assertEqual(issues, [])
        hyph = doc.settings.element.find(qn("w:autoHyphenation"))
        self.assertEqual(hyph.get(qn("w:val")), "false")
        hyph.set(qn("w:val"), "true")
        check_page(doc, issues, profile)
        self.assertEqual([i["code"] for i in issues], ["G-hyphenation"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
