# Limits

- No physical test yet. The simulated robot and the model use similar equations, so simulated results are optimistic.
- The hub PIDF cycle time is not in a REV document. The optimizer tries 20 ms and 50 ms. Trust the measured run more than the simulation.
- The hub does not report motor power in PIDF mode. Those logs can validate gains but cannot fit the model.
- Shot detection finds speed losses of 6 to 20 % in simulation. It misses most 4 % losses of a very light flywheel. Marks from the driver count shots, but they do not time them.
- Inertia in kg m2 uses the catalog stall torque. It has the same error as that torque.
- A tuner cannot make recovery faster than the motor allows. If the report shows a small time after the limit, change the motor, ratio or flywheel.
- Tune again after a change to the wheel, belt, bearings, motor or ball compression.
- A test plan continues if the computer loses the connection. Only a spin from a web page stops automatically. Use STOP on the Driver Station.
- The robot web page has no password. All devices on the robot network can use it while the tuner OpMode is active.
- Tested SDK: FtcRobotController 12.0.0.
