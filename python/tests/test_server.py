import http.client
import json
import threading

import pytest

from flywheel_tuner.server import make_server
from flywheel_tuner.store import Store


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
    assert b"Flywheel Tuner" in ask("GET", "/")[1]
    assert ask("GET", "/uplot.js")[0] == 200
    assert "gobilda-5203-6000" in json.loads(ask("GET", "/api/state")[1])["motors"]
    assert ask("GET", "/api/none")[0] == 404


def test_other_sites_have_no_access(ask):
    assert ask("GET", "/api/state", Host="evil.example")[0] == 403
    assert ask("POST", "/api/robot/command", '{"cmd":"stop"}', Origin="http://evil.example")[0] == 403
    assert ask("POST", "/api/robot/command", '{"cmd":"stop"}', **{"X-Flywheel": "0"})[0] == 403


@pytest.mark.parametrize("path", ["/api/data/view?name=../../secret.csv", "/api/result?id=../..", "/api/file?id=..&name=config.json",
                                  "/api/file?id=x&name=../a", "/api/data/view", "/%2e%2e/config.py"])
def test_bad_paths(ask, path):
    assert ask("GET", path)[0] in (400, 404)


def test_upload_stays_in_the_data_directory(ask, tmp_path):
    ask("POST", "/api/data?name=../../out.csv", "t,ticks\n0,0\n")
    assert not (tmp_path.parent / "out.csv").exists()
    assert not (tmp_path.parent.parent / "out.csv").exists()


def test_auto_tune_needs_confirmation(ask):
    code, body = ask("POST", "/api/auto/start", "{}")
    assert code == 400 and b"clear" in body
    assert ask("POST", "/api/auto/start", '{"clear":true}')[0] == 502
    assert ask("POST", "/api/auto/cancel", "{}")[0] == 200


def test_bad_input(ask):
    assert ask("POST", "/api/tune", "{")[0] == 400
    assert ask("POST", "/api/tune", '{"files":["none.csv"]}')[0] == 400
    assert ask("POST", "/api/tune", "[]")[0] == 400
