package com.kymido;

/** 记录 Python 服务实际监听的环回端口，供 WebView 与 UI 读取。 */
public final class ServerEndpoint {

    /** Python 侧 `apps.mobile.android.DEFAULT_PORT`；port=0 时会被实际端口替换。 */
    private static volatile int port = 0;

    private ServerEndpoint() {
    }

    /** 服务就绪后写入实际端口。 */
    static void setPort(int value) {
        port = value;
    }

    /** 等待服务就绪（最多 30 秒），返回 `http://127.0.0.1:<port>`。 */
    static String waitUntilReady() {
        for (int attempt = 0; attempt < 600; attempt++) {
            int current = port;
            if (current > 0) {
                return "http://127.0.0.1:" + current;
            }
            try {
                Thread.sleep(50);
            } catch (InterruptedException interrupted) {
                Thread.currentThread().interrupt();
                break;
            }
        }
        throw new IllegalStateException("KymidoServerNotReady");
    }
}
