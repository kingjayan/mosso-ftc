# Controller

Units: flywheel RPM, seconds, volts. Power is -1 to 1.

```
error    = reference - velocity
ff       = kS + kV * reference + kA * reference_acceleration
power    = (12 / volts)^n * (ff + kP * error + integral + kD * (reference_acceleration - acceleration))
integral = integral + kI * error * dt
```

| Value | Unit |
|---|---|
| kS | power |
| kV | power / RPM |
| kA | power / (RPM/s) |
| kP | power / RPM |
| kI | power / (RPM s) |
| kD | power / (RPM/s) |
| iZone | RPM. 0 = no limit |
| iMax | power |
| maxAccel | RPM/s. 0 = no profile, and kA is off |
| velocityTauS, derivativeTauS | s |

- The equations use the direction of the target. The same gains work in both directions.
- Filters use `alpha = 1 - exp(-dt / tau)`. A change in loop time does not change the filter.
- The integral stops when the output is at a limit and the error pushes it more. It clears outside iZone.
- `minPower = 0` prevents braking. The flywheel then slows down only by friction.
- `gearRatio` is flywheel turns for each encoder turn.

## Feedforward modes

There is only one velocity feedforward at a time.

| Mode | ff |
|---|---|
| `regression` | kS + kV r |
| `lut` | table(r) |
| `regression_lut` | kS + kV r + correction(r) |

## Hub PIDF

The hub uses ticks/s, and 32767 is full power. The SDK value F is not kV:

```
F = 32767 * power / ticks_per_second
```

With the hub controller, the custom kS, kV, kP, kI and kD are not in use. Voltage compensation changes only F.
The hub velocity is a 16-bit value. It overflows above 32767 ticks/s. The config check rejects this.

## Protection

- NaN velocity, or no motion for 1 s with more than 30 % power: feedforward only. `hasEncoderFault()` is true.
- More than 120 % of maxRpm: power is 0.
- A voltage reading that is not between 6 V and 16 V: no compensation.
- A loop gap of more than 0.25 s: the filters start again.

The tuner OpMode also stops on low battery, overspeed, an encoder fault or a wrong direction. A spin from a web page stops 2 s after the last message.
