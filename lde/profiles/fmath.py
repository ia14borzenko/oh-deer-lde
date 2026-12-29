"""Профиль «тезисы доклада» VI Международного форума «Математические методы и модели в
высокотехнологичном производстве» (ГУАП, 2 декабря 2026) — по правилам информационного письма
(с. 3–5) и образцу оформления тезисов (с. 4–6 письма).

Отличия от ГОСТ 7.32: нет титульного листа и содержания — в начале первой страницы «шапка»
(УДК, авторы, организации, НАЗВАНИЕ, аннотация, ключевые слова — на русском и на английском),
дальше сразу текст; Times New Roman 12 pt, интервал полуторный, отступ 1,25 см, по ширине; все
поля 2 см; все страницы пронумерованы; разделы не с новой страницы; в конце —
«Библиографический список» в порядке цитирования; объём 4–6 страниц A4. Реквизиты шапки —
lde.toml [title] (правятся в Studio ⚙). Описание профиля в docs/guide/templates.md.
"""
from __future__ import annotations

import re

from lde.emit_latex import text_latex
from lde.profiles import Profile

FIELDS = [
    ("udc", "УДК (например, 519.6)"),
    ("lang", "Язык тезисов: ru или en"),
    ("topic", "Название на русском (прописными наберётся само; точку в конце не ставить)"),
    ("authors", "Авторы на русском: по строке «И.О. Фамилия*», под ней — степень, звание (студент гр. …)"),
    ("supervisor", "Научный руководитель на русском (если есть): «И.О. Фамилия*», под ней — степень, звание"),
    ("affiliation", "Организации на русском: «*Название», «**Название» — каждая с новой строки"),
    ("abstract", "Аннотация на русском"),
    ("keywords", "Ключевые слова на русском (через запятую)"),
    ("topic_en", "Title — название на английском"),
    ("authors_en", "Authors — авторы на английском (как на русском: имя*, под ним степень)"),
    ("supervisor_en", "Scientific supervisor — научный руководитель на английском (если есть)"),
    ("affiliation_en", "Affiliation — организации на английском"),
    ("abstract_en", "Abstract — аннотация на английском"),
    ("keywords_en", "Keywords — ключевые слова на английском"),
]

LABELS = {
    "ru": {"udc": "УДК", "keywords": "Ключевые слова", "supervisor": "Научный руководитель",
           "bibliography": "Библиографический список"},
    # письмо не задаёт английских подписей — общепринятые (см. Р41, допущения)
    "en": {"udc": "UDC", "keywords": "Keywords", "supervisor": "Scientific supervisor",
           "bibliography": "References"},
}

REQUIRED = [("udc", "УДК"), ("topic", "название на русском"), ("authors", "авторы на русском"),
            ("affiliation", "организация на русском"), ("abstract", "аннотация на русском"),
            ("keywords", "ключевые слова на русском"), ("topic_en", "название на английском"),
            ("authors_en", "авторы на английском"), ("affiliation_en", "организация на английском"),
            ("abstract_en", "аннотация на английском"), ("keywords_en", "ключевые слова на английском")]


def _lines(s: str) -> list[str]:
    return [x.strip() for x in str(s or "").splitlines() if x.strip()]


def _paras(s: str) -> list[str]:
    """Абзацы аннотации: пустая строка (или перевод строки) — новый абзац; строки склеиваются."""
    return [" ".join(x.split()) for x in re.split(r"\n\s*\n|\n", str(s or "").strip()) if x.strip()]


class FmathAbstractProfile(Profile):
    key = "fmath-2026"
    title = "Тезисы: форум «Математические методы и модели…» (ГУАП, 2026)"
    structural_upper = False      # «Библиографический список» — так в письме (п. 18), не прописными
    abbr_sort = True
    bib_number_dot = True         # образец: «1.», «2.»
    required_structure = ()       # ни СОДЕРЖАНИЯ, ни ВВЕДЕНИЯ/ЗАКЛЮЧЕНИЯ письмо не требует
    fields = FIELDS
    multiline_fields = frozenset({"authors", "supervisor", "affiliation", "abstract",
                                  "authors_en", "supervisor_en", "affiliation_en", "abstract_en"})
    headings = {
        "toc": "Содержание",
        "abbreviations": "Список сокращений",
        "symbols": "Список обозначений",
        "bibliography": "Библиографический список",
    }
    # п. 10–11 письма: A4, все поля 2 см, все страницы пронумерованы; Times New Roman 12 pt,
    # интервал полуторный, отступ 1,25 (в письме «мм» — опечатка: в образце отступ 1,25 см), по ширине
    font_pt = 12
    margins_mm = (20, 20, 20, 20)
    title_page = False
    section_newpage = False
    line_pitch_pt = 20.7          # «полуторный» Word для Times New Roman 12 pt: 1,5 × 1,15 × 12
    paragraph_hint = ("Times New Roman 12 pt · интервал полуторный · отступ первой строки 1,25 см · по ширине · "
                      "поля 2 см · все страницы пронумерованы (правила форума, п. 10–11)")
    bib_style = "short"           # образец библиографического списка в письме (с. 4–5)
    bib_layout = "tab"            # образец: номер у поля, текст после табуляции
    docx_inline_math = "text"     # п. 12: короткие выражения в тексте — шрифтами и форматом Word
    doc_defaults = {"toc": False, "abbreviations": False, "symbols": False, "bibliography": True,
                    "numbering": "continuous"}
    page_limits = (4, 6)          # «Объем тезисов – 4-6 страницы формата А4»
    title_en_bold = False         # в образце английское название — обычным шрифтом (русское — полужирным)

    def lang(self, p) -> str:
        return "en" if self.t(p, "lang", "ru").strip().lower().startswith("en") else "ru"

    _lang = "ru"

    def bind(self, p):
        """Язык проекта: от него зависит заголовок списка источников."""
        self._lang = self.lang(p)
        return self

    def heading(self, k: str) -> str:
        if k == "bibliography":
            return LABELS[self._lang]["bibliography"]
        return self.headings[k]

    # ------------------------------------------------------------ шапка ----
    def _block(self, p, lang: str, first: bool) -> list[dict]:
        sfx = "" if lang == "ru" else "_en"
        lab = LABELS[lang]
        L: list[dict] = []

        def add(runs, align="left", indent=0.0, space=0, upper=False):
            if isinstance(runs, str):
                runs = [{"t": runs}]
            runs = [dict(r, t=r["t"].upper() if upper else r["t"]) for r in runs if r.get("t")]
            if not runs:
                return
            L.append({"text": "".join(r["t"] for r in runs), "runs": runs, "align": align,
                      "bold": all(r.get("b") for r in runs), "italic": all(r.get("i") for r in runs),
                      "indent": indent, "space": space, "lang": lang})

        if first:
            add(f"{lab['udc']} {self.t(p, 'udc')}" if self.t(p, "udc") else "")
        sp = 0 if first else 1
        for ln in _lines(self.t(p, "authors" + sfx)):
            add(ln, space=sp)
            sp = 0
        sup = _lines(self.t(p, "supervisor" + sfx))
        if sup:
            add([{"t": lab["supervisor"], "b": True}], space=1)
            for ln in sup:
                add(ln)
        for ln in _lines(self.t(p, "affiliation" + sfx)):
            add([{"t": ln, "i": True}], align="both")
        title = " ".join(self.t(p, "topic" + sfx).split())
        bold = lang == "ru" or self.title_en_bold
        add([{"t": title, "b": bold}], align="center", space=1, upper=True)
        sp = 1
        for para in _paras(self.t(p, "abstract" + sfx)):
            add(para, align="both", indent=1.25, space=sp)
            sp = 0
        kw = " ".join(self.t(p, "keywords" + sfx).split())
        if kw:
            add([{"t": lab["keywords"], "b": True}, {"t": ": " + kw}], align="both", indent=1.25, space=sp)
        return L

    def titlepage_lines(self, p) -> list[dict]:
        """Шапка тезисов (строки с прогонами {t, b, i}) — общая для PDF, DOCX и ссылки на рецензию.
        Порядок — как в образце письма: блок на языке тезисов, затем — на другом языке."""
        lang = self.lang(p)
        other = "en" if lang == "ru" else "ru"
        out = self._block(p, lang, True) + self._block(p, other, False)
        if out:
            out[-1]["gap_after"] = 1      # пустая строка между шапкой и текстом
        return out

    def titlepage_latex(self, p) -> str:
        if not p.doc_cfg.get("title_page", True):
            return ""
        lines = self.titlepage_lines(p)
        if not lines:
            return ""
        main = self.lang(p)
        babel = {"ru": "russian", "en": "english"}
        out = ["{\\setlength{\\parskip}{0pt}"]
        for ln in lines:
            pre = f"\\vspace{{{ln['space']}\\baselineskip}}" if ln.get("space") else ""
            txt = ""
            for r in ln["runs"]:
                s = text_latex(r["t"])
                if r.get("b"):
                    s = f"\\textbf{{{s}}}"
                if r.get("i"):
                    s = f"\\textit{{{s}}}"
                txt += s
            if ln.get("lang", main) != main:
                txt = f"\\foreignlanguage{{{babel[ln['lang']]}}}{{{txt}}}"
            if ln["align"] == "center":
                body = f"{{\\centering\\hyphenpenalty=10000 {txt}\\par}}"
            elif ln["align"] == "left":
                body = f"{{\\raggedright\\noindent {txt}\\par}}"
            elif ln.get("indent"):
                body = f"\\indent {txt}\\par"
            else:
                body = f"\\noindent {txt}\\par"
            out.append(f"{pre}{body}")
            if ln.get("gap_after"):
                out.append(f"\\vspace{{{ln['gap_after']}\\baselineskip}}")
        out.append("}")
        return "\n".join(out)

    def preamble_extra(self, p) -> str:
        # разделы (если есть) и «Библиографический список» — не с новой страницы, а через пустую строку
        # (письмо этого не задаёт — допущение, Р41)
        return "\\renewcommand{\\ldesectionbreak}{\\par\\addvspace{\\baselineskip}}"

    def latex_setup(self, p) -> str:
        s = super().latex_setup(p)
        if self.lang(p) == "en":
            s += "\n\\AtBeginDocument{\\selectlanguage{english}}"
        return s

    def docx_page(self, p) -> dict:
        d = super().docx_page(p)
        d.update({"lang": self.lang(p), "heading_before_lines": 1})
        return d

    # --------------------------------------------------------- проверки ----
    def check(self, p) -> list:
        from lde.project import Issue
        out = []
        cfg = p.config_file
        for k, what in REQUIRED:
            if not self.t(p, k).strip():
                out.append(Issue("warning", "abstract-field", f"в шапке тезисов не заполнено: {what} "
                                 "(правила форума, п. 13 и образец)", cfg,
                                 hint=f"Studio ⚙ «Настройки документа» или [title] {k} = \"…\" в {cfg}"))
        for k in ("topic", "topic_en"):
            v = self.t(p, k).strip()
            if v.endswith("."):
                out.append(Issue("warning", "abstract-title-dot", "в конце названия тезисов точка не ставится "
                                 "(правила форума, п. 14)", cfg, hint=f"уберите точку в [title] {k}"))
        lang = self.t(p, "lang", "ru").strip().lower()
        if lang and lang not in ("ru", "en"):
            out.append(Issue("warning", "abstract-lang", f"язык тезисов «{lang}»: допускаются только ru или en "
                             "(правила форума, п. 13)", cfg))
        name = str(p.doc_cfg.get("name", ""))
        if not re.fullmatch(r"[A-Za-zА-Яа-яЁё\-]+_[A-Za-zА-Яа-яЁё]{1,3}_тезисы(_\d+)?", name):
            out.append(Issue("info", "abstract-filename", f"имя файла «{name}.docx»: по правилам форума (п. 4–5) — "
                             "«Фамилия_ИО_тезисы», для второго и следующих — «…_тезисы_2»", cfg,
                             hint="[document] name = \"Петров_АБ_тезисы\""))
        return out

    def submit_notes(self, p) -> list[str]:
        """Что LDE сделать не может — напоминание в итоге lde submit."""
        notes = []
        if any(b.kind == "formula" for b in p.blocks):
            notes.append("формулы в DOCX — объекты Word (OMML); правила форума (п. 12) требуют MathType: "
                         "в Word откройте MathType → Convert Equations и преобразуйте формулы Word в MathType")
        notes.append("экспертное заключение (п. 7–9) готовится отдельно и отправляется на cmmm@guap.ru")
        return notes
