"""Перенос документа из другого проекта LDE (lde import-project) — одной точкой в истории (lde undo).

    lde import-project ~/Documents/LDE/old            # документ old — ещё одним документом проекта
    lde import-project ~/Documents/LDE/old --as vkr   # … с ключом vkr
    lde import-project ~/Documents/LDE/old --replace  # содержимое проекта заменить на old целиком

Добавление: основной документ источника → documents/<ключ>/ (с его оформлением и титулом), его другие
документы — тоже; общая база (величины, сокращения, источники, расчёты, рисунки, данные, файлы
источников) сливается: совпадающее пропускается, недостающее добавляется, расхождения (тот же ключ или
файл с другим содержимым) — импорт не выполняется, конфликты перечисляются.

Замена: всё содержимое проекта (тексты, документы, база, lde.toml) — как в источнике; история, ссылки
рецензентам (.lde) и out/ проекта остаются. Шаблон lde init так убирается одной командой.
"""
from __future__ import annotations

import filecmp
import re
import shutil
import tempfile
import tomllib
from pathlib import Path

from lde import gitops

BASE_DIRS = ("calc", "figures", "data", "sources", "import")
BASE_TOML = ("quantities.toml", "abbreviations.toml")
SKIP = {".git", ".lde", "out", "__pycache__"}
_BARE = re.compile(r"[A-Za-z0-9_-]+")


def _files(d: Path):
    """Файлы каталога базы (рекурсивно), без служебных; выходы расчётов (calc/*/out) — тоже: они
    актуальны по отпечатку входов, и пересчитывать после переноса не нужно."""
    if not d.is_dir():
        return
    for p in sorted(d.rglob("*")):
        rel = p.relative_to(d)
        if p.is_file() and not ({".git", ".lde", "__pycache__"} & set(rel.parts)) and not p.name.endswith(".pyc"):
            yield p


def _toml(p: Path) -> dict:
    return tomllib.loads(p.read_text(encoding="utf-8")) if p.exists() else {}


def _tv(v) -> str:
    import tomlkit
    return tomlkit.item(v).as_string()


def _tk(k: str) -> str:
    return k if _BARE.fullmatch(k) else _tv(k)


def _bib_entries(p: Path) -> dict[str, str]:
    """BibTeX → {ключ: исходный текст записи}."""
    if not p.exists():
        return {}
    out = {}
    for chunk in re.split(r"(?m)^(?=@)", p.read_text(encoding="utf-8")):
        m = re.match(r"@\w+\s*\{\s*([^,\s]+)\s*,", chunk)
        if m:
            out[m.group(1)] = chunk.strip()
    return out


def _title(root: Path) -> str:
    cfg = _toml(root / "lde.toml")
    return str(cfg.get("title", {}).get("topic") or root.name)


def import_project(dst: Path, src: Path, replace: bool = False, key: str | None = None) -> dict:
    dst, src = Path(dst).resolve(), Path(src).expanduser().resolve()
    if not (src / "lde.toml").is_file():
        return {"ok": False, "error": f"в {src} нет проекта LDE (lde.toml)"}
    if src == dst:
        return {"ok": False, "error": "это тот же проект"}
    if src in dst.parents or dst in src.parents:
        return {"ok": False, "error": "каталоги проектов не должны быть вложены друг в друга"}
    if not (dst / "lde.toml").is_file():
        return {"ok": False, "error": f"в {dst} нет проекта назначения"}
    try:
        name = " ".join(_title(src).splitlines())
        # Область подготовки и резервная копия должны оставаться вне рабочего
        # дерева даже у проектов с собственным .gitignore.
        with tempfile.TemporaryDirectory(prefix=".lde-import-", dir=dst.parent) as tmp:
            stage = Path(tmp)
            if replace:
                return _replace(dst, src, name, stage)
            return _add(dst, src, name, key, stage)
    except (OSError, ValueError, RuntimeError) as e:
        return {"ok": False, "error": f"не удалось перенести проект: {e}"}


def _publish(dst: Path, stage: Path, paths: list[Path], message: str) -> str | None:
    """Все копии готовы. До успешного коммита сохраняем исходные файлы для отката."""
    gitops.ensure_repo(dst)
    gitops.checkpoint_external(dst)
    backup = Path(tempfile.mkdtemp(prefix=".lde-before-import-", dir=dst.parent))
    moved, installed, created = [], [], []
    try:
        for rel in paths:
            target = dst / rel
            if target.exists() or target.is_symlink():
                (backup / rel).parent.mkdir(parents=True, exist_ok=True)
                target.rename(backup / rel)
                moved.append(rel)
            incoming = stage / rel
            if incoming.exists() or incoming.is_symlink():
                missing = []
                parent = target.parent
                while not parent.exists():
                    missing.append(parent)
                    parent = parent.parent
                for directory in reversed(missing):
                    directory.mkdir()
                    created.append(directory)
                incoming.rename(target)
                installed.append(rel)
        h = gitops.commit(dst, message)
    except BaseException:
        # git commit мог завершиться ошибкой после индексации. До импорта
        # рабочее дерево и индекс совпадали с контрольной точкой.
        for rel in reversed(installed):
            (dst / rel).rename(stage / rel)
        for rel in reversed(moved):
            (backup / rel).rename(dst / rel)
        for directory in reversed(created):
            if not any(directory.iterdir()):
                directory.rmdir()
        gitops.git(dst, "add", "-A")
        shutil.rmtree(backup, ignore_errors=True)
        raise
    shutil.rmtree(backup, ignore_errors=True)
    return h


def _replace(dst: Path, src: Path, name: str, stage: Path) -> dict:
    def contents(root):
        return {p.name for p in root.iterdir() if p.name not in SKIP and not p.name.startswith(".git")}

    order = _toml(src / "lde.toml").get("document", {}).get("files")
    for rel in order or []:
        if Path(rel).is_absolute() or src not in (src / rel).resolve().parents or not (src / rel).is_file():
            return {"ok": False, "error": f"нет файла раздела в проекте-источнике: {rel}"}
    # Сбой чтения или заполнение диска не должны уничтожать исходный проект.
    for entry in contents(src):
        item = src / entry
        if item.is_dir() and not item.is_symlink():
            shutil.copytree(item, stage / entry, symlinks=True,
                            ignore=shutil.ignore_patterns(".git", ".lde", "__pycache__", "*.pyc"))
        else:
            shutil.copy2(item, stage / entry, follow_symlinks=False)
    n = sum(1 for f in stage.rglob("*") if f.is_file())
    paths = [Path(k) for k in sorted(contents(dst) | contents(stage))]
    h = _publish(dst, stage, paths, f"Импорт проекта «{name}» с заменой содержимого ({src.name})")
    if not h:
        return {"ok": True, "mode": "replace", "files": n, "commit": None,
                "message": "Содержимое перенесено без изменений отслеживаемых файлов. Новая точка не создана."}
    return {"ok": True, "mode": "replace", "files": n, "commit": h,
            "message": f"Содержимое проекта заменено проектом «{name}»: {n} файлов. Отменить — lde undo."}


def _add(dst: Path, src: Path, name: str, key: str | None, stage: Path) -> dict:
    from lde.cli_more import _translit
    from lde.project import list_documents
    have = {d["key"] for d in list_documents(dst)}
    key = key or _translit(src.name) or "imported"
    if not re.fullmatch(r"[a-z0-9][a-z0-9_\-]{0,40}", key) or key == "main":
        return {"ok": False, "error": f"ключ документа «{key}» — латиницей (a-z, 0-9, _ и -); задайте --as"}
    docs = {"main": key}
    for d in list_documents(src):
        if d["key"] != "main":
            docs[d["key"]] = d["key"]
    conflicts = [f"документ «{k}» уже есть в проекте (задайте --as другой ключ)" for k in sorted(docs.values()) if k in have]

    if key in docs:
        conflicts.append(f"в источнике уже есть дополнительный документ «{key}», задайте другой --as")
    for k in docs.values():
        if k not in have and (dst / "documents" / k).exists():
            conflicts.append(f"каталог documents/{k} уже занят")
    cfg = _toml(src / "lde.toml")
    order = cfg.get("document", {}).get("files")
    texts = [src / f for f in order] if order else sorted((src / "text").glob("*.md"))
    if not texts:
        conflicts.append("в основном документе источника нет файлов разделов")
    for t in texts:
        if not t.is_file() or src not in t.resolve().parents:
            conflicts.append(f"нет файла раздела в проекте-источнике: {t.name}")
    if len({t.name for t in texts}) != len(texts) or any(t.name == "document.toml" for t in texts):
        conflicts.append("имена файлов разделов совпадают при переносе")
    copies: list[tuple[Path, Path]] = []
    for bd in BASE_DIRS:
        for p in _files(src / bd):
            rel = p.relative_to(src)
            q = dst / rel
            if src not in p.resolve().parents or dst not in q.resolve().parents:
                conflicts.append(f"{rel}: путь за пределами проекта")
            elif not q.exists():
                copies.append((p, q))
            elif not filecmp.cmp(p, q, shallow=False) and "out" not in rel.parts:
                conflicts.append(f"{rel}: в проектах разное содержимое")
    adds: dict[str, list[str]] = {}
    for fn in BASE_TOML:
        a, b = _toml(dst / fn), _toml(src / fn)
        for k, v in b.items():
            if k not in a:
                if isinstance(v, dict):
                    adds.setdefault(fn, []).append(f"\n[{_tk(k)}]\n" + "\n".join(f"{_tk(kk)} = {_tv(vv)}" for kk, vv in v.items()))
                else:
                    adds.setdefault(fn, []).append(f"{_tk(k)} = {_tv(v)}")
            elif a[k] != v:
                conflicts.append(f"{fn}: «{k}» — в проектах по-разному ({a[k]!r} и {v!r})")
    ba, bb = _bib_entries(dst / "refs.bib"), _bib_entries(src / "refs.bib")
    bib_add = []
    for k, raw in bb.items():
        if k not in ba:
            bib_add.append(raw)
        elif re.sub(r"\s+", " ", ba[k]) != re.sub(r"\s+", " ", raw):
            conflicts.append(f"refs.bib: источник «{k}» — в проектах разные записи")
    if conflicts:
        return {"ok": False, "error": "перенос не выполнен — расхождения с проектом:", "conflicts": conflicts}

    # Подготовить только новые и изменённые пути, сохраняя порядок разделов.
    paths = []
    for p, q in copies:
        paths.append(q.relative_to(dst))
        q = stage / paths[-1]
        q.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(p, q)
    for fn, lines in adds.items():
        f = dst / fn
        old = f.read_text(encoding="utf-8") if f.exists() else ""
        paths.append(f.relative_to(dst))
        (stage / paths[-1]).write_text(old.rstrip("\n") + ("\n\n" if old.strip() else "") + f"# — из проекта «{name}»\n"
                     + "\n".join(lines).strip("\n") + "\n", encoding="utf-8")
    if bib_add:
        f = dst / "refs.bib"
        old = f.read_text(encoding="utf-8") if f.exists() else ""
        paths.append(f.relative_to(dst))
        (stage / paths[-1]).write_text(old.rstrip("\n") + ("\n\n" if old.strip() else "") + "\n\n".join(bib_add) + "\n", encoding="utf-8")
    ddir = stage / "documents" / key
    paths.extend(Path("documents") / k for k in docs.values())
    ddir.mkdir(parents=True)
    lines = [f"# Документ перенесён из проекта «{name}» (lde import-project).", "[document]", f'name = "{key}"']
    lines += [f"{_tk(k)} = {_tv(v)}" for k, v in cfg.get("document", {}).items() if k not in ("name", "files")]
    if order:
        lines.append("files = " + _tv([f"documents/{key}/{t.name}" for t in texts]))
    if cfg.get("title"):
        lines += ["", "[title]"] + [f"{_tk(k)} = {_tv(v)}" for k, v in cfg["title"].items()]
    (ddir / "document.toml").write_text("\n".join(lines) + "\n", encoding="utf-8")
    for t in texts:
        shutil.copy2(t, ddir / t.name)
    for k in docs:
        if k != "main":
            shutil.copytree(src / "documents" / k, stage / "documents" / k, symlinks=True)
    if any(not (dst / rel).parent.resolve().is_relative_to(dst) for rel in paths):
        raise ValueError("путь назначения выходит за пределы проекта")
    h = _publish(dst, stage, paths, f"Импорт документа «{name}» из проекта {src.name} (документ {key})")
    added = len(copies) + sum(len(v) for v in adds.values()) + len(bib_add)
    return {"ok": True, "mode": "add", "key": key, "documents": sorted(docs.values()), "commit": h,
            "message": f"Документ «{name}» перенесён как документ «{key}» (lde -D {key} build); "
                       f"в общую базу добавлено объектов: {added}. Отменить — lde undo."}
