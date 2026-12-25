package mosso.flywheel.ftc;

import android.content.Context;

import com.qualcomm.robotcore.util.WebHandlerManager;

import org.firstinspires.ftc.ftccommon.external.WebHandlerRegistrar;

import java.io.ByteArrayInputStream;
import java.util.HashMap;
import java.util.Map;

import fi.iki.elonen.NanoHTTPD;
import mosso.flywheel.TunerApi;

// adds pages to the SDK web server on port 8080. no new server or port is necessary.
public final class FlywheelWeb {
    private FlywheelWeb() {}

    @WebHandlerRegistrar
    public static void register(Context context, WebHandlerManager manager) {
        TunerApi api = new TunerApi(Flywheel.directory());
        for (String path : TunerApi.PATHS) manager.register(path, session -> respond(api, session));
    }

    private static NanoHTTPD.Response respond(TunerApi api, NanoHTTPD.IHTTPSession session)
            throws java.io.IOException, NanoHTTPD.ResponseException {
        String body = "";
        if (session.getMethod() == NanoHTTPD.Method.POST) {
            Map<String, String> files = new HashMap<>();
            session.parseBody(files);
            body = files.containsKey("postData") ? files.get("postData") : "";
        }
        TunerApi.Reply r = api.handle(session.getMethod().name(), session.getUri(), session.getQueryParameterString(), body,
                "1".equals(session.getHeaders().get("x-flywheel")));
        NanoHTTPD.Response out = NanoHTTPD.newFixedLengthResponse(NanoHTTPD.Response.Status.lookup(r.code), r.mime,
                new ByteArrayInputStream(r.body), r.body.length);
        out.addHeader("Cache-Control", "no-store");
        return out;
    }
}
