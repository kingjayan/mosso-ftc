from . import __version__
from .config import check


def _n(v):
    return repr(float(v))


def java(c, package="org.firstinspires.ftc.teamcode"):
    c = check(c)
    h, m, l, g, f, t, e, v, b = (c[k] for k in ("hardware", "motor", "limits", "gains", "feedforward", "lut", "filter", "voltage", "hub"))
    text = ", ".join('"%s"' % x.replace("\\", "").replace('"', "") for x in h["motors"])
    lines = [
        ("name", '"%s"' % c["name"].replace("\\", "").replace('"', "").replace("\n", " ")),
        ("motors", "new String[]{%s}" % text),
        ("reversed", "new boolean[]{%s}" % ", ".join(str(bool(x)).lower() for x in h["reversed"])),
        ("encoder", '"%s"' % h["encoder"].replace("\\", "").replace('"', "")),
        ("encoderReversed", str(bool(h["encoderReversed"])).lower()), ("brake", str(bool(h["brake"])).lower()),
        ("motorModel", '"%s"' % m["model"].replace("\\", "").replace('"', "")),
        ("ticksPerRev", _n(m["ticksPerRev"])), ("gearRatio", _n(m["gearRatio"])), ("freeRpm", _n(m["freeRpm"])),
        ("maxRpm", _n(l["maxRpm"])), ("minPower", _n(l["minPower"])), ("maxPower", _n(l["maxPower"])), ("minVolts", _n(l["minVolts"])),
        ("controller", "FlywheelConfig.Controller." + c["controller"].upper()),
        *[(k, _n(g[k])) for k in ("kP", "kI", "kD", "iZone", "iMax")],
        ("feedforward", "FlywheelConfig.Feedforward." + f["mode"].upper()),
        *[(k, _n(f[k])) for k in ("kS", "kV", "kA", "maxAccel")],
        ("lutRpm", "new double[]{%s}" % ", ".join(map(_n, t["rpm"]))),
        ("lutPower", "new double[]{%s}" % ", ".join(map(_n, t["power"]))), ("lutLearnRate", _n(t.get("learnRate", 0))),
        ("source", "FlywheelConfig.Source." + e["source"].upper()),
        *[(k, _n(e[k])) for k in ("windowS", "velocityTauS", "derivativeTauS")],
        ("nominalVolts", _n(v["nominal"])), ("voltageExponent", _n(v["exponent"])),
        ("hubP", _n(b["p"])), ("hubI", _n(b["i"])), ("hubD", _n(b["d"])), ("hubF", _n(b["f"])),
    ]
    body = "\n".join(f"        c.{k} = {x};" for k, x in lines)
    return (f"package {package};\n\nimport mosso.flywheel.FlywheelConfig;\n\n// Made by flywheel-tuner {__version__}.\n"
            f"public final class TunedFlywheel {{\n    private TunedFlywheel() {{}}\n\n    public static FlywheelConfig config() {{\n"
            f"        FlywheelConfig c = new FlywheelConfig();\n{body}\n        return c.check();\n    }}\n}}\n")
