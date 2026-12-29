"""Профили оформления: базовый ГОСТ 7.32-2017 и надстройки (методички вузов/заказчиков).

Профиль задаёт титульный лист, названия структурных элементов и допустимые варианты
оформления. Реквизиты титула — в lde.toml [title].
"""
from __future__ import annotations

from lde.fmt import latex_escape

FIELDS_GOST = [
    ("ministry", "Министерство / ведомство"),
    ("org", "Организация-исполнитель"),
    ("orgshort", "Сокращённое название организации"),
    ("udc", "УДК"),
    ("regnum", "Регистрационный номер"),
    ("approver", "УТВЕРЖДАЮ: должность, И. О. Фамилия"),
    ("doctype", "Вид документа"),
    ("subject", "Наименование работы (по теме)"),
    ("topic", "Тема (наименование отчёта)"),
    ("worktype", "Вид отчёта (промежуточный, заключительный)"),
    ("supervisor", "Руководитель: должность, И. О. Фамилия"),
    ("author", "Исполнитель"),
    ("city", "Город"),
    ("year", "Год"),
]


class Profile:
    key = "gost-7.32"
    title = "ГОСТ 7.32-2017 (отчёт о НИР)"
    structural_upper = True
    abbr_sort = True
    bib_number_dot = True     # ГОСТ 7.32-2017 п. 6.16: «нумеровать арабскими цифрами с точкой»
    required_structure = ("СОДЕРЖАНИЕ", "ВВЕДЕНИЕ", "ЗАКЛЮЧЕНИЕ", "СПИСОК ИСПОЛЬЗОВАННЫХ ИСТОЧНИКОВ")
    fields = FIELDS_GOST
    headings = {
        "toc": "СОДЕРЖАНИЕ",
        "abbreviations": "ПЕРЕЧЕНЬ СОКРАЩЕНИЙ И ОБОЗНАЧЕНИЙ",
        "symbols": "ПЕРЕЧЕНЬ СОКРАЩЕНИЙ И ОБОЗНАЧЕНИЙ",
        "bibliography": "СПИСОК ИСПОЛЬЗОВАННЫХ ИСТОЧНИКОВ",
    }
    # --- геометрия страницы и абзац (PDF и DOCX); ГОСТ 7.32 п. 6.1.1, 6.3 ---
    font_pt = 14                      # кегль основного текста
    margins_mm = (30, 15, 20, 20)     # поля: левое, правое, верхнее, нижнее
    title_page = True                 # отдельный титульный лист (без номера страницы, текст — со с. 2)
    section_newpage = True            # раздел и структурный элемент — с новой страницы
    line_pitch_pt = None              # шаг строк PDF, пт (None — \onehalfspacing LaTeX: с таблицами и формулами
                                      # по объёму совпадает с DOCX; 24,15 = Word удлинял технические отчёты)
    page_number = "center"           # номер страницы внизу: center | right | left
    paragraph_hint = ("Times New Roman 14 pt · межстрочный интервал 1,5 · отступ первой строки 1,25 см · "
                      "выравнивание по ширине · без интервалов до и после абзацев")
    # --- список источников ---
    bib_style = "gost"                # gost — ГОСТ Р 7.0.100-2018 с « – »; short — «Фамилия И.О. Заглавие. М.: Изд., 2020. 224 с.»
    bib_layout = "indent"             # indent — «1. …» с абзацного отступа; tab — номер у поля, текст с 1,25 см
    # --- DOCX ---
    docx_inline_math = "omml"         # omml — формулы в тексте объектами Word; text — простые — шрифтом и форматом Word
    # --- состав документа по умолчанию (если в lde.toml не задано явно) и объём ---
    doc_defaults: dict = {}
    page_limits: tuple | None = None  # (мин, макс) страниц — проверяет lde submit
    multiline_fields: frozenset = frozenset()   # реквизиты в несколько строк (Studio: многострочное поле)

    def heading(self, k: str) -> str:
        return self.headings[k]

    def bind(self, p):
        """Профиль для проекта p (профили, у которых оформление зависит от реквизитов, — запоминают их)."""
        return self

    def lang(self, p) -> str:
        """Язык основного текста: ru | en (подписи «Рисунок/Figure», переносы)."""
        return "ru"

    def caption_words(self, p) -> dict:
        if self.lang(p) == "en":
            return {"figure": "Figure", "table": "Table", "continued": "Continuation of Table"}
        return {"figure": "Рисунок", "table": "Таблица", "continued": "Продолжение таблицы"}

    def preamble_extra(self, p) -> str:
        return ""

    def latex_setup(self, p) -> str:
        """Общие для профилей настройки LaTeX по атрибутам выше (после \\input преамбулы)."""
        out = []
        if tuple(self.margins_mm) != (30, 15, 20, 20):
            l, r, t, b = self.margins_mm
            out.append(f"\\geometry{{left={l}mm,right={r}mm,top={t}mm,bottom={b}mm}}")
            # колонтитул (номер страницы) — по новой ширине текста: fancyhdr запомнил её при \\pagestyle{fancy}
            out.append("\\AtBeginDocument{\\setlength{\\headwidth}{\\textwidth}}")
        if not self.section_newpage:
            out.append("\\renewcommand{\\ldesectionbreak}{\\par}")
        if self.page_number in ("right", "left"):
            pos = "R" if self.page_number == "right" else "L"
            foot = f"\\fancyhf{{}}\\fancyfoot[{pos}]{{\\normalfont\\thepage}}"
            out.append(foot + f"\\fancypagestyle{{plain}}{{{foot}\\renewcommand{{\\headrulewidth}}{{0pt}}}}")
        if self.line_pitch_pt:
            # шаг строк — как у Word («полуторный» = 1,5 × 1,15 кегля для Times New Roman): тогда
            # страниц в PDF столько же, сколько в Word. \\setstretch — от \\baselineskip класса
            base = {10: 12.0, 11: 13.6, 12: 14.5, 14: 17.0}.get(int(self.font_pt), 1.2 * self.font_pt)
            k = self.line_pitch_pt * 72.27 / 72 / base
            st = f"\\setstretch{{{k:.4f}}}\\def\\ldebasestretch{{{k:.4f}}}"   # {style line=1.5} — как основной текст
            # \\ldebodyspacing — интервал основного текста: им титул восстанавливает интервал после себя
            out.append(f"{st}\\renewcommand{{\\ldebodyspacing}}{{{st}}}")
        w = self.caption_words(p)
        if w["figure"] != "Рисунок":
            out.append(f"\\renewcommand{{\\ldefigurename}}{{{w['figure']}}}")
        return "\n".join(out)

    def docx_page(self, p) -> dict:
        """Параметры страницы и абзаца для reference.docx и постобработки DOCX."""
        d = {"font_pt": self.font_pt, "margins_mm": list(self.margins_mm),
             "title_page": self.title_page and bool(p.doc_cfg.get("title_page", True)),
             "section_newpage": self.section_newpage}
        if self.page_number != "center":
            d["page_number"] = self.page_number
        return d

    def check(self, p) -> list:
        """Проверки по требованиям профиля (lde check): список Issue."""
        return []

    def t(self, p, k, default=""):
        return str(p.config.get("title", {}).get(k, default) or "")

    def fields_from_lines(self, lines: list[dict]) -> dict:
        """Реквизиты из строк титула импортированного документа: без разбора — строками как есть."""
        return {"lines": [{"text": l["text"], "align": l.get("align", "center")} for l in lines]}

    def titlepage_lines(self, p) -> list[dict]:
        """Титул как список строк: {text, align, bold, space_before (строк)} — общий для PDF и DOCX."""
        custom = p.config.get("title", {}).get("lines")
        if custom:
            out = []
            for i, l in enumerate(custom):
                out.append({"text": str(l.get("text", "")), "align": l.get("align", "center"),
                            "bold": bool(l.get("bold", False)), "space": int(l.get("space", 1 if i else 0))})
            if out:
                out[-1]["space"] = -1
            return out
        t = lambda k, d="": self.t(p, k, d)
        L = []

        def add(text, align="center", bold=False, space=0, upper=False):
            if text:
                L.append({"text": text.upper() if upper else text, "align": align, "bold": bold, "space": space})

        add(t("ministry"))
        add(t("org", "Организация-исполнитель"), bold=True, upper=True, space=1 if t("ministry") else 0)
        add(f"({t('orgshort').upper()})" if t("orgshort") else "")
        add(f"УДК {t('udc')}" if t("udc") else "", align="left", space=2)
        add(f"Рег. № {t('regnum')}" if t("regnum") else "", align="left")
        if t("approver"):
            add("УТВЕРЖДАЮ", align="right", space=1)
            for part in t("approver").split(";"):
                add(part.strip(), align="right")
        add(t("doctype", "ОТЧЁТ О НАУЧНО-ИССЛЕДОВАТЕЛЬСКОЙ РАБОТЕ"), bold=True, upper=True, space=3)
        add(t("subject"), space=1)
        add(t("topic", p.title), bold=True, upper=True, space=1)
        add(f"({t('worktype')})" if t("worktype") else "", space=1)
        if t("supervisor"):
            add("Руководитель НИР:", align="right", space=4)
            add(t("supervisor"), align="right")
        if t("author"):
            add("Исполнитель:", align="right", space=1)
            add(t("author"), align="right")
        add(f"{t('city', 'Москва')} {t('year', '2026')}", space=-1)
        return L

    def titlepage_latex(self, p) -> str:
        if not p.doc_cfg.get("title_page", True):
            return ""
        out = ["\\begin{titlepage}\\thispagestyle{empty}\\setlength{\\parindent}{0pt}"]
        for ln in self.titlepage_lines(p):
            if ln["space"] == -1:
                out.append("\\vfill")
            elif ln["space"]:
                out.append(f"\\vspace{{{ln['space']}\\baselineskip}}")
            txt = latex_escape(ln["text"])
            if ln["bold"]:
                txt = f"\\textbf{{{txt}}}"
            env = {"center": "\\centering", "left": "\\raggedright", "right": "\\raggedleft"}[ln["align"]]
            out.append(f"{{{env} {txt}\\par}}")
        out.append("\\end{titlepage}\\setcounter{page}{2}")
        return "\n".join(out)


PROFILES: dict[str, type[Profile]] = {"gost-7.32": Profile}


def _load_lazy():
    if "guap" not in PROFILES:
        from lde.profiles.guap import GuapProfile
        PROFILES["guap"] = GuapProfile
    if "fmath-2026" not in PROFILES:
        from lde.profiles.fmath import FmathAbstractProfile
        PROFILES["fmath-2026"] = FmathAbstractProfile


def get_profile(key: str) -> Profile:
    if key not in PROFILES:
        _load_lazy()     # ленивые профили
    return PROFILES.get(key, Profile)()


def profile_for(p) -> Profile:
    """Профиль проекта (документа) p, привязанный к его реквизитам; поля страницы и место номера страницы
    можно переопределить в lde.toml [document]: margins_mm = [25, 15, 15, 15], page_number = "right"."""
    prof = get_profile(p.doc_cfg.get("profile", "gost-7.32")).bind(p)
    m = p.doc_cfg.get("margins_mm")
    if m is not None:
        try:
            mm = tuple(float(x) for x in m)
        except (TypeError, ValueError):
            mm = ()
        if len(mm) == 4 and all(5 <= x <= 60 for x in mm):
            prof.margins_mm = tuple(int(x) if x.is_integer() else x for x in mm)
    if p.doc_cfg.get("page_number") in ("center", "right", "left"):
        prof.page_number = p.doc_cfg["page_number"]
    return prof


def detect_profile(lines: list[dict]) -> str:
    """Профиль по титулу импортированного документа."""
    head = " ".join(l["text"] for l in lines[:3]).upper()
    if "ГУАП" in head or "АЭРОКОСМИЧЕСКОГО ПРИБОРОСТРОЕНИЯ" in head:
        return "guap"
    return "gost-7.32"


def list_profiles() -> list[tuple[str, str]]:
    _load_lazy()
    return [(k, v.title) for k, v in PROFILES.items()]
