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
            // 等不到时显示错误页而不是白屏：Python 端异常已由 KymidoService 落盘。
            new Thread(() -> {
                String url = null;
                try {
                    url = ServerEndpoint.waitUntilReady() + "/";
                } catch (IllegalStateException notReady) {
                    runOnUiThread(() -> webView.loadData(
                            "<html><body style='font-family:sans-serif;padding:2em'>"
                                    + "<h3>kymido 启动失败</h3>"
                                    + "<p>服务 30 秒内未就绪。异常已写入应用私有目录 "
                                    + "files/startup_error.log。</p></body></html>", "text/html", "utf-8"));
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
