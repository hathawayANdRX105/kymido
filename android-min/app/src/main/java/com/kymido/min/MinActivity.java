package com.kymido.min;

import android.app.Activity;
import android.os.Bundle;
import android.view.Gravity;
import android.widget.TextView;

/** v5：包内有 Python native 库但代码不碰。 */
public class MinActivity extends Activity {

    @Override
    protected void onCreate(Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);
        TextView tv = new TextView(this);
        tv.setText("v5 带库不用测试\n\nAPK 里有 Python 的 native 库，\n但代码没有加载它。\n\n看到这行 = native 库存在不碍事。");
        tv.setTextSize(16);
        tv.setPadding(40, 80, 40, 40);
        tv.setGravity(Gravity.START);
        setContentView(tv);
    }
}
