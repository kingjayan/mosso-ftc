from . import __version__


def _v(x, spec=".4g"):
    return "-" if x is None else format(x, spec)


def text(r):
    c, m = r["config"], r["model"]
    out = [f"FLYWHEEL TUNING REPORT  {r['id']}", f"flywheel-tuner {__version__}", ""]

    def part(title, *rows):
        out.append(title)
        out.extend("  " + x for x in rows)
        out.append("")

    p = m["plant"]
    q = r.get("measured")
    lab = "SIMULATION ONLY. No physical validation"
    if q:
        lab = "SIMULATED ROBOT. No physical validation" if q["simulated"] else "PHYSICAL MEASUREMENT"
    part("STATUS", f"Evidence: {lab}", f"Model confidence: {m['confidence']}", *[f"WARNING: {w}" for w in r["warnings"]])
    h, mo = c["hardware"], c["motor"]
    part("HARDWARE", f"Motor: {mo['model']} x {len(h['motors'])} ({', '.join(h['motors'])})",
         f"Flywheel turns for each encoder turn: {mo['gearRatio']:g}. Encoder: {mo['ticksPerRev']:g} ticks/turn",
         f"Limits: {c['limits']['maxRpm']:.0f} RPM, power {c['limits']['minPower']:g} to {c['limits']['maxPower']:g}")
    g, f, e, v, b = c["gains"], c["feedforward"], c["filter"], c["voltage"], c["hub"]
    if c["controller"] == "hub":
        part("CONTROLLER: hub PIDF (SDK units)", f"P {b['p']:.4g}   I {b['i']:.4g}   D {b['d']:.4g}   F {b['f']:.5g}")
    else:
        part("CONTROLLER: custom. Units: power, RPM, s", f"kP {g['kP']:.6g}   kI {g['kI']:.6g}   kD {g['kD']:.6g}   iZone {g['iZone']:.0f} RPM",
             f"Velocity: {e['source']}" + (f", window {e['windowS'] * 1000:.0f} ms" if e["source"] == "position" else ""),
             f"Filter time constants: velocity {e['velocityTauS'] * 1000:.0f} ms, derivative {e['derivativeTauS'] * 1000:.0f} ms")
    ff = r.get("regression")
    rows = [f"Mode: {f['mode']}", f"Controller values: kS {f['kS']:.5f}   kV {f['kV']:.5e}   kA {f['kA']:.5e}"
            + ("  (kA is not active: maxAccel = 0)" if not f["maxAccel"] else "")]
    if ff:
        rows += [f"Regression {k}: {ff[k]:.5g}  (95 %: {ff['ci'][k][0]:.5g} to {ff['ci'][k][1]:.5g})" for k in ("kS", "kV", "kA")]
        rows.append(f"Regression r2 {ff['r2']:.4f}, error {ff['rms_power']:.4f} power, {ff['windows']} windows, {ff['outliers']} outliers")
    part("FEEDFORWARD", *rows)
    t = r.get("lut")
    if t:
        part("LUT", f"{len(t['rpm'])} nodes, {t['rpm'][0]:.0f} to {t['rpm'][-1]:.0f} RPM, from {t['points']} steady points",
             f"Error with the line: {t['line_rms']:.4f} power. Error with the LUT (cross-validation): {t['cv_rms']:.4f}",
             "The LUT is " + ("in use" if f["mode"] != "regression" else "not in use") + ". Data: result.json")
    vx = r.get("voltage", {})
    part("VOLTAGE", f"Power x (12 / volts)^{v['exponent']:.2f}" if v["exponent"] else "Compensation is off", f"Source: {vx.get('reason', 'user')}")
    part("PLANT MODEL", f"Holdout error: {_v(m['holdout_pct'], '.2f')} % of top speed. Fit error {m['fit_rms']:.1f} RPM, encoder noise {m['noise_rms']:.1f} RPM",
         f"a {p['a']:.5g} RPM/s/V   ke {p['ke']:.5g} V/RPM   friction {p['c0']:.4g} + {p['c1']:.4g} w + {p['c2']:.4g} w^2 RPM/s",
         f"Braking share {p['brake']:.2f}   battery sag {p['sag']:.3f}   read jitter {m['jitter'] * 1000:.2f} ms",
         *[f"{k}: {x:.4g}" for k, x in m["physical"].items()])
    if r.get("candidates"):
        rows = []
        for i, q in enumerate(r["candidates"]):
            z = q["robust"]
            rows.append(f"{'*' if i == r['chosen'] else ' '} {q['name']:<10} score {z['score']:.3f}   failed {z['fail_share']:.0%}   recovery +{z['median']['recovery']:.3f} s   "
                        f"overshoot {z['median']['overshoot']:.2%}   ripple {z['median']['oscillation']:.2%}")
        o = r["optimizer"]
        part("SIMULATED CANDIDATES (random conditions, time is after the physical limit)", *rows, f"Method: {o['method']}, seed {o['seed']}, {o['evaluations']} evaluations",
             f"Parameters: {', '.join(o['params'])}", "Weights: " + ", ".join(f"{k} {x:g}" for k, x in r["weights"].items()),
             f"Speeds: {', '.join(f'{s:.0f}' for s in r['speeds'])} RPM. Shot drop: {r['shot_drop']['value']:.1%} ({r['shot_drop']['source']})")
    q = r.get("measured")
    if q:
        part("MEASURED STEPS" + (" (SIMULATED ROBOT)" if q["simulated"] else ""), f"File {q['run']}, {q['volts']:.1f} V, score {q['score']:.3f}",
             *[f"{x['start']:5.0f} -> {x['rpm']:5.0f} RPM   rise {_v(x['rise_total'])} s   settle +{x['settle']:.2f} s   overshoot {x['overshoot']:.2%}   "
               f"error {x['steady_error']:.2%}   ripple {x['oscillation']:.2%}" for x in q["steps"]],
             *[f"{x['start']:5.0f} -> {x['rpm']:5.0f} RPM   not scored: the motor needs {x['needs']:.1f} s, the step had {x['had']:.1f} s" for x in q["skipped"]],
             "Ripple and overshoot include encoder noise.",
             *([f"The simulation of this run has an error of {r['prediction']['rms_pct']:.1f} %"] if r.get("prediction") else []))
    if r.get("shooting"):
        part("MEASURED SHOTS", *[f"{x['rpm']:.0f} RPM   {x['shots']} shots   drop {_v(x['drop'], '.1%')} (sd {_v(x['drop_std'], '.1%')})   "
             f"recovery {_v(x['recovery'], '.3f')} s (sd {_v(x['recovery_std'], '.3f')})   not recovered {x['not_recovered']}" for x in r["shooting"]])
    if r.get("feedback"):
        part("DRIVER FEEDBACK", *[f"{x['candidate']}: rating {x.get('rating', '-')}  {' '.join(x.get('tags', []))}  {x.get('note', '')}" for x in r["feedback"]])
    if r.get("previous"):
        z = r["previous"]
        part("PREVIOUS RUN " + z["id"], f"Measured score {_v(z['measured'])} -> {_v(z['measured_now'])}. Simulated score {_v(z['simulated'])} -> {_v(z['simulated_now'])}",
             *(["The conditions are not the same: " + x for x in z["warnings"]] or ["The conditions are the same"]))
    part("DATA", *[f"{x['name']}  sha256 {x['sha'][:12]}  {x['timing']['rows']} rows  loop {x['timing']['median_ms']:.1f} ms (95 %: {x['timing']['p95_ms']:.1f}, max {x['timing']['max_ms']:.1f})"
                   for x in r["data"]], *[f"{x['name']}: {i}" for x in r["data"] for i in x["issues"][:15]])
    part("LIMITS", "Simulated scores are predictions. Only measured values show real performance.",
         "The hub PIDF cycle time (50 ms) is not from a REV document." if c["controller"] == "hub" else "Repeat the validation after a mechanical change.")
    return "\n".join(out)
