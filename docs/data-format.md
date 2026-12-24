# Log format

CSV with a JSON header. The robot saves logs in `/sdcard/FIRST/flywheel`.

```
#{"schema":1,"name":"...","plan":"characterize","simulated":false,"config":{...},"segments":[...]}
t,seg,target,ref,hub_tps,ticks,vel,power,volts,amps,mark
...
#end,<rows>,ok
```

| Column | Meaning |
|---|---|
| t | s |
| seg | index in `segments` |
| target, ref | RPM |
| hub_tps | hub velocity, ticks/s |
| ticks | encoder position |
| vel | filtered velocity, RPM |
| power | motor power. Empty with the hub PIDF |
| volts | battery |
| amps | motor current. Can be empty |
| mark | number of shots that the driver marked |

`t`, `seg`, `ticks`, `power` and `volts` are necessary.

A segment has `label`, `kind` (`power`, `velocity` or `coast`), `from`, `to` and `s`.
Labels with a special meaning: `hold`, `down`, `burst`, `coast`, `step`, `ramp`, `shoot`.

`flywheel check` finds time errors, gaps, encoder jumps, a dead or reversed encoder, bad voltage, broken rows and saturation. It reports each problem. A log with an error is not used.
