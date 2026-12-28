package com.kymido.min;

import android.app.Activity;
import android.os.Bundle;
import android.view.Gravity;
import android.widget.TextView;

/** 最小测试界面：直接显示 Python 初始化结果，无 WebView、无 Service。 */
public class MinActivity extends Activity {

    static volatile String result = "starting...";

    @Override
    protected void onCreate(Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);
        TextView view = new TextView(this);
        view.setText("Kymido min test\n\n" + result);
        view.setTextSize(18);
        view.setPadding(48, 96, 48, 48);
        view.setGravity(Gravity.START);
        setContentView(view);
    }
}
