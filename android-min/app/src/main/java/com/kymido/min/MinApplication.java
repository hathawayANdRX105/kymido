package com.kymido.min;

import android.app.Application;
import android.util.Log;

import com.chaquo.python.Python;
import com.chaquo.python.android.AndroidPlatform;

/** 最小 Chaquopy 测试：只验证 Python 运行时在 vivo 上能否初始化。
 *
 * 结果判定：装上后打开，屏幕显示
 *   "Python OK" —— Chaquopy 正常，kymido 闪退是宿主代码问题
 *   "Python FAIL: <异常>" —— Chaquopy 本身在这台设备初始化失败
 * 文本都直接显示在 Activity 上，不依赖任何日志通道。
 */
public class MinApplication extends Application {

    @Override
    public void onCreate() {
        super.onCreate();
        if (!Python.isStarted()) {
            try {
                Python.start(new AndroidPlatform(this));
            } catch (Throwable error) {
                // 让 MainActivity 读到失败原因
                MinActivity.result = "Python FAIL: " + error;
                return;
            }
        }
        MinActivity.result = "Python OK";
        Log.d("kymido-min", MinActivity.result);
    }
}
