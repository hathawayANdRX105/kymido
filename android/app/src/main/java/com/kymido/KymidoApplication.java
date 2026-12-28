package com.kymido;

import android.app.Application;

import com.chaquo.python.Python;
import com.chaquo.python.android.AndroidPlatform;

/** 自定义 Application：Chaquopy 运行时初始化失败时落盘日志，不让进程无声闪退。
 *
 * PyApplication.onCreate 里调用 Python.start(AndroidPlatform)；vivo 等设备上若
 * dlopen libpython 或解包 assets 失败，异常会直接杀进程，用户只看到闪退。
 * 这里改为先手工 Python.start：失败时写 files/startup_error.log 再重新抛出
 * ——异常仍会传播（Python 运行时不可用时应用无法继续），但原因可以事后读取。
 */
public class KymidoApplication extends Application {

    @Override
    public void onCreate() {
        super.onCreate();
        // 所有未捕获异常先落盘再交给系统默认处理：即使最终仍闪退，
        // 下一次启动的错误页也能读到上一次的崩溃原因（MainActivity 渲染日志）。
        final Thread.UncaughtExceptionHandler system =
                Thread.getDefaultUncaughtExceptionHandler();
        Thread.setDefaultUncaughtExceptionHandler((thread, error) -> {
            recordStartupError(error);
            if (system != null) {
                system.uncaughtException(thread, error);
            }
        });
        if (!Python.isStarted()) {
            try {
                Python.start(new AndroidPlatform(this));
            } catch (Throwable error) {
                // Python 运行时不可用时不再重抛：重抛会让进程死在 MainActivity 之前，
                // 用户永远只能看到闪退。吞掉异常让界面起来，错误页会显示这里的日志。
                recordStartupError(error);
            }
        }
    }

    /** Python 运行时启动异常落盘：filesDir/startup_error.log（与 KymidoService 同一文件）。 */
    private void recordStartupError(Throwable error) {
        try (java.io.FileWriter out = new java.io.FileWriter(
                new java.io.File(getFilesDir(), "startup_error.log"), true)) {
            out.write(new java.util.Date() + " [Application] " + error + "\n");
            for (java.lang.StackTraceElement frame : error.getStackTrace()) {
                out.write("  at " + frame + "\n");
            }
            Throwable cause = error.getCause();
            while (cause != null) {
                out.write("  caused by " + cause + "\n");
                cause = cause.getCause();
            }
        } catch (java.io.IOException ignored) {
        }
    }
}
