package com.kymido.min;

import android.app.Activity;
import android.os.Bundle;
import android.view.Gravity;
import android.widget.TextView;

/** v3：完全去掉 Chaquopy。若这版能显示文字而 v2 不能，
 *  问题锁定在 Chaquopy（类加载或原生库）；若这版也白屏，
 *  问题在构建工具链本身。 */
public class MinActivity extends Activity {

    @Override
    protected void onCreate(Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);
        TextView tv = new TextView(this);
        tv.setText("v3 纯 Java 测试\n\n没有 Python。\n\n看到这行字 = 界面正常。");
        tv.setTextSize(16);
        tv.setPadding(40, 80, 40, 40);
        tv.setGravity(Gravity.START);
        setContentView(tv);
    }
}
