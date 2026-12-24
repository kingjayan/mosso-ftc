package mosso.flywheel.ftc;

import static org.junit.Assert.assertEquals;
import static org.junit.Assert.assertTrue;

import com.qualcomm.robotcore.hardware.DcMotorEx;
import com.qualcomm.robotcore.hardware.DcMotorSimple.Direction;

import org.junit.Test;

import java.lang.reflect.Proxy;
import java.util.HashMap;
import java.util.Map;

import mosso.flywheel.FlywheelConfig;

public class SdkFlywheelIOTest {
    private final Map<String, Motor> motors = new HashMap<>();

    static class Motor {
        Direction direction = Direction.FORWARD;
        double tps;

        DcMotorEx proxy() {
            return (DcMotorEx) Proxy.newProxyInstance(getClass().getClassLoader(), new Class<?>[]{DcMotorEx.class}, (p, m, a) -> {
                int sign = direction == Direction.REVERSE ? -1 : 1;
                switch (m.getName()) {
                    case "setDirection": direction = (Direction) a[0]; return null;
                    case "getDirection": return direction;
                    case "getVelocity": return sign * tps;
                    case "getCurrentPosition": return (int) (sign * tps);
                    default: return null;
                }
            });
        }
    }

    private SdkFlywheelIO open(FlywheelConfig c) {
        return new SdkFlywheelIO(n -> motors.computeIfAbsent(n, k -> new Motor()).proxy(), null, c, 0, false);
    }

    @Test
    public void driveCodeCannotReverseAnExternalEncoder() {
        FlywheelConfig c = new FlywheelConfig();
        c.encoder = "leftFront";
        SdkFlywheelIO io = open(c);
        Motor m = motors.get("leftFront");
        m.tps = 1000;
        for (Direction d : Direction.values()) {
            m.direction = d;
            assertEquals(1000, io.velocityTps(), 0);
            assertEquals(1000, io.positionTicks(), 0);
        }
    }

    @Test
    public void hubModeFindsAMotorWithoutAnEncoder() {
        FlywheelConfig c = new FlywheelConfig();
        c.motors = new String[]{"a", "b"};
        c.reversed = new boolean[]{false, true};
        SdkFlywheelIO io = open(c);
        motors.get("a").tps = 1400;
        for (int i = 0; i < 50; i++) assertEquals(1400, io.velocityTps(), 0);
        io.setHubVelocity(1400);
        motors.get("b").tps = -1380;
        for (int i = 0; i < 50; i++) assertEquals(1400, io.velocityTps(), 0);
        motors.get("b").tps = 0;
        for (int i = 0; i < 10; i++) io.velocityTps();
        assertTrue(Double.isNaN(io.velocityTps()));
        io.setPower(0.5);
        assertTrue(Double.isNaN(io.velocityTps()));
    }
}
