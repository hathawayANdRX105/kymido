package com.kymido;

import android.Manifest;
import android.app.Activity;
import android.content.Intent;
import android.content.pm.PackageManager;
import android.os.Build;
import android.os.Bundle;
import android.webkit.WebView;

/** 唯一的界面：一个 WebView，指向本进程内 Python 服务的环回地址。 */
public class MainActivity extends Activity {

    private WebView webView;
    private boolean loadStarted;

    @Override
    @SuppressWarnings("deprecation")
    protected void onCreate(Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);
        webView = new WebView(this);
        webView.getSettings().setJavaScriptEnabled(true);
        webView.getSettings().setDomStorageEnabled(true);
        setContentView(webView);

        // Android 13+ 通知需要运行时权限；拒绝也不影响服务，只是没有常驻通知。
        if (Build.VERSION.SDK_INT >= 33
                && checkSelfPermission(Manifest.permission.POST_NOTIFICATIONS) != PackageManager.PERMISSION_GRANTED) {
            requestPermissions(new String[] {Manifest.permission.POST_NOTIFICATIONS}, 1);
        }

        startService(new Intent(this, KymidoService.class));
        if (savedInstanceState != null) {
            webView.restoreState(savedInstanceState);
            loadStarted = true;
        } else {
            // 端口由 Python 侧选定；在后台线程等就绪，再回 UI 线程加载（主线程不能阻塞）。
            // 等不到时把启动日志直接渲染在页面上：应用私有目录用户读不到，
            // 错误页自含日志内容，用户截图即可反馈。
            new Thread(() -> {
                String url = null;
                try {
                    url = ServerEndpoint.waitUntilReady() + "/";
                } catch (IllegalStateException notReady) {
                    final String log = readStartupLog();
                    runOnUiThread(() -> {
                        loadStarted = true;
                        webView.loadDataWithBaseURL(null, startupErrorHtml(log),
                                "text/html", "utf-8", null);
                    });
                    return;
                }
                final String ready = url;
                runOnUiThread(() -> {
                    loadStarted = true;
                    webView.loadUrl(ready);
                });
            }, "kymido-wait").start();
        }
    }

    /** 读启动日志（可能不存在或为空，都是合法状态）。 */
    private String readStartupLog() {
        try {
            java.io.File log = new java.io.File(getFilesDir(), "startup_error.log");
            if (!log.isFile()) {
                return "（无日志：Python 服务仍在启动中，或异常发生在更早阶段）";
            }
            byte[] bytes = new byte[(int) Math.min(log.length(), 65536)];
            try (java.io.FileInputStream in = new java.io.FileInputStream(log)) {
                int read = in.read(bytes);
                return new String(bytes, 0, Math.max(read, 0));
            }
        } catch (Exception error) {
            return "读取日志失败：" + error;
        }
    }

    /** 错误页：日志全文展示，用户长按可全选复制。 */
    private static String startupErrorHtml(String log) {
        String escaped = log.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;");
        return "<html><head><meta name='viewport' content='width=device-width, initial-scale=1'>"
                + "<style>body{font-family:monospace;padding:12px;font-size:12px;}"
                + "h3{font-family:sans-serif;}pre{white-space:pre-wrap;word-break:break-all;"
                + "background:#f4f4f4;padding:8px;border-radius:6px;}</style></head><body>"
                + "<h3>kymido 启动失败</h3>"
                + "<p>请截图此页面发给开发者（长按文字可复制）。</p>"
                + "<pre>" + escaped + "</pre></body></html>";
    }

    @Override
    protected void onSaveInstanceState(Bundle outState) {
        super.onSaveInstanceState(outState);
        if (loadStarted) {
            webView.saveState(outState);
        }
    }

    @Override
    protected void onPause() {
        super.onPause();
        webView.onPause();
    }

    @Override
    protected void onResume() {
        super.onResume();
        webView.onResume();
    }

    @Override
    protected void onDestroy() {
        webView.destroy();
        super.onDestroy();
    }
}
