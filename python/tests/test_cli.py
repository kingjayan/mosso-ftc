import argparse
import io
import json
import subprocess
import sys

import pytest
from plant import Truth, record, steps

from mosso import __version__, config, export
from mosso.cli import main, parser
from mosso.store import Store, compare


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
    one = Store(d / "runs").load(i)
    two = config.merge(one, {"config": {"hardware": {"motors": ["a", "b"]}}})
    assert "number of motors is 2, not 1" in " ".join(compare([one, two])["warnings"])
    assert json.loads(run(lab, capsys, "export", i)[1].out)["schema"] == 1


def test_export_and_validate(lab, capsys):
    d, i = lab
    assert run(lab, capsys, "export", i, "--java", "-o", d / "T.java")[0] == 0
    assert "public final class T {" in (d / "T.java").read_text()
    assert run(lab, capsys, "export", i, "-o", d / "U.java")[0] == 0
    assert "public final class U {" in (d / "U.java").read_text()
    code, out = run(lab, capsys, "export", i, "--java", "-o", d / "2-left.java")
    assert code == 1 and "class name" in out.err
    c = Store(d / "runs").load(i)["config"]
    (d / "v.csv").write_text(record(Truth(), steps(2500, 3500), c, plan="validate"))
    code, out = run(lab, capsys, "validate", i, d / "v.csv")
    assert code == 0 and "SIMULATED ROBOT" in out.out


def test_new_config_for_an_own_motor(tmp_path):
    out = tmp_path / "f.json"
    assert main(["new", "--motor", "my-motor", "--ratio", "2", "-o", str(out)]) == 1
    assert main(["new", "--motor", "my-motor", "--free-rpm", "4300", "--free-volts", "12.9", "--encoder-ticks", "100", "--ratio", "2", "--names", "a, b", "--reversed", "false,1", "-o", str(out)]) == 0
    c = config.load(out)
    assert c["motor"] == {"model": "my-motor", "ticksPerRev": 100, "gearRatio": 2, "motorRatio": 2, "freeRpm": 8000}
    assert c["hardware"]["reversed"] == [False, True] and c["hardware"]["motors"] == ["a", "b"]
    with pytest.raises(SystemExit):
        main(["new", "--reversed", "yes", "-o", str(out)])


def test_java_strings_are_safe():
    c = config.merge(config.DEFAULT, {"name": 'a"b\\c\r\n', "hardware": {"motors": ["x\\y"]}})
    assert r'c.name = "a\"b\\c\r\n";' in export.java(c) and r'{"x\\y"}' in export.java(c)


@pytest.mark.parametrize("text,error", [("[]", "one JSON object"), ('{"schema":1,"gains":{"kP":"0.002"}}', "gains.kP must be a number"),
                                        ('{"schema":1,"hardware":{"motors":"m"}}', "hardware.motors must be a list"),
                                        ('{"schema":1,"lut":{"rpm":["1"]}}', "each value in lut.rpm must be a number")])
def test_wrong_types_give_a_clear_error(tmp_path, capsys, text, error):
    (tmp_path / "f.json").write_text(text)
    assert main(["export", str(tmp_path / "f.json")]) == 1
    assert error in capsys.readouterr().err


def test_robot_address_and_no_keyboard(monkeypatch, capsys):
    monkeypatch.setenv("MOSSO_ROBOT", "127.0.0.1:9")
    assert main(["robot", "state"]) == 1
    assert "http://127.0.0.1:9" in capsys.readouterr().err
    monkeypatch.setattr("sys.stdin", io.StringIO())
    assert main(["auto"]) == 1
    assert "no keyboard input" in capsys.readouterr().err


def test_auto_asks_again_after_a_wrong_rating(monkeypatch, capsys):
    from mosso import autotune, robot

    got = []

    class Fake:
        def __init__(self, *a, **k):
            self.status = {"step": "", "error": "end", "result": None}

        def say(self, *a):
            pass

        def answer(self, reply):
            got.append(reply)

        def run(self):
            self.on_wait("rate", "Rate this candidate.")
            return self.status

    monkeypatch.setattr(autotune, "AutoTune", Fake)
    monkeypatch.setattr(robot.Robot, "state", lambda *a: {"version": __version__})
    text = iter(["9", "slow", "good", "", "2", "slo", "2", "slow", "y"])
    monkeypatch.setattr("builtins.input", lambda _: next(text))
    main(["auto", "--yes"])
    assert got == [{"action": "refine", "feedback": {"rating": 2, "tags": ["slow"]}}]
    out = capsys.readouterr().out
    assert out.count("from 1 to 5") == 2 and "tag slo is not known" in out


@pytest.mark.parametrize("args", [("--speeds", "abc"), ("--speeds", "2500,"), ("--weights", "recovery"), ("--weights", "recovery=x")])
def test_wrong_lists_give_an_example(capsys, args):
    with pytest.raises(SystemExit):
        main(["tune", "a.csv", *args])
    err = capsys.readouterr().err
    assert "for example" in err and "_" not in err.splitlines()[-1]


@pytest.mark.parametrize("args", [("lut", "a.csv", "--range", "1500"), ("serve", "--port", "99999"), ("serve", "--port", "x"),
                                  ("lut", "a.csv", "--volts", "0"), ("ff", "a.csv", "--exponent", "nan"), ("tune", "a.csv", "--seed", "-1")])
def test_wrong_numbers_give_a_clear_error(capsys, args):
    with pytest.raises(SystemExit):
        main(list(args))
    assert "error: argument --" in capsys.readouterr().err


def test_runs_folder_after_the_command(tmp_path, capsys):
    for args in (("--runs", str(tmp_path / "a"), "list"), ("list", "--runs", str(tmp_path / "a"))):
        (tmp_path / "a/r1").mkdir(parents=True, exist_ok=True)
        (tmp_path / "a/r1/result.json").write_text(json.dumps({"id": "r1", "config": config.DEFAULT, "data": [], "model": {"confidence": "low"}}))
        main(list(args))
        assert "r1" in capsys.readouterr().out


def test_external_encoder_needs_its_ticks(tmp_path, capsys):
    a = ["new", "--encoder", "enc", "--ratio", "2", "-o", str(tmp_path / "f.json")]
    assert main(a) == 1 and "--encoder-ticks" in capsys.readouterr().err
    assert main([*a, "--encoder-ticks", "8192", "--encoder-on-flywheel"]) == 0
    m = config.load(tmp_path / "f.json")["motor"]
    assert (m["ticksPerRev"], m["gearRatio"], m["motorRatio"]) == (8192, 1, 2)


def test_each_option_has_help():
    commands = next(a for a in parser()._actions if isinstance(a, argparse._SubParsersAction)).choices
    assert not [(name, x.dest) for name, c in commands.items() for x in c._actions if not x.help]


def test_empty_list_names_the_folder(tmp_path, capsys):
    assert main(["list", "--runs", str(tmp_path)]) == 0
    assert f"no results in {tmp_path}" in capsys.readouterr().err


def test_shoot_test_does_not_ask_to_remove_balls(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr("builtins.input", lambda _: "no")
    for plan, text in (("shoot", "Feed single balls"), ("validate", "Remove balls")):
        assert main(["robot", "run", plan, "--runs", str(tmp_path)]) == 1
        assert text in capsys.readouterr().out


def test_damaged_json_names_the_file(tmp_path, capsys):
    (tmp_path / "f.json").write_text("{")
    assert main(["export", str(tmp_path / "f.json")]) == 1
    assert "f.json is not a JSON file" in capsys.readouterr().err


def test_log_with_bad_time_is_not_usable(tmp_path, capsys):
    lines = record(Truth()).splitlines()[:300]
    (tmp_path / "f.csv").write_text("\n".join(lines[:2] + ["1," + x.split(",", 1)[1] for x in lines[2:]]))
    assert main(["check", str(tmp_path / "f.csv")]) == 1
    assert "NOT USABLE" in capsys.readouterr().out


def test_start_as_a_module():
    assert subprocess.run([sys.executable, "-m", "mosso", "--version"], capture_output=True, text=True).stdout.strip() == __version__


@pytest.mark.parametrize("args,text", [
    (("refine", "ID", "--tags", "sloww"), "tag sloww is not known"), (("tune", "FILE", "--drop", "12"), "shot drop"),
    (("tune", "FILE", "--speeds", "0,3000"), "from 250 to 5000 RPM"), (("tune", "FILE", "--speeds", "9000"), "from 250 to 5000 RPM"),
    (("validate", "nothing", "FILE"), "does not exist"), (("check", "no.csv"), "error: no.csv: No such file"), (("check", "BINARY"), "not a text file"),
    (("lut", "FILE", "--nodes", "1"), "2 to 64 points"), (("export", "ID", "--java", "--package", ""), "package name"),
    (("export", "ID", "--java", "--package", "a b;"), "package name"),
    (("robot", "state", "--robot", "127.0.0.1:9"), "cannot connect")])
def test_wrong_input_gives_a_clear_error(lab, capsys, args, text):
    d, i = lab
    (d / "b.csv").write_bytes(bytes(range(256)))
    code, out = run(lab, capsys, *({"ID": i, "FILE": d / "a.csv", "BINARY": d / "b.csv"}.get(a, a) for a in args))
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
    assert "no new recordings" in run(lab, capsys, "robot", "pull", *a)[1].err
    name = robot.runs()[0]
    assert run(lab, capsys, "delete", name)[0] == 0
    assert name in run(lab, capsys, "robot", "pull", *a)[1].out
    assert "stop sent" in run(lab, capsys, "robot", "stop", *a)[1].out


def test_delete_result(lab, capsys):
    d, i = lab
    assert run(lab, capsys, "delete", i)[0] == 0
    assert i not in run(lab, capsys, "list")[1].out
