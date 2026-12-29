"""Ссылка рецензенту, выданная из другой папки (копии проекта): основной проект её видит и переносит к себе
(lde share adopt) — снимок из той папки, а если её удалили — восстановленный по данным ссылки; затем правки
рецензента забираются как обычно (обращение агента 02.11.2026).

    toolchain/venv/bin/python tests/server/test_share_adopt.py
"""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO))
sys.path.insert(0, str(REPO / "tests" / "ui"))
from cdp import Chrome, StudioServer, free_port  # noqa: E402

ok = True


def step(name, cond, detail=""):
    global ok
    print(("PASS " if cond else "FAIL ") + name + ("" if cond else f" — {detail}"))
    ok = ok and bool(cond)


def http(url, method="GET", headers=None):
    req = urllib.request.Request(url, method=method, headers=headers or {})
    try:
        with urllib.request.urlopen(req, timeout=10) as r:
            return r.status, r.read()
    except urllib.error.HTTPError as e:
        return e.code, e.read()


PASSWORD = "очень-длинный-пароль-1"

with tempfile.TemporaryDirectory(prefix="lde-srv-") as td:
    td = Path(td)
    data, cfg = td / "data", td / "cfg"
    cfg.mkdir()
    os.environ["XDG_CONFIG_HOME"] = str(cfg)             # ключ устройства — во временный каталог, не в ~
    REMOTE = os.environ.get("LDE_TEST_URL")      # проверка развёрнутого сервера: адрес + приглашение
    if REMOTE:
        url, inv, srv = REMOTE.rstrip("/"), os.environ["LDE_TEST_INVITE"], None
        data = None
    else:
        port = free_port()
        url = f"http://127.0.0.1:{port}"
        env = dict(os.environ, LDE_DATA=str(data), LDE_PUBLIC_URL=url, PYTHONPATH=str(REPO / "lde-server"))
        srv = subprocess.Popen([sys.executable, "-m", "app.main", "--host", "127.0.0.1", "--port", str(port)],
                               cwd=REPO / "lde-server", env=env, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
        for _ in range(100):
            try:
                if http(url + "/healthz")[0] == 200:
                    break
            except Exception:
                time.sleep(0.1)
        inv = subprocess.run([sys.executable, "-m", "app.cli", "invite", "--admin"], cwd=REPO / "lde-server", env=env,
                             capture_output=True, text=True).stdout.split()[0]
    USER = os.environ.get("LDE_TEST_USER", "author")
    step("приглашение администратора", "/join#" in inv, inv)

    c = Chrome(url + "/healthz")
    try:
        # --- регистрация в браузере (ключи создаются там же)
        c.send("Page.navigate", {"url": inv})
        c.wait("document.querySelector('#f') && !document.querySelector('#f').hidden", 15, "форма регистрации")
        c.eval(f"""document.querySelector('#u').value='{USER}'; document.querySelector('#p').value={json.dumps(PASSWORD)};
                   document.querySelector('#p2').value={json.dumps(PASSWORD)}; document.querySelector('#go').click()""")
        c.wait("document.querySelector('#msg').textContent.startsWith('Готово')", 30, "регистрация")
        step("регистрация в браузере", True)

        # --- вход LDE (закрытый ключ, зашифрованный в браузере, расшифровывается в Python)
        from lde import server_client as sc, share
        r = sc.login(url, USER, PASSWORD)
        step("вход LDE по паролю, закрытый ключ из браузера расшифрован", r["username"] == USER)
        try:
            sc.login(url, USER, "неверный")
            step("неверный пароль отклонён", False)
        except sc.ServerError as e:
            step("неверный пароль отклонён", e.code == 401, str(e))

        # --- основной проект и его тестовая копия с отдельной историей (как golden-run у владельца)
        root = td / "main"
        subprocess.run([str(REPO / "bin" / "lde"), "init", str(root), "--no-build"], capture_output=True, check=True)

        def copy_of(name):
            d = td / name
            subprocess.run([str(REPO / "bin" / "lde"), "init", str(d), "--no-build"], capture_output=True, check=True)
            for f in (root / "text").glob("*.md"):
                (d / "text" / f.name).write_text(f.read_text(encoding="utf-8"), encoding="utf-8")
            subprocess.run([str(REPO / "bin" / "lde"), "update", "-C", str(d)], capture_output=True)
            subprocess.run([str(REPO / "bin" / "lde"), "save", "-m", "копия", "-C", str(d)], capture_output=True)
            return d

        def review(rec, word):
            c.send("Page.navigate", {"url": rec["link"]})
            c.wait("document.querySelector('#rv-name')", 40, "документ расшифрован")
            c.eval("document.querySelector('#rv-name').value='Петров П. П.'; document.querySelector('#rv-name-ok').click()")
            c.wait("LDE_BACKEND.B && LDE_BACKEND.B.snap", 20)
            bid = c.eval("LDE_BACKEND.B.snap.blocks.find(b => b.kind === 'para' && JSON.stringify(b.tokens).includes('коэффициента передачи RC')).id")
            toks = c.eval(f"JSON.stringify(LDE_BACKEND.B.snap.blocks.find(b => b.id === '{bid}').tokens)")
            toks = json.loads(toks)
            for t in toks:
                if t.get("t") == "text" and "Модуль" in t.get("v", ""):
                    t["v"] = t["v"].replace("Модуль", "Модуль " + word, 1)
                    break
            c.eval(f"LDE_BACKEND.api('/api/element/save', {{uid: '{bid}', tokens: {json.dumps(toks, ensure_ascii=False)}}})")
            c.wait("document.querySelector('#build-state').textContent === 'сохранено'", 20, "сохранение копии")

        def pull_accept(rec):
            rv = share.pull(root, rec["id"])
            items = [x for x in rv["items"] if not x.get("gen")]
            for it in items:
                share.decide(root, rec["id"], it["block"], "accept")
            return items

        cp = copy_of("golden-copy")
        rec = share.create(cp, label="Петров П. П.", days=30)
        review(rec, "комплексного")
        mine = share.list_shares(root)
        step("в основном проекте ссылка копии не числится своей", all(r["id"] != rec["id"] for r in mine))
        other = [r for r in share.list_shares(root, elsewhere=True) if r.get("elsewhere")]
        step("…но видна как «из другой папки» с путём", len(other) == 1 and other[0]["id"] == rec["id"]
             and other[0]["folder"] == str(cp.resolve()), other)
        listing = subprocess.run([str(REPO / "bin" / "lde"), "share", "list", "-C", str(root)],
                                 capture_output=True, text=True, check=True).stdout
        step("если есть только ссылка копии, CLI не пишет «Ссылок нет»",
             "Ссылок нет" not in listing and f"lde share adopt {rec['id']}" in listing)
        studio = StudioServer(str(root), str(cfg))
        try:
            c.send("Page.navigate", {"url": studio.url})
            c.wait(f"location.href === {json.dumps(studio.url)} && typeof sharesDialog === 'function' && S.state", 20)
            c.eval("sharesDialog()")
            adopt = f'#dialog [data-adopt="{rec["id"]}"]'
            c.wait(f"document.querySelector({json.dumps(adopt)})", 10)
            msg = c.eval("document.querySelector('#dialog').textContent")
            step("Studio показывает путь и предлагает перенести ссылку копии",
                 str(cp.resolve()) in msg and "Перенести сюда" in msg and "Ссылок на этот документ нет" not in msg)
            c.click(adopt)
            c.wait(f"document.querySelector('#dialog [data-share=\"{rec['id']}\"]')", 10, "ссылка перенесена")
            step("перенос в Studio без ошибок JS", not c.errors, c.errors)
        finally:
            studio.close()
        commit = subprocess.run(["git", "rev-parse", rec["tag"] + "^{commit}"], cwd=root,
                                capture_output=True, text=True, check=True).stdout.strip()
        step("adopt: снимок взят из папки копии", commit == rec["commit"])
        step("после adopt — своя ссылка", any(x["id"] == rec["id"] and not x.get("elsewhere") for x in share.list_shares(root, elsewhere=True)))
        items = pull_accept(rec)
        z = root / "text" / "02-model.md"
        step("правка рецензента принята в основном проекте", len(items) == 1 and "Модуль комплексного" in z.read_text(encoding="utf-8"),
             [x.get("theirs") for x in items])

        # --- папку копии удалили: снимок восстанавливается из данных ссылки
        cp2 = copy_of("tmp-copy")
        rec2 = share.create(cp2, label="Сидоров С. С.", days=30)
        review(rec2, "нормированного")
        shutil.rmtree(cp2)
        r = subprocess.run([str(REPO / "bin" / "lde"), "share", "list", "-C", str(root)], capture_output=True, text=True,
                           env=dict(os.environ))
        step("lde share list подсказывает adopt", f"lde share adopt {rec2['id']}" in r.stdout, r.stdout + r.stderr)
        r = subprocess.run([str(REPO / "bin" / "lde"), "share", "adopt", rec2["id"], "-C", str(root)], capture_output=True, text=True)
        step("lde share adopt без папки: снимок восстановлен", r.returncode == 0 and "восстановлен" in r.stdout, r.stdout + r.stderr)
        items = pull_accept(rec2)
        t = z.read_text(encoding="utf-8")
        step("правка второго рецензента слилась с уже принятой", "нормированного" in t and "комплексного" in t, t[:400])
    finally:
        c.close()
        if srv:
            srv.terminate()

print("ИТОГ:", "все проверки пройдены" if ok else "есть провалы")
sys.exit(0 if ok else 1)
