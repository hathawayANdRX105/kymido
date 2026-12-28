package com.kymido.min;

import android.app.Activity;
import android.os.Bundle;
import android.os.Handler;
import android.os.Looper;
import android.view.Gravity;
import android.widget.TextView;

/** 诊断界面：实时显示每一步进度（App onCreate → Python.start → 结果）。
 *  Python 启动放在后台线程，主线程只负责把最新状态画出来——
 *  如果 Python.start 卡死，屏幕会停在「开始…」不返回，一眼定位。 */
public class MinActivity extends Activity {

    public static volatile String text = "Kymido min test\n\nwaiting…";
    private static volatile TextView view;
    private static final Handler main = new Handler(Looper.getMainLooper());

    static void update(String s) {
        text = s;
        main.post(() -> {
            if (view != null) view.setText(text);
        });
    }

    @Override
    protected void onCreate(Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);
        TextView tv = new TextView(this);
        tv.setText(text);
        tv.setTextSize(15);
        tv.setPadding(40, 80, 40, 40);
        tv.setGravity(Gravity.START);
        view = tv;
        setContentView(tv);
    }

    @Override
    protected void onResume() {
        super.onResume();
        if (view != null) view.setText(text);
    }
}
