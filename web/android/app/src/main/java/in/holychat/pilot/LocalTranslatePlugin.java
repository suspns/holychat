package in.holychat.pilot;
import com.getcapacitor.*;
import com.getcapacitor.annotation.CapacitorPlugin;
import com.google.mlkit.nl.translate.*;
import com.google.mlkit.common.model.DownloadConditions;

@CapacitorPlugin(name="LocalTranslate")
public class LocalTranslatePlugin extends Plugin {
    @PluginMethod
    public void translate(PluginCall call) {
        String from=call.getString("from",""), to=call.getString("to",""), text=call.getString("text","");
        if (!from.matches("en|hi|bn") || !to.matches("en|hi|bn") || text.length()>4096) {
            call.reject("Unsupported translation request");return;
        }
        Translator t=Translation.getClient(new TranslatorOptions.Builder().setSourceLanguage(from).setTargetLanguage(to).build());
        t.downloadModelIfNeeded(new DownloadConditions.Builder().requireWifi().build())
         .continueWithTask(task -> {
            if (!task.isSuccessful()) throw new IllegalStateException("Model unavailable");
            return t.translate(text);
         })
         .addOnSuccessListener(result -> {JSObject data=new JSObject();data.put("text",result);call.resolve(data);})
         .addOnFailureListener(error -> call.reject("Model unavailable. Connect to Wi-Fi and retry."))
         .addOnCompleteListener(task -> t.close());
    }
}
