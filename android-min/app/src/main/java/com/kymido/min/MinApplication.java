package com.kymido.min;

import android.app.Application;

/** v5：APK 里保留 Chaquopy 的 native 库与 Python 资产，但代码完全不碰它。
 *  判定：
 *   - 这版显示文字 → native lib 加载无碍，卡在 Chaquopy 初始化代码路径
 *   - 这版白屏   → 系统处理这个 APK 的 native 层就失败，任何嵌 Python 方案没戏
 */
public class MinApplication extends Application {
}
