"""lde import-project: перенос документа из другого проекта LDE (обращение агента 01.11.2026).

    toolchain/venv/bin/python tests/test_import_project.py
"""
import subprocess
import sys
import tempfile
import tomllib
from pathlib import Path
from unittest.mock import patch

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO))
from lde.project_import import import_project  # noqa: E402
LDE = str(REPO / "bin" / "lde")
ok = True


def run(*a):
    return subprocess.run([LDE, *a], capture_output=True, text=True, timeout=900)


def step(name, cond, detail=""):
    global ok
    print(("PASS " if cond else "FAIL ") + name + (f" — {detail}" if detail and not cond else ""))
    ok = ok and bool(cond)


def log(root):
    return subprocess.run(["git", "log", "--format=%s"], cwd=root, capture_output=True, text=True).stdout.splitlines()


with tempfile.TemporaryDirectory(prefix="lde-imp-") as td:
    a, b = Path(td) / "a", Path(td) / "old"
    run("init", str(a), "--no-build")
    run("init", str(b), "--no-build")
    # у «старого» проекта — своя величина, источник, сокращение, расчёт и рисунок
    (b / "quantities.toml").write_text((b / "quantities.toml").read_text(encoding="utf-8") +
                                       '\n["R_ц"]\nmeaning = "дальность до цели"\nunit = "м"\n', encoding="utf-8")
    (b / "abbreviations.toml").write_text((b / "abbreviations.toml").read_text(encoding="utf-8") + '"РЛС" = "радиолокатор"\n', encoding="utf-8")
    (b / "refs.bib").write_text((b / "refs.bib").read_text(encoding="utf-8") +
                                "\n@book{cumming2005,\n  author = {Cumming, I. G.},\n  title = {Digital Processing},\n  year = {2005}\n}\n", encoding="utf-8")
    (b / "calc" / "rng").mkdir()
    (b / "calc" / "rng" / "calc.toml").write_text('title = "Дальность"\nscript = "s.py"\n[values]\nR = { unit = "м" }\n', encoding="utf-8")
    (b / "calc" / "rng" / "s.py").write_text("import lde_calc\nlde_calc.save_values(R=1150.0)\n", encoding="utf-8")
    (b / "text" / "04-rsa.md").write_text("# РЛС {#sec:rsa}\n\nДальность {R_ц} = {=rng.R} по [@cumming2005].\n", encoding="utf-8")
    run("update", "-C", str(b))
    run("save", "-m", "старый проект", "-C", str(b))

    r = run("import-project", str(b), "-C", str(a))
    step("добавление: перенесено", r.returncode == 0 and "документ «old»" in r.stdout, r.stdout + r.stderr)
    step("тексты — в documents/old", (a / "documents" / "old" / "04-rsa.md").exists())
    q = (a / "quantities.toml").read_text(encoding="utf-8")
    step("база слита: величина, сокращение, источник, расчёт", "R_ц" in q and "РЛС" in (a / "abbreviations.toml").read_text(encoding="utf-8")
         and "cumming2005" in (a / "refs.bib").read_text(encoding="utf-8") and (a / "calc" / "rng" / "s.py").exists())
    step("совпадающее не задвоено", q.count('["f_ср"]') == 1 and (a / "refs.bib").read_text(encoding="utf-8").count("ivanov2020,") == 1)
    step("одна точка в истории", log(a)[0].startswith("Импорт документа"), log(a)[:2])
    r = run("check", "-D", "old", "-C", str(a))
    step("lde -D old check: ссылки и вставки связаны", "ошибок 0" in r.stdout or "Замечаний нет" in r.stdout, r.stdout)
    r = run("-D", "old", "build", "-C", str(a))
    step("lde -D old build", r.returncode == 0 and (a / "out" / "old.pdf").exists(), r.stdout + r.stderr)
    r = run("check", "-C", str(a))
    step("основной документ не пострадал", "ошибок 0" in r.stdout or "Замечаний нет" in r.stdout, r.stdout)
    r = run("import-project", str(b), "-C", str(a))
    step("повтор: документ уже есть — отказ", r.returncode != 0 and "уже есть" in r.stderr, r.stdout + r.stderr)
    # расхождение базы — отказ, ничего не тронуто
    (b / "quantities.toml").write_text((b / "quantities.toml").read_text(encoding="utf-8").replace("дальность до цели", "другое"), encoding="utf-8")
    head = log(a)[0]
    r = run("import-project", str(b), "--as", "old2", "-C", str(a))
    step("конфликт величины — отказ со списком", r.returncode != 0 and "R_ц" in r.stderr and log(a)[0] == head, r.stderr)
    step("при отказе документ не создан", not (a / "documents" / "old2").exists())
    run("undo", "-C", str(a))
    step("lde undo убирает импорт", not (a / "documents" / "old").exists() and "R_ц" not in (a / "quantities.toml").read_text(encoding="utf-8"))

    # При ошибке исходника и при сбое копирования/коммита сохраняем рабочее дерево.
    config = (b / "lde.toml").read_text()
    before = log(a)
    sentinel = a / "text" / "02-model.md"
    original = sentinel.read_bytes()
    (b / "lde.toml").write_text('[document]\nfiles = ["text/missing.md"]\n')
    r = import_project(a, b)
    step("нет файла раздела: база, документы и история не изменены",
         not r["ok"] and not (a / "documents/old").exists() and "R_ц" not in (a / "quantities.toml").read_text()
         and log(a) == before)
    r = import_project(a, b, replace=True)
    step("замена неполным проектом отклонена", not r["ok"] and sentinel.read_bytes() == original and log(a) == before)
    (b / "lde.toml").write_text(config)
    for fn in ("shutil.copytree", "gitops.commit"):
        with patch("lde.project_import." + fn, side_effect=OSError("сбой")):
            r = import_project(a, b, replace=True)
        step(f"сбой {fn}: сохранены прежние файлы и история",
             not r["ok"] and sentinel.read_bytes() == original and not (a / "text/04-rsa.md").exists()
             and log(a) == before and not subprocess.check_output(["git", "status", "--porcelain"], cwd=a))
    child = b / "nested"
    child.mkdir()
    (child / "lde.toml").write_text("[document]\n")
    step("отказ от замены вложенным проектом", not import_project(b, child, replace=True)["ok"]
         and (child / "lde.toml").is_file())
    (child / "lde.toml").unlink()
    child.rmdir()
    (b / "lde.toml").write_text('[document]\nfiles = ["text/04-rsa.md", "text/02-model.md"]\n')
    r = import_project(a, b, key="ordered")
    cfg = tomllib.loads((a / "documents/ordered/document.toml").read_text())
    step("импорт сохраняет явный порядок разделов", r["ok"] and cfg["document"]["files"] ==
         ["documents/ordered/04-rsa.md", "documents/ordered/02-model.md"])
    run("undo", "-C", str(a))
    (b / "lde.toml").write_text(config)

    # замена: шаблон уходит, проект — как источник
    r = run("import-project", str(b), "--replace", "-C", str(a))
    step("замена: выполнено", r.returncode == 0, r.stdout + r.stderr)
    step("замена: тексты источника, шаблон ушёл", (a / "text" / "04-rsa.md").exists() and (a / ".git").exists())
    r = run("build", "-C", str(a))
    step("замена: проект собирается", r.returncode == 0, r.stdout + r.stderr)
    r = run("undo", "-C", str(a))
    step("отмена замены возвращает прежний проект", r.returncode == 0 and sentinel.read_bytes() == original
         and not (a / "text/04-rsa.md").exists() and "R_ц" not in (a / "quantities.toml").read_text())

print("ИТОГ:", "все проверки пройдены" if ok else "есть провалы")
sys.exit(0 if ok else 1)
