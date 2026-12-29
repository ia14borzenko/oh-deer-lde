"""Вставка исходного текста LDE в поле абзаца: ссылки и цитаты становятся вставками, а не текстом.

    toolchain/venv/bin/python tests/ui/test_paste_source.py

Было (обращение агента, 02.11.2026): после вставки исходника в поле Studio сохраняла \\@tab:… и \\[@…] —
ссылки печатались текстом.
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


PARA = "Рассчитанная по формуле @eq:k"
PASTE = "Код `C{j} A*B*C @fig:afc`. См. рисунок @fig:afc и [@ivanov2020], а не @fig:nope и {x} за $5."

with tempfile.TemporaryDirectory(prefix="lde-ui-paste-") as td:
    root = Path(td) / "r"
    subprocess.run([str(REPO / "bin" / "lde"), "init", str(root)], capture_output=True, check=True)
    f = root / "text" / "02-model.md"
    links = "Формула $a+b$ и текст. См. таблицу @tab:params и источники [@ivanov2020; @horowitz2014, с. 45] и [@ivanov2020]."
    f.write_text(f.read_text(encoding="utf-8").replace(PARA, PARA + " " + links), encoding="utf-8")
    blk = next(b for b in Project(root).blocks if b.kind == "para" and b.src.startswith(PARA))
    st = StudioServer(str(root), str(Path(td) / "cfg"))
    c = None
    try:
        c = Chrome(st.url)
        c.wait("document.querySelector('#build-state').innerText.includes('обновлён')", 120, "сборка")
        c.eval(f"openElement({json.dumps(blk.uid)})")
        c.wait("document.querySelector('#panel .chips .chip')", 10, "редактор абзаца")
        n0 = c.eval("document.querySelectorAll('#panel .chips .chip').length")
        c.click("#panel .chips", 0.99, 0.9)
        c.eval("placeEnd(document.querySelector('#panel .chips'))")
        c.eval("(() => { const dt = new DataTransfer(); dt.setData('text/plain', ' ' + " + json.dumps(PASTE) + ");"
               " document.querySelector('#panel .chips').dispatchEvent(new ClipboardEvent('paste', {clipboardData: dt, bubbles: true, cancelable: true})); })()")
        c.wait(f"document.querySelectorAll('#panel .chips .chip').length >= {n0 + 2}", 10, "чипы из вставки")
        step("ссылка и цитата из вставки — чипы", c.eval(f"document.querySelectorAll('#panel .chips .chip').length") == n0 + 2)
        step("остальное — текстом", c.eval("document.querySelector('#panel .chips').textContent.includes('а не @fig:nope и {x} за $5.')"))
        c.click("#save-btn")
        t0 = time.time()
        while "за \\$5" not in f.read_text(encoding="utf-8") and time.time() - t0 < 20:
            time.sleep(0.2)
        src = next(b for b in Project(root).blocks if b.kind == "para" and b.src.startswith(PARA)).src
        step("изначальные ссылка на таблицу, составная и одиночная цитаты сохранены без экранирования",
             links in src and src.startswith(blk.src), src)
        step("в файле: @fig:afc и [@ivanov2020] — вставки", "рисунок @fig:afc и [@ivanov2020]" in src, src[-160:])
        step("код в обратных кавычках не получает экранирование и чипы", "`C{j} A*B*C @fig:afc`" in src, src[-155:])
        step("в файле: несуществующее — экранировано", "\\@fig:nope и \\{x\\} за \\$5." in src, src[-160:])
        step("ошибок JS нет", not c.errors, str(c.errors))
    finally:
        if c:
            c.close()
        st.close()

print("ИТОГ:", "все проверки пройдены" if ok else "есть провалы")
sys.exit(0 if ok else 1)
