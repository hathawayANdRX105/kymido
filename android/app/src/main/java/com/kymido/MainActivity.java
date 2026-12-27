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
            new Thread(() -> {
                String url = ServerEndpoint.waitUntilReady() + "/";
                runOnUiThread(() -> {
                    loadStarted = true;
                    webView.loadUrl(url);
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
