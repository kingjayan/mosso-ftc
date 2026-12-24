package mosso.flywheel;

// Positive ticks and positive power must be in the shooting direction.
public interface FlywheelIO {
    double positionTicks();

    double velocityTps();

    double volts();

    // NaN if current is not measured.
    double amps();

    void setPower(double power);

    void setHubVelocity(double tps);

    void setHubGains(double p, double i, double d, double f);

    // Simulators return true. The log keeps this value, so simulated runs cannot look like physical runs.
    default boolean simulated() { return false; }
}
