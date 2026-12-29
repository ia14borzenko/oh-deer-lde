# Templates and profiles

A *profile* (`[document] profile` in `lde.toml`) decides how a document is laid out: page, fonts,
title page or header, structural headings, bibliography, what `lde check` and the DOCX self-check
expect. A *template* is an example project created by `lde init`.

| Template | Command | Profile | What it is |
|---|---|---|---|
| report (default) | `lde init <folder>` | `gost-7.32` | research report per GOST 7.32-2017 |
| fmath | `lde init <folder> --template fmath` | `fmath-2026` | conference abstract (тезисы доклада), see below |

Another profile, `guap`, is a university title page for reports; switch to it in Studio (⚙ → «Оформление»).
For a department's abstract form, put the following optional fields in the existing sections in `lde.toml`.

```toml
[document]
profile = "guap"
margins_mm = [25, 15, 15, 15]  # left, right, top, bottom
page_number = "right"
hyphenation = false

[title]
ministry = "Министерство науки и высшего образования Российской Федерации"
org_full = "Федеральное государственное автономное образовательное учреждение высшего образования;Санкт-Петербургский государственный университет аэрокосмического приборостроения"
discipline = "Радиотехнические цепи и сигналы"
direction_code = "11.03.01"
direction_name = "Радиотехника"
profile_name = "Радиотехнические системы"
author_instrumental = "И. И. Ивановым"
```

A semicolon in `org_full` starts a new line. The separate fields `direction_code` and `direction_name`
take precedence over the combined `direction`. The same applies to `profile_code`, `profile_name` and
`profile` under `[title]`. Supply `author_instrumental` for the wording «Работа выполнена студентом…».
Otherwise LDE uses `author` with «Работу выполнил». With `[document] title_page = false` the first
page is numbered and both formats omit the cover. The `lde docx` command reports the page counts
of the PDF and the LibreOffice rendering of the generated Word file. The two formats may paginate differently.

## Conference abstract: `fmath-2026`

Abstracts for the VI International Forum «Mathematical methods and models in high-tech
manufacturing» (St. Petersburg State University of Aerospace Instrumentation, 2 December 2026),
laid out according to the submission rules of the forum's information letter (rules 1–18 and the
sample layout).

```sh
lde init ~/abstracts/heat --template fmath     # example abstract with a calculation, built right away
lde studio ~/abstracts/heat                     # edit; ⚙ → header fields in both languages
lde submit                                      # PDF + DOCX + checks, including the 4–6 page limit
```

What the profile does (PDF and DOCX alike):

| Rule of the letter | Implementation |
|---|---|
| A4, all margins 2 cm, all pages numbered | page geometry; page number at the bottom centre on every page, the first one included |
| Times New Roman 12 pt, 1.5 line spacing, 1.25 cm indent, justified | body text; the PDF uses Word's 1.5 line pitch (20.7 pt) so both have the same page count |
| 4–6 pages | `lde submit` refuses to call the document ready outside 4–6 pages (PDF and the LibreOffice rendering of the DOCX) |
| Russian or English; authors, title, abstract and keywords in both | `[title] lang = "ru"` or `"en"`; the header block is printed in the document language first, then in the other one |
| Title in capitals, no full stop | the title is upper-cased automatically; `lde check` warns about a trailing full stop |
| Sample layout | UDC → authors (`И.О. Фамилия*`, degree) → optional «Научный руководитель» → affiliation in italics → TITLE (bold, centred) → abstract → **Ключевые слова**: … ; the same in English |
| «Библиографический список» at the end, in citation order, GOST R 7.0.100 | heading as required; numbers at the margin, text after a tab, short entry style of the sample (`Саати Т., Кернс К. Аналитическое планирование. М.: Радио и связь, 1991. 224 с.`) |
| Tables made with Word, not pictures | LDE tables are native Word tables |
| Short inline expressions typed with Word fonts and formatting | in the DOCX, simple inline math (letters, sub/superscripts, brackets, functions) becomes plain italic text with sub/superscripts; complex inline math stays a Word equation and is listed in the report |
| Display formulas in MathType | not possible to generate: display formulas are Word (OMML) equations; convert them in Word with *MathType → Convert Equations*. `lde submit` reminds about it |
| File name `Фамилия_ИО_тезисы[_2]` | `[document] name`; `lde check` reminds if it does not follow the pattern |

Header fields (`[title]` in `lde.toml`, or Studio ⚙): `udc`, `lang`, `topic` / `topic_en` (title),
`authors` / `authors_en` (one line per printed line: `А.Б. Иванов*`, then the degree), `supervisor` /
`supervisor_en` (optional), `affiliation` / `affiliation_en` (`*Организация`, `**…`), `abstract` /
`abstract_en`, `keywords` / `keywords_en`. Multi-line fields are TOML multi-line strings (`"""…"""`).

Things the letter does not specify keep LDE defaults: figure and table captions «Рисунок 1 — …»,
«Таблица 1 — …», equation numbers in parentheses on the right, section headings (if any) bold with a
paragraph indent and an empty line before them, page numbers at the bottom centre.
