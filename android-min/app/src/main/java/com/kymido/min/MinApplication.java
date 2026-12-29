package com.kymido.min;

import android.app.Application;
import android.content.Context;
import android.os.Process;
import android.util.Log;

import com.chaquo.python.Python;
import com.chaquo.python.android.AndroidPlatform;

/** 每一步都实时上报到 MinActivity，卡住时屏幕停在哪一步就说明哪里出问题。 */
public class MinApplication extends Application {

    static void step(String s) {
        MinActivity.update(s);
        Log.d("kymido-min", s);
    }

    @Override
    protected void attachBaseContext(Context base) {
        super.attachBaseContext(base);
        step("attachBaseContext ✓");
    }

    @Override
    public void onCreate() {
        super.onCreate();
        step("Application onCreate ✓，起后台线程跑 Python.start…");

        new Thread(() -> {
            try {
                step("Python.isStarted() = " + Python.isStarted());
                long t0 = android.os.SystemClock.elapsedRealtime();
                Python.start(new AndroidPlatform(this));
                long ms = android.os.SystemClock.elapsedRealtime() - t0;
                step("Python.start ✓ (" + ms + " ms)");
                Python py = Python.getInstance();
                Object r = py.getModule("builtins").getattr("repr", "1+1").call();
                step("Python 计算 1+1 → " + r);
                step("=== 全部通过：Chaquopy 在这台设备正常 ===");
            } catch (Throwable e) {
                step("Python 失败: " + e.getClass().getSimpleName() + ": " + e.getMessage());
                step("=== 结论：Chaquopy 与设备不兼容 ===");
            }
        }, "min-test").start();
    }
}
