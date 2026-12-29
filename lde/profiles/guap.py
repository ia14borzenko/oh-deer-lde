"""Профиль ГУАП (отчёт/реферат по разделу ВКР): титульный лист по образцу кафедры.

Отличия от базового ГОСТ 7.32: титул с таблицами «преподаватель» и «работу выполнил»,
структурные заголовки — как в методичке (с прописной буквы, не капслоком), перечень
сокращений — в порядке объявления.
"""
from __future__ import annotations

import re

from lde.fmt import latex_escape
from lde.profiles import Profile

FIELDS = [
    ("ministry", "Министерство (необязательно: МИНИСТЕРСТВО НАУКИ И ВЫСШЕГО ОБРАЗОВАНИЯ РОССИЙСКОЙ ФЕДЕРАЦИИ)"),
    ("org_full", "Вуз полностью (необязательно: тип учреждения; «САНКТ-ПЕТЕРБУРГСКИЙ …»), строки через ;"),
    ("org", "Вуз (сокращённо)"),
    ("department", "Кафедра"),
    ("teacher_position", "Должность преподавателя"),
    ("teacher", "Преподаватель (И. О. Фамилия)"),
    ("doctype", "Вид работы (РЕФЕРАТ, ОТЧЁТ О ЛАБОРАТОРНОЙ РАБОТЕ…)"),
    ("subject", "Строка перед темой (ПЕРВЫЙ РАЗДЕЛ ВКР НА ТЕМУ)"),
    ("topic", "Тема"),
    ("discipline", "Дисциплина (необязательно: печатается «по дисциплине: …»)"),
    ("direction", "Направление подготовки (необязательно: 11.03.01 «Радиотехника»)"),
    ("direction_code", "Код направления (вместо общей строки направления)"),
    ("direction_name", "Название направления"),
    ("profile", "Направленность (профиль) (необязательно)"),
    ("profile_code", "Код профиля (вместо общей строки профиля)"),
    ("profile_name", "Название профиля"),
    ("group", "Номер группы"),
    ("author", "Студент (И. О. Фамилия)"),
    ("author_instrumental", "Студент в творительном падеже (для «Работа выполнена студентом…»)"),
    ("city", "Город"),
    ("year", "Год"),
]


class GuapProfile(Profile):
    key = "guap"
    title = "ГУАП: отчёт/реферат (титул кафедры)"
    structural_upper = False
    abbr_sort = False
    bib_number_dot = False    # как в документе кафедры: «1 Теоретические основы…»
    # отчёт по разделу ВКР: введение и заключение — в полной ВКР, не в разделе
    required_structure = ("СОДЕРЖАНИЕ", "СПИСОК ИСПОЛЬЗОВАННЫХ ИСТОЧНИКОВ")
    fields = FIELDS
    headings = {
        "toc": "Содержание",
        "abbreviations": "Список использованных сокращений",
        "symbols": "Список обозначений",
        "bibliography": "Список использованных источников",
    }

    def fields_from_lines(self, lines):
        f = {}
        texts = [l["text"] for l in lines]
        for i, t in enumerate(texts):
            u = t.upper()
            if i == 0 and len(t) < 60:
                f["org"] = t
            elif u.startswith("КАФЕДРА"):
                f["department"] = t
            elif u == "ПРЕПОДАВАТЕЛЬ" and i + 1 < len(texts):
                parts = re.split(r"\s{3,}", texts[i + 1])
                if len(parts) >= 2:
                    f["teacher_position"], f["teacher"] = parts[0], parts[-1]
            elif re.match(r"^(РЕФЕРАТ|ОТЧЕТ|ОТЧЁТ|ПОЯСНИТЕЛЬНАЯ ЗАПИСКА|КУРСОВ)", u) and "ЗАЩИЩЕН" not in u:
                f["doctype"] = t
            elif "НА ТЕМУ" in u:
                m = re.match(r"^(.*?НА ТЕМУ)\s*(.*)$", t, re.I)
                f["subject"], f["topic"] = m.group(1).strip(), m.group(2).strip()
            elif u.startswith("СТУДЕНТ"):
                parts = re.split(r"\s{3,}", t)
                nums = [x for x in parts if re.fullmatch(r"[\dА-Яа-я]{3,6}", x)]
                f["group"] = nums[0] if nums else ""
                f["author"] = parts[-1]
            m = re.match(r"^(.+?)\s+((?:19|20)\d\d)$", t)
            if m and i == len(texts) - 1:
                f["city"], f["year"] = m.group(1), m.group(2)
        return f

    def _details(self, p):
        """Единый порядок дополнительных строк для обоих форматов."""
        t = lambda key: self.t(p, key).strip()
        if t("discipline"):
            yield "по дисциплине: " + t("discipline")
        for key, label in (("direction", "Направление подготовки"), ("profile", "Направленность (профиль)")):
            value = " ".join(filter(None, (t(key + "_code"), t(key + "_name")))) or t(key)
            if value:
                yield f"{label} {value}"

    def _signatures(self, p):
        t = lambda key: self.t(p, key)
        inst = t("author_instrumental").strip()
        group = ("СТУДЕНТОМ" if inst else "СТУДЕНТ") + " гр. № " + t("group")
        teacher = [t("teacher_position"), "", t("teacher")]
        student = [group.strip(), "", inst or t("author")]
        captions = ["должность, уч. степень, звание", "подпись, дата", "инициалы, фамилия"]
        return (teacher, captions), ("РАБОТА ВЫПОЛНЕНА" if inst else "РАБОТУ ВЫПОЛНИЛ"), (student, ["", *captions[1:]])

    def titlepage_lines(self, p):
        t = lambda k, d="": self.t(p, k, d)
        teacher, student_heading, student = self._signatures(p)
        out = []

        def add(text, align="center", bold=False, space=0, size=None, **extra):
            if text.strip():
                out.append({"text": text, "align": align, "bold": bold, "space": space,
                            **({"size": size} if size else {}), **extra})

        def signature(pair):
            # В промежуточный текст идут и подписи полей, даже если фамилию ещё не ввели.
            text = " ".join(filter(None, pair[0] + pair[1]))
            add(text, signature=pair)

        add(t("ministry"), size=12)
        for part in t("org_full").split(";"):
            add(part.strip(), size=12)
        if not t("org_full"):
            add(t("org", "ГУАП"))
        add(t("department"), space=1)
        add("ОТЧЕТ ЗАЩИЩЕН С ОЦЕНКОЙ", "left", space=2)
        add("ПРЕПОДАВАТЕЛЬ", "left", space=1)
        signature(teacher)
        add(t("doctype", "РЕФЕРАТ"), bold=True, space=2)
        add(t("subject"), space=1)
        add(t("topic"), bold=True)
        for detail in self._details(p):
            add(detail, space=1)
        add(student_heading, "left", space=2)
        signature(student)
        add(f"{t('city')} {t('year')}", space=-1)
        return out

    def titlepage_latex(self, p):
        if not p.doc_cfg.get("title_page", True):
            return ""
        e = lambda k, d="": latex_escape(self.t(p, k, d))
        t = lambda k: self.t(p, k)
        head = "".join(rf"{{\fontsize{{12}}{{14}}\selectfont {latex_escape(x.strip())}\par}}"
                       for x in [t("ministry")] + t("org_full").split(";") if x.strip())
        org = "" if t("org_full") else e("org", "ГУАП")
        extra = "".join(rf"\par\medskip {latex_escape(x)}" for x in self._details(p))
        teacher, student_heading, student = self._signatures(p)

        def signature(pair):
            # Явные промежутки вместо лишних 8 × \tabcolsep за правым полем.
            names = " && ".join(r"\centering " + latex_escape(x) for x in pair[0])
            labels = " && ".join(r"\centering\fontsize{10}{12}\selectfont " + latex_escape(x) for x in pair[1])
            return rf"""\noindent\begin{{tabular}}{{@{{}}p{{.37\linewidth}}p{{.05\linewidth}}p{{.22\linewidth}}p{{.05\linewidth}}p{{.31\linewidth}}@{{}}}}
{names}\tabularnewline\cline{{1-1}}\cline{{3-3}}\cline{{5-5}}
{labels}\tabularnewline
\end{{tabular}}\par"""

        return rf"""\begin{{titlepage}}\thispagestyle{{empty}}\setlength{{\parindent}}{{0pt}}\singlespacing
\setlength{{\tabcolsep}}{{0pt}}
{{\centering {head}{org}\par\bigskip {e('department')}\par}}
\vspace{{1.5\baselineskip}}
ОТЧЕТ ЗАЩИЩЕН С ОЦЕНКОЙ\par\medskip
ПРЕПОДАВАТЕЛЬ\par\medskip
{signature(teacher)}
\vspace{{2\baselineskip}}
{{\centering
\fbox{{\parbox{{0.96\linewidth}}{{\centering\vspace{{0.6\baselineskip}}
\textbf{{\large {e('doctype', 'РЕФЕРАТ')}}}\par\vspace{{1.2\baselineskip}}
{e('subject')}\par\smallskip
\textbf{{{e('topic')}}}{extra}\par\vspace{{0.8\baselineskip}}}}}}\par}}
\vspace{{2\baselineskip}}
{student_heading}\par\medskip
{signature(student)}
\vfill
{{\centering {e('city')} {e('year')}\par}}
\end{{titlepage}}\ldebodyspacing\setcounter{{page}}{{2}}"""
