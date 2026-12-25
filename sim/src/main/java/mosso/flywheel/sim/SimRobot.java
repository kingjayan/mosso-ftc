package mosso.flywheel.sim;

import com.sun.net.httpserver.HttpExchange;
import com.sun.net.httpserver.HttpServer;

import java.io.ByteArrayOutputStream;
import java.io.File;
import java.io.IOException;
import java.io.InputStream;
import java.net.InetSocketAddress;
import java.util.Random;
import java.util.concurrent.Executors;

import mosso.flywheel.FlywheelConfig;
import mosso.flywheel.TunerApi;
import mosso.flywheel.TunerSession;

// runs the robot code against a simulated flywheel. arguments: directory, port, speed factor.
public final class SimRobot {
    private SimRobot() {}

    public static void main(String[] args) throws Exception {
        File dir = new File(args.length > 0 ? args[0] : "build/robot");
        int port = args.length > 1 ? Integer.parseInt(args[1]) : 8080;
        double speed = args.length > 2 ? Double.parseDouble(args[2]) : 1;

        FlywheelConfig config = TunerApi.loadConfig(dir);
        SimPlant plant = new SimPlant(config);
        TunerSession session = new TunerSession(plant, config, dir);
        TunerApi.attach(session);
        TunerApi api = new TunerApi(dir);
        HttpServer server = HttpServer.create(new InetSocketAddress("127.0.0.1", port), 0);
        server.setExecutor(Executors.newFixedThreadPool(4));
        server.createContext("/", x -> respond(api, x));
        server.start();
        System.out.println("simulated robot: http://127.0.0.1:" + port + "/flywheel");

        Random random = new Random(3);
        long start = System.nanoTime();
        double nextShot = 0;
        while (true) {
            // telemetry and the Android scheduler.
            plant.advance(0.0005 + 0.0005 * random.nextDouble() + (random.nextInt(200) == 0 ? 0.015 : 0));
            session.tick(plant.bulkRead());
            if (session.getConfig() != config) {
                config = session.getConfig();
                plant.setup(config);
                // this is the restart of the OpMode.
                if (session.needsRestart()) {
                    session.close();
                    session = new TunerSession(plant, config, dir);
                    TunerApi.attach(session);
                }
            }
            boolean shooting = session.state(Long.MAX_VALUE).getString("segment").startsWith("shoot");
            if (!shooting) nextShot = plant.time + 3;
            else if (plant.time > nextShot) {
                plant.shoot();
                nextShot = plant.time + 1.2 + random.nextDouble();
            }
            long ahead = (long) (plant.time / speed * 1e9) - (System.nanoTime() - start);
            if (ahead > 2_000_000) Thread.sleep(ahead / 1_000_000);
        }
    }

    private static void respond(TunerApi api, HttpExchange x) throws IOException {
        ByteArrayOutputStream in = new ByteArrayOutputStream();
        try (InputStream body = x.getRequestBody()) {
            byte[] buf = new byte[4096];
            for (int n; (n = body.read(buf)) > 0; ) in.write(buf, 0, n);
        }
        TunerApi.Reply r = api.handle(x.getRequestMethod(), x.getRequestURI().getPath(), x.getRequestURI().getQuery(), in.toString("UTF-8"),
                "1".equals(x.getRequestHeaders().getFirst("X-Flywheel")));
        x.getResponseHeaders().add("Content-Type", r.mime);
        x.sendResponseHeaders(r.code, r.body.length);
        x.getResponseBody().write(r.body);
        x.close();
    }
}
