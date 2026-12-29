"""Studio → ⚙ «Настройки документа» для тезисов (профиль fmath-2026, Р41): профиль в списке «Оформление»,
шапка — свои реквизиты (многострочные — полем в несколько строк), правка сохраняется в lde.toml и PDF;
смена профиля меняет поля реквизитов, абзац и состав по умолчанию.

    toolchain/venv/bin/python tests/ui/test_settings_profile.py
"""
import subprocess
import sys
import tempfile
import time
import tomllib
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "tests" / "ui"))
from cdp import Chrome, StudioServer  # noqa: E402

ok = True


def step(name, cond, detail=""):
    global ok
    print(("PASS " if cond else "FAIL ") + name + ("" if cond else f" — {detail}"))
    ok = ok and bool(cond)


def open_settings(c):
    c.click("#settings-btn")
    c.wait("document.querySelector('#dialog #set-fields') && document.querySelectorAll('#dialog #set-fields .field').length", 10,
           "окно настроек")


with tempfile.TemporaryDirectory(prefix="lde-ui-fmath-") as td:
    td = Path(td)
    root = td / "abs"
    subprocess.run([str(REPO / "bin" / "lde"), "init", str(root), "--template", "fmath"], capture_output=True, check=True)
    st = StudioServer(str(root), str(td / "cfg"))
    c = None
    try:
        c = Chrome(st.url)
        c.wait("document.querySelector('#build-state').innerText.includes('обновлён')", 180, "сборка")
        open_settings(c)
        sel = c.eval("document.querySelector('#dialog select').value")
        opts = c.eval("[...document.querySelector('#dialog select').options].map(o => o.value)")
        step("«Оформление»: профиль тезисов в списке и выбран", sel == "fmath-2026" and "gost-7.32" in opts, (sel, opts))
        lbl = c.eval("document.querySelector('#set-title-lbl').textContent")
        step("блок реквизитов называется «Шапка», не «Титульный лист»", lbl.startswith("Шапка"), lbl)
        para = c.eval("document.querySelector('#set-paragraph').textContent")
        step("абзац — по правилам форума (12 pt, поля 2 см)", "12 pt" in para and "2 см" in para, para)
        keys = c.eval("[...document.querySelectorAll('#set-fields [data-key]')].map(e => e.dataset.key + ':' + e.tagName)")
        step("реквизиты шапки: УДК, название, авторы, аннотация, ключевые слова — на двух языках",
             {"udc:INPUT", "topic:INPUT", "authors:TEXTAREA", "abstract:TEXTAREA", "keywords:INPUT",
              "topic_en:INPUT", "abstract_en:TEXTAREA", "keywords_en:INPUT"} <= set(keys), keys)
        val = c.eval("document.querySelector('#set-fields [data-key=authors]').value")
        step("многострочное поле показывает строки из lde.toml", "А.Б. Иванов*\nстудент" in val, repr(val))
        # правка ключевых слов → lde.toml и PDF
        c.eval("{ const i = document.querySelector('#set-fields [data-key=keywords]'); i.value = i.value + ', метод прогонки'; }")
        pdf = next((root / "out").glob("*.pdf"))
        mt = pdf.stat().st_mtime
        c.eval("[...document.querySelectorAll('#dialog button')].find(b => b.textContent === 'Сохранить').click()")
        c.wait("[...document.querySelectorAll('.toast')].some(t => t.textContent.includes('Настройки сохранены'))", 10, "сохранено")
        cfg = tomllib.loads((root / "lde.toml").read_text(encoding="utf-8"))
        step("lde.toml: ключевые слова дописаны, профиль и многострочные поля целы",
             cfg["title"]["keywords"].endswith("метод прогонки") and cfg["document"]["profile"] == "fmath-2026"
             and cfg["title"]["authors"].strip().splitlines() == ["А.Б. Иванов*", "студент гр. 1234"], cfg["title"])
        t0 = time.time()
        while pdf.stat().st_mtime == mt and time.time() - t0 < 120:
            time.sleep(0.5)
        import pymupdf
        txt = pymupdf.open(str(pdf))[0].get_text()
        step("PDF пересобран: новые ключевые слова в шапке", "метод прогонки" in " ".join(txt.split()), txt[:300])
        # смена профиля в окне: поля и состав меняются сразу (без сохранения)
        open_settings(c)
        c.eval("{ const s = document.querySelector('#dialog select'); s.value = 'gost-7.32'; s.dispatchEvent(new Event('change')); }")
        keys = c.eval("[...document.querySelectorAll('#set-fields [data-key]')].map(e => e.dataset.key)")
        lbl = c.eval("document.querySelector('#set-title-lbl').textContent")
        step("ГОСТ-профиль: поля титульного листа (организация, исполнитель), «Титульный лист»",
             "org" in keys and "author" in keys and "abstract" not in keys and lbl == "Титульный лист", (keys, lbl))
        c.eval("{ const s = document.querySelector('#dialog select'); s.value = 'fmath-2026'; s.dispatchEvent(new Event('change')); }")
        toc = c.eval("[...document.querySelectorAll('#dialog label.check')].find(l => l.textContent.startsWith('Содержание')).querySelector('input').checked")
        kw = c.eval("document.querySelector('#set-fields [data-key=keywords]').value")
        step("обратно на тезисы: содержание снято (состав профиля), набранное в полях не потеряно",
             toc is False and kw.endswith("метод прогонки"), (toc, kw))
        c.eval("[...document.querySelectorAll('#dialog button')].find(b => b.textContent === 'Отмена').click()")
        step("ошибок JS нет", not c.errors, str(c.errors))
    finally:
        if c:
            c.close()
        st.close()

print("ИТОГ:", "все проверки пройдены" if ok else "есть провалы")
sys.exit(0 if ok else 1)
