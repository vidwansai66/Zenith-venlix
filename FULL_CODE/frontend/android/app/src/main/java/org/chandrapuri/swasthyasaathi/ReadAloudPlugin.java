package org.chandrapuri.swasthyasaathi;

import android.os.Bundle;
import android.speech.tts.TextToSpeech;
import android.speech.tts.UtteranceProgressListener;

import com.getcapacitor.JSObject;
import com.getcapacitor.Plugin;
import com.getcapacitor.PluginCall;
import com.getcapacitor.PluginMethod;
import com.getcapacitor.annotation.CapacitorPlugin;

import java.util.Locale;
import java.util.UUID;
import java.util.concurrent.CountDownLatch;
import java.util.concurrent.TimeUnit;

@CapacitorPlugin(name = "ReadAloud")
public class ReadAloudPlugin extends Plugin {
    private final Object lock = new Object();
    private TextToSpeech tts;
    private volatile boolean initialized = false;
    private volatile boolean initSuccess = false;
    private CountDownLatch initLatch;

    private boolean ensureTtsInitialized() {
        synchronized (lock) {
            if (initialized) {
                return initSuccess && tts != null;
            }
            if (initLatch == null) {
                initLatch = new CountDownLatch(1);
                tts = new TextToSpeech(getContext(), status -> {
                    initSuccess = (status == TextToSpeech.SUCCESS);
                    initialized = true;
                    if (initSuccess && tts != null) {
                        tts.setOnUtteranceProgressListener(new UtteranceProgressListener() {
                            @Override
                            public void onStart(String utteranceId) {}

                            @Override
                            public void onDone(String utteranceId) {
                                JSObject evt = new JSObject();
                                evt.put("utteranceId", utteranceId);
                                notifyListeners("readAloudDone", evt);
                            }

                            @Override
                            public void onError(String utteranceId) {
                                JSObject evt = new JSObject();
                                evt.put("utteranceId", utteranceId);
                                notifyListeners("readAloudDone", evt);
                            }
                        });
                    }
                    initLatch.countDown();
                });
            }
        }
        try {
            initLatch.await(4, TimeUnit.SECONDS);
        } catch (InterruptedException e) {
            Thread.currentThread().interrupt();
            return false;
        }
        return initialized && initSuccess && tts != null;
    }

    private Locale parseLocale(String langTag) {
        String clean = (langTag == null || langTag.trim().isEmpty()) ? "en-IN" : langTag.trim();
        Locale loc = Locale.forLanguageTag(clean);
        if (loc == null || loc.getLanguage().isEmpty()) {
            return Locale.forLanguageTag("en-IN");
        }
        return loc;
    }

    private boolean checkLocaleAvailable(Locale locale) {
        if (tts == null) return false;
        int res = tts.isLanguageAvailable(locale);
        return res >= TextToSpeech.LANG_AVAILABLE;
    }

    @PluginMethod
    public void isLanguageAvailable(PluginCall call) {
        String lang = call.getString("lang", "en-IN");
        if (!ensureTtsInitialized()) {
            JSObject out = new JSObject();
            out.put("available", false);
            out.put("lang", lang);
            call.resolve(out);
            return;
        }
        Locale locale = parseLocale(lang);
        boolean available = checkLocaleAvailable(locale);
        JSObject out = new JSObject();
        out.put("available", available);
        out.put("lang", locale.toLanguageTag());
        call.resolve(out);
    }

    @PluginMethod
    public void speak(PluginCall call) {
        String text = call.getString("text", "");
        String lang = call.getString("lang", "en-IN");
        if (text == null || text.trim().isEmpty()) {
            call.reject("Text is required for read aloud.");
            return;
        }
        if (!ensureTtsInitialized()) {
            JSObject out = new JSObject();
            out.put("spoken", false);
            out.put("available", false);
            out.put("lang", lang);
            call.resolve(out);
            return;
        }

        Locale locale = parseLocale(lang);
        if (!checkLocaleAvailable(locale)) {
            JSObject out = new JSObject();
            out.put("spoken", false);
            out.put("available", false);
            out.put("lang", locale.toLanguageTag());
            call.resolve(out);
            return;
        }

        tts.setLanguage(locale);
        String utteranceId = "ra-" + UUID.randomUUID();
        Bundle params = new Bundle();
        params.putString(TextToSpeech.Engine.KEY_PARAM_UTTERANCE_ID, utteranceId);
        int status = tts.speak(text.trim(), TextToSpeech.QUEUE_FLUSH, params, utteranceId);
        JSObject out = new JSObject();
        out.put("spoken", status == TextToSpeech.SUCCESS);
        out.put("available", true);
        out.put("lang", locale.toLanguageTag());
        out.put("utteranceId", utteranceId);
        call.resolve(out);
    }

    @PluginMethod
    public void stop(PluginCall call) {
        if (tts != null) {
            tts.stop();
        }
        JSObject out = new JSObject();
        out.put("stopped", true);
        call.resolve(out);
    }

    @Override
    protected void handleOnDestroy() {
        synchronized (lock) {
            if (tts != null) {
                try {
                    tts.stop();
                    tts.shutdown();
                } catch (Exception ignored) {
                }
                tts = null;
                initialized = false;
                initSuccess = false;
            }
        }
        super.handleOnDestroy();
    }
}
