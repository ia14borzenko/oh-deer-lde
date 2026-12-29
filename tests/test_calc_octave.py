"""Расчёт на Octave/MATLAB: script = "main.m" в calc.toml (обращение агента 03.11.2026).

    toolchain/venv/bin/python tests/test_calc_octave.py

Параметры — lde_params(), график — print(gcf, lde_out(...)), числа — lde_save_values() с полной
точностью (jsonencode Octave обнуляет числа < 1e-15), функции — в отдельных .m-файлах рядом;
числа и рисунок — в PDF, листинг программы — прямо из файла расчёта.
"""
import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
LDE = str(REPO / "bin" / "lde")
ok = True


def run(*a):
    return subprocess.run([LDE, *a], capture_output=True, text=True, timeout=900)


def step(name, cond, detail=""):
    global ok
    print(("PASS " if cond else "FAIL ") + name + (f" — {detail}" if detail and not cond else ""))
    ok = ok and bool(cond)


if not (shutil.which("octave-cli") or shutil.which("octave")):
    print("SKIP: нет octave-cli")
    sys.exit(0)

with tempfile.TemporaryDirectory(prefix="lde-oct-") as td:
    root = Path(td) / "r"
    run("init", str(root), "--no-build")
    d = root / "calc" / "slau"
    d.mkdir(parents=True)
    (d / "calc.toml").write_text('title = "СЛАУ (Octave)"\nscript = "main.m"\noutputs = ["err.png", "values.json"]\n'
                                 '[params]\nN = { value = 6, title = "Порядок" }\n'
                                 '[values]\n"real.t_inv" = { unit = "с", title = "Время" }\n', encoding="utf-8")
    (d / "cramer.m").write_text("function x = cramer(A, b)\n  n = size(A, 1); x = zeros(n, 1); d = det(A);\n"
                                "  for i = 1:n\n    Ai = A; Ai(:, i) = b; x(i) = det(Ai) / d;\n  end\nend\n", encoding="utf-8")
    (d / "main.m").write_text("p = lde_params();\nN = p.N;\nA = magic(N) + eye(N) * N;\nb = (1:N)';\n"
                              "x = cramer(A, b);\nres = norm(A * x - b);\n"
                              "plot(1:N, x, 'o-'); xlabel('i'); ylabel('x_i');\n"
                              "print(gcf, lde_out('err.png'), '-dpng', '-r100');\n"
                              "s.t_inv = 0.376089; s.tiny = 1e-20;\n"
                              "lde_save_values('N', N, 'x1', x(1), 'real', s, 'res', res);\n"
                              "lde_save_values('note', sprintf('строка\\nвторая\\t\"тест\"'), 'matrix', [1 2; 3 4]);\n", encoding="utf-8")
    f = root / "text" / "02-model.md"
    f.write_text(f.read_text(encoding="utf-8") + "\n\nПорядок {=slau.N -}, время {=slau.real.t_inv}, x₁ = {=slau.x1 .4}.\n\n"
                 "![Решение](calc/slau/out/err.png){#fig:oct width=0.6}\n\nРисунок @fig:oct.\n\n"
                 "```matlab file=calc/slau/main.m\n```\n", encoding="utf-8")
    r = run("update", "-C", str(root))
    step("lde update: расчёт на Octave выполнен", r.returncode == 0, r.stdout + r.stderr)
    vals = json.loads((d / "out" / "values.json").read_text(encoding="utf-8")) if (d / "out" / "values.json").exists() else {}
    step("числа: целые, вложенные, малые — без потерь", vals.get("N") == 6 and vals.get("real", {}).get("tiny") == 1e-20
         and abs(vals["real"]["t_inv"] - 0.376089) < 1e-12, vals)
    step("повторная запись сохраняет матрицу и экранирует строку", vals.get("matrix") == [[1, 2], [3, 4]]
         and vals.get("note") == 'строка\nвторая\t"тест"', vals)
    step("рисунок создан", (d / "out" / "err.png").stat().st_size > 1000 if (d / "out" / "err.png").exists() else False)
    r = run("status", "-C", str(root))
    step("lde status: всё актуально", "Всё актуально" in r.stdout, r.stdout)
    r = run("build", "-C", str(root))
    step("PDF собран", r.returncode == 0, r.stdout + r.stderr)
    import pymupdf
    import re
    t = re.sub(r"\s+", " ", "".join(p.get_text() for p in pymupdf.open(str(root / "out" / "report.pdf"))).replace("\u00a0", " "))
    step("в PDF — числа расчёта и листинг из файла", "376,1 мс" in t and "Порядок 6" in t and "lde_params()" in t, t[t.find("Порядок") - 50:t.find("Порядок") + 200])
    # правка параметра → устарело → пересчёт
    (d / "calc.toml").write_text((d / "calc.toml").read_text(encoding="utf-8").replace("value = 6", "value = 7"), encoding="utf-8")
    r = run("status", "-C", str(root))
    step("смена параметра — расчёт устарел", "Всё актуально" not in r.stdout, r.stdout)
    run("update", "-C", str(root))
    vals = json.loads((d / "out" / "values.json").read_text(encoding="utf-8"))
    step("после пересчёта — новое значение", vals.get("N") == 7, vals)
    # ошибка в скрипте — понятное сообщение, прежние выходы на месте
    (d / "main.m").write_text("p = lde_params();\nerror('нет данных для N = %d', p.N);\n", encoding="utf-8")
    r = run("update", "-C", str(root))
    step("ошибка Octave — в сообщении, выходы прежние", "нет данных для N = 7" in r.stdout + r.stderr
         and (d / "out" / "values.json").exists(), r.stdout + r.stderr)

print("ИТОГ:", "все проверки пройдены" if ok else "есть провалы")
sys.exit(0 if ok else 1)
