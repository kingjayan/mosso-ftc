package mosso.flywheel.ftc;

import com.qualcomm.robotcore.hardware.DcMotor;
import com.qualcomm.robotcore.hardware.DcMotorEx;
import com.qualcomm.robotcore.hardware.DcMotorSimple;
import com.qualcomm.robotcore.hardware.HardwareMap;
import com.qualcomm.robotcore.hardware.VoltageSensor;

import org.firstinspires.ftc.robotcore.external.navigation.CurrentUnit;

import mosso.flywheel.FlywheelConfig;
import mosso.flywheel.FlywheelIO;

// Encoder, velocity and power use bulk data. Voltage and current each need a hub transaction.
public final class SdkFlywheelIO implements FlywheelIO {
    private final DcMotorEx[] motors;
    private final DcMotorEx encoder;
    private final double encoderSign;
    private final VoltageSensor battery;
    private final double voltagePeriod;
    private final boolean readCurrent;
    private double volts;
    private double voltsAt = Double.NEGATIVE_INFINITY;
    private DcMotor.RunMode mode;

    public SdkFlywheelIO(HardwareMap map, FlywheelConfig c, double voltagePeriodS, boolean readCurrent) {
        motors = new DcMotorEx[c.motors.length];
        for (int i = 0; i < motors.length; i++) {
            DcMotorEx m = map.get(DcMotorEx.class, c.motors[i]);
            m.setDirection(c.reversed[i] ? DcMotorSimple.Direction.REVERSE : DcMotorSimple.Direction.FORWARD);
            m.setZeroPowerBehavior(c.brake ? DcMotor.ZeroPowerBehavior.BRAKE : DcMotor.ZeroPowerBehavior.FLOAT);
            motors[i] = m;
        }
        boolean external = !c.encoder.isEmpty() && !c.encoder.equals(c.motors[0]);
        encoder = external ? map.get(DcMotorEx.class, c.encoder) : motors[0];
        encoderSign = c.encoderReversed ? -1 : 1;
        battery = map.voltageSensor.iterator().next();
        voltagePeriod = voltagePeriodS;
        this.readCurrent = readCurrent;
        setMode(DcMotor.RunMode.RUN_WITHOUT_ENCODER);
    }

    private void setMode(DcMotor.RunMode next) {
        if (next == mode) return;
        for (DcMotorEx m : motors) m.setMode(next);
        mode = next;
    }

    @Override public double positionTicks() { return encoderSign * encoder.getCurrentPosition(); }

    @Override public double velocityTps() { return encoderSign * encoder.getVelocity(); }

    @Override public double volts() {
        double now = System.nanoTime() * 1e-9;
        if (now - voltsAt >= voltagePeriod) {
            volts = battery.getVoltage();
            voltsAt = now;
        }
        return volts;
    }

    @Override public double amps() {
        if (!readCurrent) return Double.NaN;
        double sum = 0;
        for (DcMotorEx m : motors) sum += m.getCurrent(CurrentUnit.AMPS);
        return sum;
    }

    @Override public void setPower(double power) {
        setMode(DcMotor.RunMode.RUN_WITHOUT_ENCODER);
        for (DcMotorEx m : motors) m.setPower(power);
    }

    @Override public void setHubVelocity(double tps) {
        setMode(DcMotor.RunMode.RUN_USING_ENCODER);
        for (DcMotorEx m : motors) m.setVelocity(tps);
    }

    @Override public void setHubGains(double p, double i, double d, double f) {
        if (p == 0 && f == 0) return;
        for (DcMotorEx m : motors) m.setVelocityPIDFCoefficients(p, i, d, f);
    }
}
