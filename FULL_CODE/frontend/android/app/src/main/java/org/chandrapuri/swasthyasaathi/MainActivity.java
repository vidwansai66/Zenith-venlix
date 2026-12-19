package org.chandrapuri.swasthyasaathi;

import android.animation.Animator;
import android.animation.AnimatorListenerAdapter;
import android.animation.ObjectAnimator;
import android.animation.PropertyValuesHolder;
import android.content.res.Configuration;
import android.graphics.Color;
import android.os.Bundle;
import android.os.Handler;
import android.os.Looper;
import android.view.View;
import android.view.ViewTreeObserver;
import android.view.animation.DecelerateInterpolator;
import android.webkit.WebView;

import androidx.core.graphics.Insets;
import androidx.core.splashscreen.SplashScreen;
import androidx.core.view.ViewCompat;
import androidx.core.view.WindowCompat;
import androidx.core.view.WindowInsetsCompat;
import androidx.core.view.WindowInsetsControllerCompat;

import com.getcapacitor.BridgeActivity;
import org.chandrapuri.swasthyasaathi.ai.SwasthyaAiPlugin;
import org.chandrapuri.swasthyasaathi.ocr.OfflineOcrPlugin;

public class MainActivity extends BridgeActivity {
    private static final long SPLASH_MIN_DURATION_MS = 950L;
    private static final long SPLASH_FADE_DURATION_MS = 240L;

    private volatile boolean splashHoldComplete = false;
    private boolean lastImeVisible = false;
    private ViewTreeObserver.OnGlobalLayoutListener imeObserver;

    @Override
    protected void onCreate(Bundle savedInstanceState) {
        SplashScreen splashScreen = SplashScreen.installSplashScreen(this);
        splashScreen.setKeepOnScreenCondition(() -> !splashHoldComplete);
        new Handler(Looper.getMainLooper()).postDelayed(() -> splashHoldComplete = true, SPLASH_MIN_DURATION_MS);

        splashScreen.setOnExitAnimationListener(splashScreenViewProvider -> {
            View splashView = splashScreenViewProvider.getView();
            ObjectAnimator exitAnim = ObjectAnimator.ofPropertyValuesHolder(
                splashView,
                PropertyValuesHolder.ofFloat(View.ALPHA, 1f, 0f),
                PropertyValuesHolder.ofFloat(View.SCALE_X, 1f, 1.04f),
                PropertyValuesHolder.ofFloat(View.SCALE_Y, 1f, 1.04f)
            );
            exitAnim.setDuration(SPLASH_FADE_DURATION_MS);
            exitAnim.setInterpolator(new DecelerateInterpolator());
            exitAnim.addListener(new AnimatorListenerAdapter() {
                @Override
                public void onAnimationEnd(Animator animation) {
                    splashScreenViewProvider.remove();
                }

                @Override
                public void onAnimationCancel(Animator animation) {
                    splashScreenViewProvider.remove();
                }
            });
            exitAnim.start();
        });

        registerPlugin(OfflineVoicePlugin.class);
        registerPlugin(ReadAloudPlugin.class);
        registerPlugin(SwasthyaAiPlugin.class);
        registerPlugin(OfflineOcrPlugin.class);
        registerPlugin(EmergencyCallPlugin.class);
        registerPlugin(GsmGatewayPlugin.class);
        registerPlugin(LocalSyncRelayPlugin.class);
        super.onCreate(savedInstanceState);

        int nightMask = getResources().getConfiguration().uiMode & Configuration.UI_MODE_NIGHT_MASK;
        boolean isDark = nightMask == Configuration.UI_MODE_NIGHT_YES;
        int canvasColor = Color.parseColor(isDark ? "#090E1A" : "#F6FAFC");

        View contentView = findViewById(android.R.id.content);
        if (contentView != null) {
            contentView.setBackgroundColor(canvasColor);
        }

        // Observe IME visibility cleanly without modifying padding or colliding with Capacitor SystemBars.
        View decorView = getWindow().getDecorView();
        WindowInsetsControllerCompat insetsController = WindowCompat.getInsetsController(getWindow(), decorView);
        if (insetsController != null) {
            insetsController.setAppearanceLightStatusBars(!isDark);
            insetsController.setAppearanceLightNavigationBars(!isDark);
        }
        imeObserver = () -> {
            WindowInsetsCompat rootInsets = ViewCompat.getRootWindowInsets(decorView);
            if (rootInsets == null) return;
            Insets bars = rootInsets.getInsets(WindowInsetsCompat.Type.systemBars());
            Insets ime = rootInsets.getInsets(WindowInsetsCompat.Type.ime());
            boolean imeVisible = rootInsets.isVisible(WindowInsetsCompat.Type.ime()) && ime.bottom > bars.bottom;
            if (imeVisible != lastImeVisible) {
                lastImeVisible = imeVisible;
                WebView webView = getBridge() != null ? getBridge().getWebView() : null;
                if (webView != null) {
                    final boolean open = imeVisible;
                    webView.post(() -> webView.evaluateJavascript(
                        "window.dispatchEvent(new CustomEvent('swasthya:ime', { detail: { open: " + open + " } }));",
                        null
                    ));
                }
            }
        };
        decorView.getViewTreeObserver().addOnGlobalLayoutListener(imeObserver);
    }

    @Override
    public void onDestroy() {
        View decorView = getWindow() != null ? getWindow().getDecorView() : null;
        if (decorView != null && imeObserver != null) {
            decorView.getViewTreeObserver().removeOnGlobalLayoutListener(imeObserver);
            imeObserver = null;
        }
        super.onDestroy();
    }
}
