package com.kymido.blood;

import android.app.Activity;
import android.os.Bundle;
import android.os.Handler;
import android.os.Looper;
import android.util.Log;
import android.view.Gravity;
import android.view.ViewGroup;
import android.webkit.WebView;
import android.webkit.WebViewClient;
import android.widget.Button;
import android.widget.LinearLayout;
import android.widget.ScrollView;
import android.widget.TextView;

import java.io.File;
import java.io.FileOutputStream;
import java.io.IOException;
import java.io.InputStream;
import java.io.OutputStream;
import java.net.HttpURLConnection;
import java.net.URL;
import java.util.concurrent.atomic.AtomicInteger;

/**
 * 一个 Activity 装下整条链：解资源 → 起 Blood 服务线程 → 等 /healthz → WebView 加载。
 *
 * 这套写法刻意与 python/Chaquopy 版完全同形：native 库只在 System.loadLibrary 时进入，
 * 之后全部是普通 JNI 调用，没有任何子进程或运行时解压。
 */
public class MainActivity extends Activity {

    private static final String TAG = "kymido-blood";
    private static final int PORT = 3123;
    /** WebView 的 origin 里端口必须与监听端口一致，否则 SPA 的同源请求会被 CORS 拦。 */
    private static final String BASE_URL = "http://127.0.0.1:" + PORT;
    private static final AtomicInteger LOG_LINES = new AtomicInteger();

    private final Handler ui = new Handler(Looper.getMainLooper());
    private LinearLayout root;
    private ScrollView logScroll;
    private TextView logView;
    private TextView statusView;
    private WebView webView;

    @Override
    protected void onCreate(Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);
        root = new LinearLayout(this);
        root.setOrientation(LinearLayout.VERTICAL);
        statusView = new TextView(this);
        statusView.setTextSize(16);
        statusView.setPadding(28, 48, 28, 8);
        statusView.setText("kymido blood · 启动中");
        logView = new TextView(this);
        logView.setTextSize(12);
        logView.setGravity(Gravity.START);
        logView.setPadding(28, 8, 28, 8);
        logScroll = new ScrollView(this);
        logScroll.addView(logView, new ViewGroup.LayoutParams(
                ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT));
        Button reload = new Button(this);
        reload.setText("重新加载页面");
        reload.setOnClickListener(v -> loadInWebView());
        root.addView(statusView);
        root.addView(logScroll);
        root.addView(reload);
        setContentView(root);

        log("包名 " + getPackageName());
        log("文件目录 " + getFilesDir().getAbsolutePath());
        new Thread(this::boot, "kymido-boot").start();
    }

    // ── 启动链 ─────────────────────────────────────────────

    private void boot() {
        try {
            setStatus("解压前端资源…");
            int files = unpackWeb();
            log("前端资源 " + files + " 个文件 → files/web");

            setStatus("加载 native 库…");
            int abi = Native.version();
            log("libkymido.so 已加载，ABI=" + abi);

            setStatus("启动 Blood 服务…");
            Thread server = new Thread(() -> {
                log("http.serve 线程开始，端口 " + PORT);
                int rc = Native.start(PORT);
                log("http.serve 线程退出，rc=" + rc);
                setStatus("服务已退出（rc=" + rc + "）");
            }, "kymido-server");
            server.setDaemon(true);
            server.start();

            if (!waitHealthz(60)) {
                setStatus("服务 30 秒内没有响应 /healthz");
                log("healthz 超时");
                return;
            }
            log("healthz 就绪");
            setStatus("已就绪 · " + BASE_URL);
            ui.post(this::loadInWebView);
        } catch (Throwable error) {
            log("失败：" + error);
            for (StackTraceElement frame : error.getStackTrace()) {
                log("  at " + frame);
            }
            setStatus("启动失败：" + error);
        }
    }

    /** 把 assets/web（Vite 构建产物）解到 files/web；每次启动都覆盖，保证与 APK 同步。 */
    private int unpackWeb() throws IOException {
        String[] entries = getAssets().list("web");
        if (entries == null || entries.length == 0) {
            log("警告：assets/web 为空（APK 里没带前端）");
            return 0;
        }
        File target = new File(getFilesDir(), "web");
        deleteTree(target);
        int count = copyTree("web", target);
        return count;
    }

    private int copyTree(String assetPath, File target) throws IOException {
        String[] children = getAssets().list(assetPath);
        if (children == null || children.length == 0) {
            target.getParentFile().mkdirs();
            try (InputStream in = getAssets().open(assetPath);
                 OutputStream out = new FileOutputStream(target)) {
                byte[] buffer = new byte[16 * 1024];
                int n;
                int total = 0;
                while ((n = in.read(buffer)) > 0) {
                    out.write(buffer, 0, n);
                    total += n;
                }
                return 1;
            }
        }
        target.mkdirs();
        int count = 0;
        for (String child : children) {
            count += copyTree(assetPath + "/" + child, new File(target, child));
        }
        return count;
    }

    private static void deleteTree(File file) {
        if (!file.exists()) return;
        File[] children = file.listFiles();
        if (children != null) {
            for (File child : children) deleteTree(child);
        }
        file.delete();
    }

    /** 轮询 /healthz，直到 200 或超时（每 250ms 一次）。 */
    private boolean waitHealthz(int attempts) {
        for (int i = 0; i < attempts * 4; i++) {
            if (ping()) return true;
            try {
                Thread.sleep(250);
            } catch (InterruptedException interrupted) {
                Thread.currentThread().interrupt();
                return false;
            }
        }
        return false;
    }

    private boolean ping() {
        HttpURLConnection connection = null;
        try {
            connection = (HttpURLConnection) new URL(BASE_URL + "/healthz").openConnection();
            connection.setConnectTimeout(800);
            connection.setReadTimeout(800);
            connection.setRequestMethod("GET");
            int code = connection.getResponseCode();
            return code == 200;
        } catch (IOException unreachable) {
            return false;
        } finally {
            if (connection != null) connection.disconnect();
        }
    }

    // ── UI ─────────────────────────────────────────────────

    private void loadInWebView() {
        if (!ping()) {
            log("WebView 没加载：healthz 不通过");
            return;
        }
        if (webView == null) {
            webView = new WebView(this);
            webView.getSettings().setJavaScriptEnabled(true);
            webView.getSettings().setDomStorageEnabled(true);
            webView.setWebViewClient(new WebViewClient());
            root.addView(webView, new LinearLayout.LayoutParams(
                    ViewGroup.LayoutParams.MATCH_PARENT, 0, 1f));
        }
        webView.loadUrl(BASE_URL + "/");
        log("WebView 已加载 " + BASE_URL + "/");
    }

    private void setStatus(String text) {
        ui.post(() -> statusView.setText("kymido blood · " + text));
    }

    private void log(String line) {
        Log.i(TAG, line);
        ui.post(() -> {
            logView.append(line + "\n");
            logScroll.post(() -> logScroll.fullScroll(ScrollView.FOCUS_DOWN));
            LOG_LINES.incrementAndGet();
        });
    }

    @Override
    protected void onDestroy() {
        if (webView != null) {
            webView.destroy();
            webView = null;
        }
        super.onDestroy();
    }
}
