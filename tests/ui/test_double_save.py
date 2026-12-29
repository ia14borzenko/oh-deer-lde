"""Панель правки блока: «Сохранить» несколько раз подряд, не закрывая панель, и настоящая правка извне.

    toolchain/venv/bin/python tests/ui/test_double_save.py

Было: второе «Сохранить» отправляло исходник блока до первого сохранения, сервер принимал собственную
правку Studio за правку извне, а набранное после первого сохранения оставалось только скопировать.
"""
import json
import subprocess
import sys
import tempfile
import time
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "tests" / "ui"))
sys.path.insert(0, str(REPO))
from cdp import Chrome, StudioServer  # noqa: E402
from lde.project import Project  # noqa: E402

ok = True


def step(name, cond, detail=""):
    global ok
    print(("PASS " if cond else "FAIL ") + name + ("" if cond else f" — {detail}"))
    ok = ok and bool(cond)


def wait_file(f, text, sec=20):
    t0 = time.time()
    while time.time() - t0 < sec:
        if text in f.read_text(encoding="utf-8"):
            return True
        time.sleep(0.2)
    return False


DLG = "!document.querySelector('#dialog-wrap').hidden && document.querySelector('#dialog h2').textContent.includes('изменился снаружи')"
PARA = "Рассчитанная по формуле @eq:k"

with tempfile.TemporaryDirectory(prefix="lde-ui-dsave-") as td:
    root = Path(td) / "r"
    subprocess.run([str(REPO / "bin" / "lde"), "init", str(root)], capture_output=True, check=True)
    f = root / "text" / "02-model.md"
    csv = root / "values.csv"
    csv.write_text("Частота;Значение\n1;2,5\n", encoding="utf-8")
    file_attrs = "{#tab:csv file=values.csv sep=; widths=1,2}"
    f.write_text(f.read_text(encoding="utf-8").replace("{#tab:params}", "{#tab:params widths=4,3,2}")
                 .replace("|---|---|---|", "|---|:---:|---:|") + "\n: Измерения " + file_attrs + "\n", encoding="utf-8")
    p0 = Project(root)
    blk = next(b for b in p0.blocks if b.kind == "para" and b.src.startswith(PARA))
    tab = next(b for b in p0.blocks if b.kind == "table" and not b.attrs.get("file"))
    external = next(b for b in p0.blocks if b.label == "tab:csv")
    frm = next(b for b in p0.blocks if b.kind == "formula" and b.label)
    st = StudioServer(str(root), str(Path(td) / "cfg"))
    c = None
    try:
        c = Chrome(st.url)
        c.wait("document.querySelector('#build-state').innerText.includes('обновлён')", 120, "сборка")

        def typ(text):
            c.click("#panel .chips", 0.99, 0.9)
            c.eval("placeEnd(document.querySelector('#panel .chips'))")
            c.keys(text)
            time.sleep(0.2)

        # ---- абзац: три сохранения подряд, панель не закрывается
        c.eval(f"openElement({json.dumps(blk.uid)})")
        c.wait("document.querySelector('#panel .chips .chip')", 10, "редактор абзаца")
        typ(" Первое.")
        c.click("#save-btn")
        step("первое «Сохранить» записано", wait_file(f, "Первое."))
        typ(" Второе.")
        c.click("#save-btn")
        step("второе «Сохранить» записано без закрытия панели", wait_file(f, "Первое. Второе."), f.read_text(encoding="utf-8")[-300:])
        step("окна «Элемент изменился снаружи» нет", not c.eval(DLG))
        step("панель осталась открытой с набранным текстом",
             c.eval("!document.querySelector('#panel').hidden && document.querySelector('#panel .chips').textContent.includes('Второе.')"))
        typ(" Третье.")
        c.eval("document.querySelector('#save-btn').click(); document.querySelector('#save-btn').click()")
        step("двойной щелчок по «Сохранить» — без конфликта", wait_file(f, "Второе. Третье.") and not c.eval(DLG))
        time.sleep(0.6)
        c.click("#save-btn")
        time.sleep(0.6)
        step("«Сохранить» без правок — «Без изменений», не конфликт",
             not c.eval(DLG) and c.eval("[...document.querySelectorAll('.toast')].some(t => t.textContent.includes('Без изменений'))"))
        src = next(b for b in Project(root).blocks if b.kind == "para" and b.src.startswith(PARA)).src
        step("вставки абзаца целы, текст один раз", src.count("Первое.") == 1 and src.count("@eq:k") == blk.src.count("@eq:k"), src)

        # Задержать только ответ сервера. Набор идёт после записи на диск, но до вызова saved().
        def pending_save(text):
            c.eval("""window.savedFetch = window.fetch; window.finishSave = null;
                      window.fetch = async (...args) => {
                        const r = await window.savedFetch(...args);
                        if (args[0] === '/api/element/save') await new Promise(resolve => window.finishSave = resolve);
                        return r;
                      }""")
            typ(text)
            c.click("#save-btn")
            c.wait("window.finishSave", 10)

        pending_save(" До ответа.")
        typ(" Новая правка.")
        c.eval("window.fetch = window.savedFetch; window.finishSave()")
        c.wait("!S.saving", 5)
        step("запоздавший ответ не сбрасывает признак несохранённого текста",
             c.eval("S.dirty") and "Новая правка" not in f.read_text(encoding="utf-8"))
        c.click("#save-btn")
        c.wait("!S.saving && !S.dirty", 10)
        step("следующее сохранение использует новую базу", wait_file(f, "До ответа. Новая правка.") and not c.eval(DLG))
        pending_save(" Первая запись.")
        typ(" Вторая запись.")
        c.click("#save-btn")
        c.eval("window.fetch = window.savedFetch; window.finishSave()")
        c.wait("!S.saving && !S.dirty", 10)
        step("новая версия из очереди записывается один раз",
             f.read_text(encoding="utf-8").count("Первая запись. Вторая запись.") == 1 and not c.eval(DLG))

        # ---- настоящая правка извне: набранное не теряется
        f.write_text(f.read_text(encoding="utf-8").replace("Первое.", "Первое (агент)."), encoding="utf-8")
        time.sleep(1.5)
        typ(" Четвёртое.")
        c.click("#save-btn")
        c.wait(DLG, 10, "окно конфликта")
        step("правка извне — окно с двумя вариантами", c.eval("document.querySelector('#dialog .diff.old').textContent.includes('(агент)') && document.querySelector('#cf-mine').value.includes('Четвёртое.')"))
        step("в файле пока вариант агента", "Четвёртое" not in f.read_text(encoding="utf-8"))
        c.eval("for (let i = 0; i < 10; i++) toast('Сохранено — обновляю PDF')")
        step("уведомления не перекрывают кнопки выбора при конфликте",
             c.eval("(() => { const b = document.querySelector('#cf-back'), r = b.getBoundingClientRect(); "
                    "return document.elementFromPoint(r.x + r.width / 2, r.y + r.height / 2) === b; })()"))
        c.click("#cf-back")
        step("«Вернуться к правке»: текст в панели на месте",
             c.eval("document.querySelector('#dialog-wrap').hidden && document.querySelector('#panel .chips').textContent.includes('Четвёртое.')"))
        c.click("#save-btn")
        c.wait(DLG, 10, "окно конфликта повторно")
        c.click("#cf-over")
        step("«Записать мой вариант» — в файле мой текст", wait_file(f, "Четвёртое."))
        c.wait("document.querySelector('#dialog-wrap').hidden", 5, "окно закрыто")
        typ(" Пятое.")
        c.click("#save-btn")
        step("после этого снова сохраняется подряд", wait_file(f, "Четвёртое. Пятое.") and not c.eval(DLG))
        log = subprocess.run(["git", "log", "--format=%s", "-8"], cwd=root, capture_output=True, text=True).stdout
        step("правка извне — отдельной точкой в истории (можно вернуть)", "Изменения вне Studio" in log, log)

        # ---- исходный текст элемента: два сохранения; разбили на два абзаца — панель открыта заново
        c.eval("sourceMode(S.cur)")
        c.eval("(() => { const t = document.querySelector('#panel textarea'); t.value += ' Шестое.'; t.dispatchEvent(new Event('input')); })()")
        c.click("#save-btn")
        step("исходный текст: первое сохранение", wait_file(f, "Шестое."))
        c.eval("(() => { const t = document.querySelector('#panel textarea'); t.value += '\\n\\nОтдельный абзац седьмой.'; t.dispatchEvent(new Event('input')); })()")
        c.eval("document.querySelector('#save-btn').click(); document.querySelector('#save-btn').click()")
        step("исходный текст: двойной щелчок при разбиении на два блока", wait_file(f, "Отдельный абзац седьмой.") and not c.eval(DLG))
        c.wait("document.querySelector('#panel .chips') && !document.querySelector('#panel .chips').textContent.includes('седьмой')", 10, "панель открыта заново на первом абзаце")
        c.wait("!S.saving", 10)
        step("повторный щелчок не дублирует новый абзац", f.read_text(encoding="utf-8").count("Отдельный абзац седьмой.") == 1)
        typ(" Восьмое.")
        c.click("#save-btn")
        step("после разбиения сохранение не дублирует второй абзац",
             wait_file(f, "Восьмое.") and f.read_text(encoding="utf-8").count("Отдельный абзац седьмой.") == 1)

        # ---- таблица и формула: два сохранения подряд
        c.eval(f"S.dirty = false; openElement({json.dumps(tab.uid)})")
        c.wait("document.querySelector('#panel .grid td .chips')", 10, "редактор таблицы")
        for word in ("Альфа", "Бета"):
            c.click("#panel .grid tr:last-child td:last-child .chips", 0.9, 0.5)
            c.keys(" " + word)
            time.sleep(0.2)
            c.click("#save-btn")
            step(f"таблица: сохранение «{word}»", wait_file(f, word) and not c.eval(DLG))
        edited = next(b for b in Project(root).blocks if b.label == tab.label)
        step("повторная правка таблицы сохраняет ширины и выравнивание",
             edited.attrs.get("widths") == "4,3,2" and edited.aligns == ["l", "c", "r"], edited.src)
        c.wait("!S.saving", 10)
        c.eval(f"openElement({json.dumps(external.uid)})")
        c.wait("S.cur.file_src && document.querySelector('#panel .chips')", 10)
        step("у таблицы из CSV доступна только подпись", c.eval("!document.querySelector('#panel .grid')"))
        typ(" из файла")
        c.click("#save-btn")
        c.wait("!S.saving", 10)
        edited = next(b for b in Project(root).blocks if b.label == external.label)
        step("правка подписи CSV сохраняет путь, разделитель и ширины без добавления строк",
             edited.src == ": Измерения из файла " + file_attrs, edited.src)
        c.eval(f"S.dirty = false; openElement({json.dumps(frm.uid)})")
        c.wait("document.querySelector('#panel math-field')", 10, "редактор формулы")
        for n, add in enumerate(("+1", "+2")):
            c.eval(f"(() => {{ const m = document.querySelector('#panel math-field'); m.focus(); m.executeCommand('moveToMathfieldEnd'); m.insert({json.dumps(add)}); m.dispatchEvent(new Event('input', {{bubbles: true}})); }})()")
            time.sleep(0.3)
            c.click("#save-btn")
            want = "+1+2" if n else "+1"
            t0 = time.time()
            got = ""
            while time.time() - t0 < 15:
                got = next(b for b in Project(root).blocks if b.label == frm.label).math.replace(" ", "")
                if got.endswith(want):
                    break
                time.sleep(0.2)
            step(f"формула: сохранение «{add}»", got.endswith(want) and not c.eval(DLG), got)
        step("ошибок JS нет", not c.errors, str(c.errors))
    finally:
        if c:
            c.close()
        st.close()

print("ИТОГ:", "все проверки пройдены" if ok else "есть провалы")
sys.exit(0 if ok else 1)
