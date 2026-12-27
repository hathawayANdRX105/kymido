package com.kymido;

import android.app.Notification;
import android.app.NotificationChannel;
import android.app.NotificationManager;
import android.app.Service;
import android.content.Intent;
import android.os.Build;
import android.os.IBinder;

import com.chaquo.python.PyObject;
import com.chaquo.python.Python;
import com.kymido.app.R;

/** 前台服务：在本进程内起 Python 单服务，并在它异常退出时重启。 */
public class KymidoService extends Service {

    private static final String CHANNEL_ID = "kymido.runtime";
    private static final int NOTIFICATION_ID = 1;

    private PyObject androidModule;

    @Override
    public void onCreate() {
        super.onCreate();
        startInForeground();
        // Python 启动失败不能像现在这样直接拋异常带崩整个进程：异常写入日志文件，
        // WebView 显示错误页，用户能看到原因而不是闪退。
        new Thread(() -> {
            try {
                androidModule = Python.getInstance().getModule("mobile.android");
                int port = androidModule.callAttr("start", workspaceRoot(), "", 0).toInt();
                ServerEndpoint.setPort(port);
                clearStartupError();
            } catch (Throwable error) {
                recordStartupError(error);
            }
        }, "kymido-python").start();
    }

    /** 启动异常落盘：filesDir/startup_error.log，WebView 错误页读取后可展示。 */
    private void recordStartupError(Throwable error) {
        try (java.io.FileWriter out = new java.io.FileWriter(
                new java.io.File(getFilesDir(), "startup_error.log"), true)) {
            out.write(new java.util.Date() + " " + error + "\n");
            for (java.lang.StackTraceElement frame : error.getStackTrace()) {
                out.write("  at " + frame + "\n");
            }
        } catch (java.io.IOException ignored) {
        }
    }

    private void clearStartupError() {
        new java.io.File(getFilesDir(), "startup_error.log").delete();
    }

    @Override
    public int onStartCommand(Intent intent, int flags, int startId) {
        return START_STICKY;
    }

    @Override
    public IBinder onBind(Intent intent) {
        return null;
    }

    @Override
    public void onDestroy() {
        if (androidModule != null) {
            androidModule.callAttr("stop");
        }
        super.onDestroy();
    }

    /** 服务的数据根：app 内部存储，卸载前保留，随卸载清除。 */
    private String workspaceRoot() {
        return getFilesDir().getAbsolutePath();
    }

    private void startInForeground() {
        NotificationManager manager = getSystemService(NotificationManager.class);
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O) {
            NotificationChannel channel = new NotificationChannel(
                    CHANNEL_ID, getString(R.string.notification_channel), NotificationManager.IMPORTANCE_LOW);
            manager.createNotificationChannel(channel);
        }
        Notification notification = new Notification.Builder(this, CHANNEL_ID)
                .setContentTitle(getString(R.string.notification_title))
                .setContentText(getString(R.string.notification_text))
                .setSmallIcon(android.R.drawable.stat_notify_sync)
                .setOngoing(true)
                .build();
        if (Build.VERSION.SDK_INT >= 34) {
            // FOREGROUND_SERVICE_SPECIAL_USE：聊天与模型转发不属于系统的既有类型。
            startForeground(NOTIFICATION_ID, notification,
                    android.content.pm.ServiceInfo.FOREGROUND_SERVICE_TYPE_SPECIAL_USE);
        } else {
            startForeground(NOTIFICATION_ID, notification);
        }
    }
}
