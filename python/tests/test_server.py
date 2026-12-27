import http.client
import json
import socket
import subprocess
import sys
import threading
import time
from pathlib import Path

import pytest
from plant import Truth, record

from mosso import __version__
from mosso.server import make_server
from mosso.store import Store


@pytest.fixture
def ask(tmp_path):
    server = make_server(Store(tmp_path), 0, "http://127.0.0.1:9")
    port = server.server_address[1]
    threading.Thread(target=server.serve_forever, daemon=True).start()

    def call(method, path, body=None, **headers):
        c = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
        if method == "POST":
            headers.setdefault("X-Flywheel", "1")
        c.request(method, path, body, headers)
        r = c.getresponse()
        return r.status, r.read()

    call.server = server
    yield call
    server.shutdown()
    server.server_close()


def test_page_and_state(ask):
    assert b"<title>mosso</title>" in ask("GET", "/")[1]
    for name in ("uplot.js", "uplot.css", "ui.js", "ui.css", "tuner.js", "figtree.woff2"):
        assert ask("GET", "/" + name)[0] == 200
    assert "gobilda-5203-6000" in json.loads(ask("GET", "/api/state")[1])["motors"]
    assert ask("GET", "/api/none")[0] == 404


def test_robot_and_computer_have_the_same_ui_files():
    root = Path(__file__).parents[2]
    for name in ("uplot.js", "uplot.css", "ui.js", "ui.css", "figtree.woff2", "LICENSES.txt"):
        a = root / "core/src/main/resources/mosso/flywheel" / name
        assert a.read_bytes() == (root / "python/src/mosso/web" / name).read_bytes(), name


def test_licenses_and_versions_agree():
    root = Path(__file__).parents[2]
    assert (root / "LICENSE").read_text("utf-8").strip() in (root / "python/src/mosso/web/LICENSES.txt").read_text("utf-8")
    assert (root / "LICENSE").read_text("utf-8") == (root / "python/LICENSE").read_text("utf-8")
    assert f'VERSION = "{__version__}"' in (root / "core/src/main/java/mosso/flywheel/TunerApi.java").read_text("utf-8")


@pytest.mark.parametrize("step,new", [("patch", "1.2.10"), ("minor", "1.3.0"), ("major", "2.0.0"), ("big", None)])
def test_set_version_changes_both_files(tmp_path, step, new):
    script = Path(__file__).parents[2] / "scripts/set_version.py"
    files = {"core/src/main/java/mosso/flywheel/TunerApi.java": 'String VERSION = "{}";\n', "python/src/mosso/__init__.py": '__version__ = "{}"\n'}
    for name, text in files.items():
        (tmp_path / name).parent.mkdir(parents=True)
        (tmp_path / name).write_text(text.format("1.2.9"))
    (tmp_path / "scripts").mkdir()
    copy = tmp_path / "scripts/set_version.py"
    copy.write_bytes(script.read_bytes())
    p = subprocess.run([sys.executable, copy, step], capture_output=True)
    assert (p.returncode == 0) == bool(new)
    for name, text in files.items():
        assert (tmp_path / name).read_text() == text.format(new or "1.2.9")


def test_other_sites_have_no_access(ask):
    assert ask("GET", "/api/state", Host="evil.example")[0] == 403
    assert ask("POST", "/api/robot/command", '{"cmd":"stop"}', Origin="http://evil.example")[0] == 403
    assert ask("POST", "/api/robot/command", '{"cmd":"stop"}', **{"X-Flywheel": "0"})[0] == 403


@pytest.mark.parametrize("path", ["/api/data/view?name=../../secret.csv", "/api/result?id=../..", "/api/file?id=..&name=config.json",
                                  "/api/file?id=x&name=../a", "/api/data/view", "/%2e%2e/config.py"])
def test_bad_paths(ask, path):
    assert ask("GET", path)[0] in (400, 404)


def test_upload_stays_in_the_data_directory(ask, tmp_path):
    text = record(Truth())
    assert ask("POST", "/api/data?name=out.csv", text)[0] == 200
    assert ask.server.app.store.raw_files() == ["out.csv"]
    assert ask("POST", "/api/data?name=../../out.csv", text)[0] == 400
    assert not (tmp_path.parent / "out.csv").exists()
    assert not (tmp_path.parent.parent / "out.csv").exists()


def test_auto_tune_needs_confirmation(ask):
    code, body = ask("POST", "/api/auto/start", "{}")
    assert code == 400 and b"clear" in body
    assert ask("POST", "/api/auto/start", '{"clear":true}')[0] == 502
    assert ask("POST", "/api/auto/cancel", "{}")[0] == 200


def test_bad_upload_is_an_error(ask):
    for body in ("hello", "a,b\n1,2\n"):
        assert ask("POST", "/api/data?name=x.csv", body)[0] == 400
    assert not ask.server.app.store.raw_files()


def test_job_can_be_cancelled(ask):
    app, go = ask.server.app, threading.Event()

    def work(progress):
        while not go.wait(0.01):
            progress("search", 0.5)
        return {"id": "x"}

    app.start("tune", work)
    assert ask("POST", "/api/delete", '{"kind":"result","name":"x"}')[0] == 400
    assert ask("POST", "/api/job/cancel", "{}")[0] == 200
    for _ in range(200):
        if app.job["done"]:
            break
        go.wait(0.01)
    assert app.job["done"] and not app.job["error"] and not app.job["result"]


def test_bad_input(ask):
    assert ask("POST", "/api/robot/config", "[]")[0] == 400
    assert ask("POST", "/api/state", None, **{"Content-Length": "-1"})[0] == 413
    assert ask("POST", "/api/tune", "{")[0] == 400
    assert ask("POST", "/api/tune", '{"files":["none.csv"]}')[0] == 400
    assert ask("POST", "/api/tune", "[]")[0] == 400
    # the error text changes with the Python version.
    assert ask("POST", "/api/auto/start", "[" * 100000)[0] == 400
    for path, body in (("auto/start", '"x"'), ("robot/command", "1"), ("tune", '{"files": 5}'), ("validate", "{}")):
        code, text = ask("POST", "/api/" + path, body)
        assert code == 400 and json.loads(text)["error"].startswith(("send one", "a value"))
    code, text = ask("POST", f"/api/data?name={'x' * 300}.csv", record(Truth()))
    assert code == 400 and "short name" in json.loads(text)["error"]


def test_closed_page_prints_no_traceback(ask, capfd):
    done = threading.Event()

    def late(path, q):
        time.sleep(0.3)
        done.set()
        raise ConnectionResetError

    ask.server.app.get = late
    c = socket.create_connection(ask.server.server_address)
    c.sendall(f"GET /api/state HTTP/1.1\r\nHost: 127.0.0.1:{ask.server.server_address[1]}\r\n\r\n".encode())
    c.close()
    assert done.wait(5)
    time.sleep(0.3)
    assert capfd.readouterr().err == ""
