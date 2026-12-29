"""Журнал действий на странице рецензента: что пишется, что видит автор, чего в журнале быть не должно.

    toolchain/venv/bin/python tests/server/test_telemetry.py

Сервер — локальный процесс во временном каталоге; рецензент — headless Chrome; автор — lde.share.
"""
import json
import os
import sqlite3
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
from cdp import Chrome, free_port  # noqa: E402

ok = True


def step(name, cond, detail=""):
    global ok
    print(("PASS " if cond else "FAIL ") + name + ("" if cond else f" — {detail}"))
    ok = ok and bool(cond)


def http(url, method="GET", headers=None, body=None):
    req = urllib.request.Request(url, method=method, headers=headers or {}, data=body)
    try:
        with urllib.request.urlopen(req, timeout=10) as r:
            return r.status, r.read()
    except urllib.error.HTTPError as e:
        return e.code, e.read()


PASSWORD = "длинный-пароль-журнала-3"
NAME = "Сидоров С. С."
COMMENT = "Уточните единицы измерения в этом абзаце"
TYPED = "комплексного"

with tempfile.TemporaryDirectory(prefix="lde-tel-") as td:
    td = Path(td)
    data, cfg = td / "data", td / "cfg"
    cfg.mkdir()
    os.environ["XDG_CONFIG_HOME"] = str(cfg)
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
    c = Chrome(url + "/healthz")
    try:
        c.send("Page.navigate", {"url": inv})
        c.wait("document.querySelector('#f') && !document.querySelector('#f').hidden", 15, "форма регистрации")
        c.eval(f"""document.querySelector('#u').value='author'; document.querySelector('#p').value={json.dumps(PASSWORD)};
                   document.querySelector('#p2').value={json.dumps(PASSWORD)}; document.querySelector('#go').click()""")
        c.wait("document.querySelector('#msg').textContent.startsWith('Готово')", 30, "регистрация")
        from lde import server_client as sc, share
        sc.login(url, "author", PASSWORD)
        root = td / "proj"
        subprocess.run([str(REPO / "bin" / "lde"), "init", str(root)], capture_output=True, check=True)
        rec = share.create(root, label="Руководитель", days=30)
        sid = rec["id"]

        # --- рецензент
        c.send("Page.navigate", {"url": rec["link"]})
        c.wait("document.querySelector('#rv-name')", 40, "документ расшифрован")
        c.eval(f"document.querySelector('#rv-name').value={json.dumps(NAME)}; document.querySelector('#rv-name-ok').click()")
        c.wait("document.querySelectorAll('.page img[src]').length >= 3", 20, "страницы")
        c.eval("window.confirm = () => true")                       # «Закрыть без сохранения?» — да
        c.eval("document.querySelector('.page[data-n=\"5\"]').scrollIntoView()")
        time.sleep(2.0)                                             # задержался на стр. 5 → событие view
        bid = c.eval("LDE_BACKEND.B.snap.blocks.find(b => b.kind === 'para' && JSON.stringify(b.tokens).includes('Модуль коэффициента')).id")

        def type_after(word, text):
            c.eval("""(() => { const t = document.querySelector('#panel .chips'); t.focus();
                const w = document.createTreeWalker(t, NodeFilter.SHOW_TEXT); let n;
                while ((n = w.nextNode())) { const i = n.nodeValue.indexOf(%s); if (i >= 0) {
                  const r = document.createRange(); r.setStart(n, i + %d); r.collapse(true);
                  const s = getSelection(); s.removeAllRanges(); s.addRange(r); break; } } })()""" % (json.dumps(word), len(word)))
            c.keys(text)

        # 1) начал править и закрыл без сохранения
        c.eval(f"openElement('{bid}')")
        c.wait("document.querySelector('#panel .chips')", 10)
        time.sleep(0.3)
        type_after("Модуль", " черновик")
        time.sleep(0.2)
        c.eval("closePanel()")
        # 2) правка с сохранением
        c.eval(f"openElement('{bid}')")
        c.wait("document.querySelector('#panel .chips')", 10)
        time.sleep(0.3)
        type_after("Модуль", " " + TYPED)
        c.click("#save-btn")
        c.wait("!LDE_BACKEND.B.dirty && LDE_BACKEND.B.ver >= 2", 15, "правка сохранена")
        # 3) замечание: одно отменено, одно записано
        c.eval("reviewerComment(null)")
        c.wait("document.querySelector('#cm-text')", 5)
        c.eval("[...document.querySelectorAll('#dialog button')].find(b => b.textContent === 'Отмена').click()")
        c.eval(f"reviewerComment(S.cur)")
        c.wait("document.querySelector('#cm-text')", 5)
        c.eval(f"document.querySelector('#cm-text').value = {json.dumps(COMMENT)}; document.querySelector('#cm-save').click()")
        c.wait("!LDE_BACKEND.B.dirty && LDE_BACKEND.B.copy.comments.length === 1 && LDE_BACKEND.B.ver >= 3", 15, "замечание сохранено")
        # 4) запись копии из «другой вкладки» со старой версией → конфликт на сервере
        st = c.eval("""(async () => { const r = await fetch(location.pathname + 'api/copy', { method: 'PUT', credentials: 'same-origin',
            headers: { 'X-LDE-Request': '1', 'If-Match': '1', 'Content-Type': 'application/octet-stream' }, body: 'LDE1xxxx' }); return r.status; })()""")
        step("старая версия копии отклонена (409)", st == 409, st)
        # 5) попытка прислать содержимое и чужие события
        res = c.eval("""(async () => { const r = await fetch(location.pathname + 'api/telemetry', { method: 'POST', credentials: 'same-origin',
            headers: { 'X-LDE-Request': '1', 'Content-Type': 'application/json' },
            body: JSON.stringify({ tab: 'zz', events: [
              { seq: 1, t: Date.now(), ev: 'edit_save', d: { uid: 'b1', text: 'СЕКРЕТНЫЙ-ТЕКСТ', changed: true } },
              { seq: 2, t: Date.now(), ev: 'copy_put', d: { ver: 99 } },
              { seq: 3, t: Date.now(), ev: 'evil_event', d: {} },
              { seq: 4, t: Date.now(), ev: 'element_open', d: { uid: 'СЕКРЕТНЫЙ ТЕКСТ С ПРОБЕЛАМИ', kind: 'para' } } ] }) });
            return (await r.json()).n; })()""")
        step("сервер принимает только известные события страницы", res == 2, res)
        c.eval("LDE_BACKEND.flush()")
        time.sleep(1.0)

        # --- автор: журнал
        lg = share.log(root, sid)
        texts = [e["text"] for e in lg["events"]]
        evs = [e["ev"] for e in lg["events"]]
        joined = "\n".join(f"{e['who']} {e['text']}" for e in lg["events"])
        print("--- журнал целиком ---\n" + "\n".join(f"{time.strftime('%H:%M:%S', time.localtime(e['time']))}  {e['who']:<9} {e['text']}" for e in lg["events"]))
        step("журнал: вход по ссылке и загрузка страницы (сервер)", "link_open" in evs and "page_load" in evs, joined[:600])
        step("журнал: документ открыт, страниц и правок до входа", any(t.startswith("документ открыт:") for t in texts), joined[:600])
        step("журнал: спрошено и введено имя (без самого имени)", "name_dialog" in evs and "name_set" in evs)
        step("журнал: какие страницы смотрел", any(t.startswith("смотрит стр.") for t in texts), joined[:800])
        step("журнал: закрыл абзац БЕЗ СОХРАНЕНИЯ ПРАВКИ — с местом в документе",
             any("абзац в 1.1" in t and "БЕЗ СОХРАНЕНИЯ ПРАВКИ" in t for t in texts), joined[:1500])
        step("журнал: начал править и сохранил правку (место по документу автора)",
             any(t.startswith("начал править абзац в 1.1") for t in texts) and any(t.startswith("сохранил правку: абзац в 1.1") for t in texts), joined[:1500])
        step("журнал: копия сохранена на сервере (страница и сервер)", "save_ok" in evs and "copy_put" in evs)
        step("журнал: отменённое и добавленное замечание", "comment_cancel" in evs and any("добавил замечание — абзац в 1.1" in t for t in texts), joined[-1500:])
        step("журнал: конфликт версий копии отмечен как тревожный",
             any(e["ev"] == "copy_conflict" and e["warn"] for e in lg["events"]), joined[-800:])
        step("журнал: браузер обозначен псевдонимом A", lg["browsers"] == 1 and any(e["who"].startswith("A") for e in lg["events"]))

        # --- чего в журнале нет
        db = sqlite3.connect(data / "lde.sqlite")
        cols = [r[1] for r in db.execute("PRAGMA table_info(telemetry)")]
        rows = db.execute("SELECT ev, data, sess, tab FROM telemetry").fetchall()
        raw = json.dumps(rows, ensure_ascii=False)
        step("в таблице журнала нет поля адреса", not any("ip" in x or "agent" in x for x in cols), cols)
        step("в журнале нет имени, текста замечания, набранного текста и присланного «содержимого»",
             all(s not in raw for s in (NAME, "Сидоров", COMMENT, TYPED, "черновик", "СЕКРЕТНЫЙ")), raw[:400])
        step("ни одного события copy_put/evil_event со страницы", not db.execute(
            "SELECT 1 FROM telemetry WHERE src='page' AND ev IN ('copy_put','evil_event')").fetchone())
        db.close()
        # журнал — только владельцу
        stt, _ = http(f"{url}/api/shares/{sid}/telemetry")
        step("журнал без входа автора не отдаётся", stt == 401, stt)
        stt2 = c.eval(f"(async () => (await fetch('/api/shares/{sid}/telemetry', {{credentials: 'same-origin'}})).status)()")
        step("рецензент журнал прочитать не может", stt2 in (401, 403), stt2)
        # отзыв ссылки → отказ записан
        share.revoke(sid, True)
        c.send("Page.reload", {})
        time.sleep(1.5)
        share.revoke(sid, False)
        lg2 = share.log(root, sid)
        step("после отзыва: «ссылка отозвана — доступ закрыт» в журнале",
             any(e["ev"] == "denied" and "отозвана" in e["text"] for e in lg2["events"]), [e["text"] for e in lg2["events"]][-3:])
        out = subprocess.run([str(REPO / "bin" / "lde"), "share", "log", sid, "--warn", "-C", str(root)], capture_output=True, text=True)
        step("lde share log --warn: тревожные события", out.returncode == 0 and "ОТКЛОНЕНА" in out.stdout and "БЕЗ СОХРАНЕНИЯ" in out.stdout,
             out.stdout[-600:] + out.stderr[-300:])
        print(out.stdout)
        step("ошибок JS нет", not c.errors, str(c.errors))
    finally:
        c.close()
        srv.terminate()

print("ИТОГ:", "все проверки пройдены" if ok else "есть провалы")
sys.exit(0 if ok else 1)
