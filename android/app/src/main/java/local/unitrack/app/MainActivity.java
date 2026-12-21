package local.unitrack.app;

import android.app.Activity;
import android.content.SharedPreferences;
import android.graphics.Color;
import android.os.Bundle;
import android.view.Gravity;
import android.view.View;
import android.webkit.WebResourceError;
import android.webkit.WebResourceRequest;
import android.webkit.WebSettings;
import android.webkit.WebView;
import android.webkit.WebViewClient;
import android.widget.Button;
import android.widget.EditText;
import android.widget.LinearLayout;
import android.widget.TextView;

/**
 * UniTrack mobile shell: a WebView that loads the UniTrack server running
 * on Hamza's PC over the home Wi-Fi (LAN). The server address is editable
 * and remembered, because a PC's LAN IP can change. All app logic and
 * data stay in the Python backend — this shell only displays it.
 */
public class MainActivity extends Activity {
    private static final String PREFS = "unitrack";
    private static final String KEY_URL = "server_url";
    private static final String DEFAULT_URL = "http://192.168.1.16:8766";
    private WebView webView;
    private LinearLayout fallback;
    private EditText urlInput;
    private boolean mainFrameFailed = false;

    @Override
    protected void onCreate(Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);
        SharedPreferences prefs = getSharedPreferences(PREFS, MODE_PRIVATE);
        String url = prefs.getString(KEY_URL, DEFAULT_URL);

        LinearLayout root = new LinearLayout(this);
        root.setOrientation(LinearLayout.VERTICAL);

        webView = new WebView(this);
        WebSettings settings = webView.getSettings();
        settings.setJavaScriptEnabled(true);
        settings.setDomStorageEnabled(true);
        settings.setDatabaseEnabled(true);
        webView.setWebViewClient(new WebViewClient() {
            @Override
            public void onReceivedError(WebView view, WebResourceRequest request,
                                        WebResourceError error) {
                if (request.isForMainFrame()) {
                    mainFrameFailed = true;
                    showFallback();
                }
            }

            @Override
            public void onPageFinished(WebView view, String pageUrl) {
                if (!mainFrameFailed) {
                    fallback.setVisibility(View.GONE);
                    webView.setVisibility(View.VISIBLE);
                }
            }
        });
        root.addView(webView, new LinearLayout.LayoutParams(
                LinearLayout.LayoutParams.MATCH_PARENT, 0, 1f));

        fallback = new LinearLayout(this);
        fallback.setOrientation(LinearLayout.VERTICAL);
        fallback.setGravity(Gravity.CENTER);
        fallback.setPadding(64, 64, 64, 64);
        fallback.setBackgroundColor(Color.rgb(8, 121, 99));
        TextView title = new TextView(this);
        title.setText("UniTrack");
        title.setTextColor(Color.WHITE);
        title.setTextSize(32);
        title.setGravity(Gravity.CENTER);
        fallback.addView(title);
        TextView help = new TextView(this);
        help.setText("PC server nahi mila.\nPhone aur PC aik hi Wi-Fi par rakho,\nPC par UniTrack chalao, phir address check karo:");
        help.setTextColor(Color.WHITE);
        help.setGravity(Gravity.CENTER);
        fallback.addView(help);
        urlInput = new EditText(this);
        urlInput.setText(url);
        urlInput.setSingleLine(true);
        urlInput.setTextColor(Color.WHITE);
        fallback.addView(urlInput);
        Button connect = new Button(this);
        connect.setText("Connect");
        connect.setOnClickListener(v -> {
            String entered = urlInput.getText().toString().trim();
            if (!entered.startsWith("http://") && !entered.startsWith("https://")) {
                entered = "http://" + entered;
            }
            prefs.edit().putString(KEY_URL, entered).apply();
            mainFrameFailed = false;
            fallback.setVisibility(View.GONE);
            webView.setVisibility(View.VISIBLE);
            webView.loadUrl(entered);
        });
        fallback.addView(connect);
        fallback.setVisibility(View.GONE);
        root.addView(fallback, new LinearLayout.LayoutParams(
                LinearLayout.LayoutParams.MATCH_PARENT, 0, 1f));

        setContentView(root);
        webView.loadUrl(url);
    }

    private void showFallback() {
        webView.setVisibility(View.GONE);
        fallback.setVisibility(View.VISIBLE);
    }

    @Override
    public void onBackPressed() {
        if (webView != null && webView.canGoBack()) {
            webView.goBack();
        } else {
            super.onBackPressed();
        }
    }
}
