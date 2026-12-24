# Architecture

```
core/    Java 8. Controller, config, log, test plans, web API. No FTC classes.
ftc/     SDK adapter, tuner OpMode, team API, web pages on the SDK server.
sim/     The same robot code with a simulated flywheel, on a computer.
python/  Data checks, model fit, optimizer, reports, CLI, local web page.
```

The robot and the computer exchange only JSON configs and CSV logs. The network thread puts commands in a queue. The motor loop reads the queue and never waits for the network.

`testdata/parity.json` has the output of the Python controller. A Java test makes sure that both controllers agree to 1e-7.

## Decisions

All results below are **simulated**. Make them again with `python python/bench/optimizers.py`.

### Model

- **Method:** grey-box fit. `dw/dt = a (u V - ke w) - (c0 + c1 w + c2 w^2)`. A solver compares the encoder travel in 0.1 s windows with the model.
- **Alternatives:** black-box models need more data and cannot predict other voltages. First-order fits do not have the quadratic drag.
- **Assumptions:** one speed, no belt slip, constant temperature during a run.
- **Checks:** the fit does not see the last burst and coast. Their error sets the model confidence. Tests use a different plant with cogging, heat and slip.

### Feedforward

- **Method:** robust regression for kS, kV and kA. The controller uses the line through the steady speeds, because kA noise can move kS.
- **Alternatives:** a ramp test alone mixes kS with inertia.
- **Checks:** block bootstrap confidence ranges, r2 and residuals.

### Lookup table

- **Method:** a smooth correction to the kS + kV line, with rising power and linear interpolation. Cross-validation sets the smoothing. The tool uses the table only if it is at least 20 % better than the line.
- **Alternatives:** splines can oscillate between points. Raw points copy the noise.

### Optimizer

- **Method:** differential evolution, then Nelder-Mead. The score is half the mean and half the worst quarter of 7 conditions at each speed. A second set of random conditions selects the candidate.
- **Assumptions:** the real robot is near the range of conditions: voltage, inertia, friction, delay and sensor noise.
- **Comparison:** 2000 evaluations, 5 seeds, lower is better.

| Method | Median | Worst |
|---|---|---|
| Differential evolution + Nelder-Mead | 0.464 | 0.468 |
| Differential evolution | 0.469 | 0.482 |
| CMA-ES | 0.473 | 0.495 |
| Nelder-Mead with restarts | 0.497 | 0.579 |
| Random search | 0.526 | 0.536 |

The first three are almost equal. The selected method had the smallest spread. Bayesian optimization is for slow tests. Here one simulation is fast.

### Controller type

| Controller | Score | Failed conditions | Shot recovery after the motor limit |
|---|---|---|---|
| Custom, position velocity | 0.47 | 0 % | 0.04 s |
| Custom, hub velocity | 1.06 | 0 % | 0.08 s |
| Hub PIDF, optimized | 3.50 | 0 % | 0.36 s |
| Simple hand rule for kP | 4.46 | 0 % | 1.26 s |
| Common hub PIDF formula | 6.80 | 69 % | - |

The hand rule has no voltage compensation. It does not represent a good hand tune. There is no comparison with a good hand tune yet.

### Gain schedule

Not included. Separate gains for each speed gave a better score at 3 of 4 speeds, but the same shot recovery. One set of gains is easier to test.

### Velocity

- **Method:** travel over a time window, then a low-pass filter. The optimizer selects the hub value or the position value.
- **Reason:** the hub value has 20 ticks/s steps ([gm0](https://gm0.org)). For 28 ticks/turn this is 43 RPM.
- **Alternatives:** a Kalman filter needs a good model on the robot. The LUT, voltage compensation and filter already give most of its value without that dependency. This is a design judgment. It has no benchmark.

### Voltage

- **Method:** `power x (12 / volts)^n`. The fit uses `n` from the data if the voltage range is 0.8 V or more at the same speed. If not, `n = 1`, because DC motor torque depends on voltage.

### Refinement

A result goes to the robot, and the measured run goes into the next fit. The tool scores the old and the new gains on the robot. It keeps the old gains if the new gains are more than 5 % worse.
