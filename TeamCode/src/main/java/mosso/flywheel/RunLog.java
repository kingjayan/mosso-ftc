package mosso.flywheel;

import org.json.JSONArray;
import org.json.JSONException;
import org.json.JSONObject;

import java.io.BufferedWriter;
import java.io.File;
import java.io.FileOutputStream;
import java.io.IOException;
import java.io.OutputStreamWriter;
import java.util.List;
import java.util.Locale;

// fixed memory during a run. the file is written after the motor stops.
final class RunLog {
    static final String[] COLUMNS = {"t", "seg", "target", "ref", "hub_tps", "ticks", "vel", "power", "volts", "amps", "mark"};
    private static final int CAPACITY = 60000;
    private final double[][] data = new double[CAPACITY][];
    private int rows;
    private JSONObject header;

    RunLog() {
        for (int i = 0; i < CAPACITY; i++) data[i] = new double[COLUMNS.length];
    }

    void begin(String name, String plan, FlywheelConfig c, List<Segment> segments, boolean simulated) throws JSONException {
        rows = 0;
        JSONArray a = new JSONArray();
        for (Segment s : segments) a.put(s.toJson());
        header = new JSONObject().put("schema", 1).put("name", name).put("plan", plan).put("simulated", simulated)
                .put("unix", System.currentTimeMillis() / 1000).put("config", c.toJson()).put("segments", a);
    }

    boolean add(double... row) {
        if (rows == CAPACITY) return false;
        System.arraycopy(row, 0, data[rows++], 0, row.length);
        return true;
    }

    int size() { return rows; }

    void write(File dir, String name, String status) throws IOException {
        if (!dir.isDirectory() && !dir.mkdirs()) throw new IOException("cannot make " + dir);
        File part = new File(dir, name + ".part");
        try {
            writeRows(part, status);
            if (!part.renameTo(new File(dir, name))) throw new IOException("cannot rename " + part);
        } finally {
            // a full disk stays full with it.
            part.delete();
        }
    }

    private void writeRows(File part, String status) throws IOException {
        try (FileOutputStream file = new FileOutputStream(part);
             BufferedWriter w = new BufferedWriter(new OutputStreamWriter(file, "UTF-8"))) {
            w.write("#" + header + "\n");
            StringBuilder b = new StringBuilder();
            for (int i = 0; i < COLUMNS.length; i++) b.append(i == 0 ? "" : ",").append(COLUMNS[i]);
            w.write(b.append('\n').toString());
            for (int r = 0; r < rows; r++) {
                b.setLength(0);
                for (int i = 0; i < COLUMNS.length; i++) {
                    if (i > 0) b.append(',');
                    double v = data[r][i];
                    if (Double.isNaN(v)) continue;
                    if (v == Math.rint(v) && Math.abs(v) < 1e12) b.append((long) v);
                    else b.append(String.format(Locale.ROOT, "%.5f", v));
                }
                w.write(b.append('\n').toString());
            }
            w.write("#end," + rows + "," + status + "\n");
            w.flush();
            file.getFD().sync();
        }
    }
}
