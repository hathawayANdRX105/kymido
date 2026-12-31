package com.kymido.blood;

/**
 * Blood 后端的 JNI 入口。库名 libkymido.so，由 Blood 以
 * --target android-arm64 --emit cdylib 编译（libkymido.so 放 jniLibs/arm64-v8a）。
 *
 * 方法名与 Blood 侧的 @export 一一对应：
 *   Java_com_kymido_blood_Native_version(env, cls) -> int
 *   Java_com_kymido_blood_Native_start(env, cls, port, logPath, key, url, model) -> int
 *
 * start 是阻塞的（http.serve 一直在跑），调用方必须在自己的线程里调用。
 * logPath / key / url / model 都是 UTF-8 字节；空数组表示不设。
 */
public final class Native {
    static {
        System.loadLibrary("kymido");
    }

    private Native() {
    }

    public static native int version();

    public static native int start(int port, byte[] logPath, byte[] upstreamKey,
                                   byte[] upstreamUrl, byte[] upstreamModel);
}
