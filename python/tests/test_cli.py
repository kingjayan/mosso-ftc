import json

import pytest
from plant import Truth, record, steps

from flywheel_tuner import config
from flywheel_tuner.cli import main
from flywheel_tuner.store import Store


@pytest.fixture(scope="module")
def lab(tmp_path_factory):
    d = tmp_path_factory.mktemp("cli")
    (d / "a.csv").write_text(record(Truth()))
    assert main(["--runs", str(d / "runs"), "tune", str(d / "a.csv"), "--speeds", "2500,3500", "--effort", "quick", "--presets", "balanced,fast"]) == 0
    return d, Store(d / "runs").list()[0]["id"]


def run(lab, capsys, *args):
    code = main(["--runs", str(lab[0] / "runs"), *map(str, args)])
    return code, capsys.readouterr()


def test_read_commands(lab, capsys):
    d, i = lab
    assert "gobilda-5203-6000" in run(lab, capsys, "motors")[1].out
    code, out = run(lab, capsys, "check", d / "a.csv")
    assert code == 0 and "a.csv: usable" in out.out
    assert json.loads(run(lab, capsys, "ident", d / "a.csv")[1].out)["confidence"] == "high"
    assert json.loads(run(lab, capsys, "ff", d / "a.csv")[1].out)["operating"]["kV"] > 0
    assert len(json.loads(run(lab, capsys, "lut", d / "a.csv")[1].out)["rpm"]) == 12
    assert i in run(lab, capsys, "list")[1].out
    assert json.loads(run(lab, capsys, "list", "--json")[1].out)[0]["id"] == i
    assert "simulated score" in run(lab, capsys, "compare", i, i)[1].out
    assert json.loads(run(lab, capsys, "compare", i, i, "--json")[1].out)["same_conditions"]
    assert json.loads(run(lab, capsys, "export", i)[1].out)["schema"] == 1


def test_export_and_validate(lab, capsys):
    d, i = lab
    assert run(lab, capsys, "export", i, "--java", "-o", d / "T.java")[0] == 0
    assert "class TunedFlywheel" in (d / "T.java").read_text()
    c = Store(d / "runs").load(i)["config"]
    (d / "v.csv").write_text(record(Truth(), steps(2500, 3500), c, plan="validate"))
    code, out = run(lab, capsys, "validate", i, d / "v.csv")
    assert code == 0 and "SIMULATED ROBOT" in out.out


def test_new_config_for_an_own_motor(tmp_path):
    out = tmp_path / "f.json"
    assert main(["new", "--motor", "my-motor", "--ratio", "2", "-o", str(out)]) == 1
    assert main(["new", "--motor", "my-motor", "--free-rpm", "4000", "--encoder-ticks", "100", "--ratio", "2", "--names", "a,b", "--reversed", "0,1", "-o", str(out)]) == 0
    c = config.load(out)
    assert c["motor"] == {"model": "my-motor", "ticksPerRev": 100, "gearRatio": 2, "freeRpm": 8000}
    assert c["hardware"]["reversed"] == [False, True]


@pytest.mark.parametrize("args,text", [
    (("refine", "ID", "--tags", "sloww"), "tag sloww is not known"), (("tune", "FILE", "--drop", "12"), "shot drop"),
    (("tune", "FILE", "--speeds", "0,3000"), "from 1 to 5000 RPM"), (("tune", "FILE", "--speeds", "9000"), "from 1 to 5000 RPM"),
    (("validate", "nothing", "FILE"), "does not exist"), (("check", "no.csv"), "No such file"),
    (("robot", "state", "--robot", "127.0.0.1:9"), "cannot connect")])
def test_wrong_input_gives_a_clear_error(lab, capsys, args, text):
    d, i = lab
    code, out = run(lab, capsys, *({"ID": i, "FILE": d / "a.csv"}.get(a, a) for a in args))
    assert code == 1 and text in out.err and "Traceback" not in out.err


def test_port_in_use(lab, capsys):
    import socket
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        s.listen()
        code, out = run(lab, capsys, "serve", "--port", s.getsockname()[1], "--no-browser")
    assert code == 1 and "is in use" in out.err


def test_robot_commands(lab, capsys, robot):
    a = ("--robot", robot.url)
    for name in ("first", "second"):
        c = config.merge(config.DEFAULT, {"name": name, "gains": {"kP": 0.002}, "feedforward": {"kV": 1.9e-4}})
        config.save(c, lab[0] / "c.json")
        assert run(lab, capsys, "robot", "push", lab[0] / "c.json", *a)[0] == 0
    assert run(lab, capsys, "robot", "undo", *a)[0] == 0
    assert robot.config()["name"] == "first"
    assert json.loads(run(lab, capsys, "robot", "state", *a)[1].out)["online"]
    code, out = run(lab, capsys, "robot", "run", "holds", "--speeds", "2000", "--yes", *a)
    assert code == 0 and "holds.csv" in out.out
    assert run(lab, capsys, "robot", "pull", *a)[1].out == ""
    name = robot.runs()[0]
    assert run(lab, capsys, "delete", name)[0] == 0
    assert name in run(lab, capsys, "robot", "pull", *a)[1].out
    assert run(lab, capsys, "robot", "stop", *a)[0] == 0


def test_delete_result(lab, capsys):
    d, i = lab
    assert run(lab, capsys, "delete", i)[0] == 0
    assert i not in run(lab, capsys, "list")[1].out
