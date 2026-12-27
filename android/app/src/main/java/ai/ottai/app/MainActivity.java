package ai.ottai.app;

import android.Manifest;
import android.app.Activity;
import android.app.AlertDialog;
import android.content.Intent;
import android.content.SharedPreferences;
import android.content.pm.PackageManager;
import android.net.Uri;
import android.os.Bundle;
import android.speech.RecognitionListener;
import android.speech.RecognizerIntent;
import android.speech.SpeechRecognizer;
import android.speech.tts.TextToSpeech;
import android.speech.tts.UtteranceProgressListener;
import android.view.WindowManager;
import android.webkit.JavascriptInterface;
import android.webkit.WebResourceError;
import android.webkit.WebResourceRequest;
import android.webkit.WebView;
import android.webkit.WebViewClient;
import android.widget.EditText;
import org.json.JSONObject;
import java.util.ArrayList;

/** Shows the Ottai web app and provides native speech in and out. */
public class MainActivity extends Activity {
    private WebView web;
    private SpeechRecognizer recognizer;
    private TextToSpeech tts;
    private Uri server;

    @Override
    protected void onCreate(Bundle state) {
        super.onCreate(state);
        getWindow().addFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON);
        web = new WebView(this);
        web.getSettings().setJavaScriptEnabled(true);
        web.getSettings().setDomStorageEnabled(true);
        web.addJavascriptInterface(new Bridge(), "OttaiNative");
        web.setWebViewClient(new WebViewClient() {
            @Override
            public boolean shouldOverrideUrlLoading(WebView view, WebResourceRequest request) {
                Uri url = request.getUrl();
                if (server != null && url.getAuthority() != null && url.getAuthority().equals(server.getAuthority())) return false;
                startActivity(new Intent(Intent.ACTION_VIEW, url));  // other sites never get the bridge
                return true;
            }

            @Override
            public void onReceivedError(WebView view, WebResourceRequest request, WebResourceError error) {
                if (request.isForMainFrame()) askForLink("Could not connect. Check the link.");
            }
        });
        setContentView(web);
        tts = new TextToSpeech(this, status -> { });
        tts.setOnUtteranceProgressListener(new UtteranceProgressListener() {
            @Override public void onStart(String id) { }
            @Override public void onDone(String id) { js("window.onSpoken&&onSpoken()"); }
            @Override public void onError(String id) { js("window.onSpoken&&onSpoken()"); }
        });
        if (checkSelfPermission(Manifest.permission.RECORD_AUDIO) != PackageManager.PERMISSION_GRANTED) {
            requestPermissions(new String[]{Manifest.permission.RECORD_AUDIO}, 1);
        }
        String link = getPreferences(MODE_PRIVATE).getString("link", "");
        if (link.isEmpty()) askForLink("Paste the link Ottai printed on your computer");
        else open(link);
    }

    private void open(String link) {
        server = Uri.parse(link);
        web.loadUrl(link);
    }

    private void askForLink(String title) {
        EditText input = new EditText(this);
        input.setHint("http://192.168.1.10:8765/#token");
        SharedPreferences prefs = getPreferences(MODE_PRIVATE);
        input.setText(prefs.getString("link", ""));
        new AlertDialog.Builder(this).setTitle(title).setView(input).setCancelable(false)
            .setPositiveButton("Connect", (dialog, which) -> {
                String link = input.getText().toString().trim();
                if (!link.startsWith("http://") && !link.startsWith("https://")) {
                    askForLink("The link must start with http:// or https://");
                    return;
                }
                prefs.edit().putString("link", link).apply();
                open(link);
            }).show();
    }

    private void js(String code) {
        runOnUiThread(() -> web.evaluateJavascript(code, null));
    }

    private void stopListening() {
        if (recognizer != null) {
            recognizer.destroy();
            recognizer = null;
        }
    }

    private void startListening() {
        stopListening();
        if (!SpeechRecognizer.isRecognitionAvailable(this)
                || checkSelfPermission(Manifest.permission.RECORD_AUDIO) != PackageManager.PERMISSION_GRANTED) {
            return;
        }
        recognizer = SpeechRecognizer.createSpeechRecognizer(this);
        recognizer.setRecognitionListener(new RecognitionListener() {
            @Override public void onReadyForSpeech(Bundle b) { js("onListen(true)"); }
            @Override public void onResults(Bundle results) {
                ArrayList<String> words = results.getStringArrayList(SpeechRecognizer.RESULTS_RECOGNITION);
                if (words != null && !words.isEmpty()) js("onHeard(" + JSONObject.quote(words.get(0)) + ")");
                js("onListen(false)");
            }
            @Override public void onError(int error) { js("onListen(false)"); }
            @Override public void onBeginningOfSpeech() { }
            @Override public void onRmsChanged(float v) { }
            @Override public void onBufferReceived(byte[] bytes) { }
            @Override public void onEndOfSpeech() { }
            @Override public void onPartialResults(Bundle b) { }
            @Override public void onEvent(int type, Bundle b) { }
        });
        Intent intent = new Intent(RecognizerIntent.ACTION_RECOGNIZE_SPEECH);
        intent.putExtra(RecognizerIntent.EXTRA_LANGUAGE_MODEL, RecognizerIntent.LANGUAGE_MODEL_FREE_FORM);
        recognizer.startListening(intent);
    }

    class Bridge {
        @JavascriptInterface public void listen() { runOnUiThread(MainActivity.this::startListening); }
        @JavascriptInterface public void cancel() { runOnUiThread(MainActivity.this::stopListening); }
        @JavascriptInterface public void speak(String text) { tts.speak(text, TextToSpeech.QUEUE_FLUSH, null, "ottai"); }
        @JavascriptInterface public void hush() { tts.stop(); }
    }

    @Override
    protected void onPause() {
        super.onPause();
        stopListening();
        tts.stop();
        web.onPause();
    }

    @Override
    protected void onResume() {
        super.onResume();
        web.onResume();
        js("window.onListen&&(speaking=false,onListen(false))");
    }

    @Override
    protected void onDestroy() {
        tts.shutdown();
        super.onDestroy();
    }
}
