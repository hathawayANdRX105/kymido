package com.kymido.blood;

/**
 * Blood 后端的 JNI 入口。库名 libkymido.so，由 Blood 以
 * --target android-arm64 --emit cdylib 编译（libkymido.so 放 jniLibs/arm64-v8a）。
 *
 * 方法名与 Blood 侧的 @export 一一对应：
 *   Java_com_kymido_blood_Native_version(env, cls) -> int
 *   Java_com_kymido_blood_Native_start(env, cls, port, flags) -> int
 *
 * start 是阻塞的（http.serve 一直在跑），调用方必须在自己的线程里调用。
 *
 * 为什么没有 byte[] 参数：Blood 的 @export 把 [u8] 按 C ABI 展开成 (ptr, size_t)
 * 两个寄存器，而 JNI 的 byte[] 是单个 jbyteArray 对象引用 —— 参数对不上会崩。
 * 所以配置走文件（filesDir/upstream.conf），flags 第 0 位控制写日志、第 1 位控制读配置。
 */
public final class Native {
    static {
        System.loadLibrary("kymido");
    }

    private Native() {
    }

    public static native int version();

    public static native int start(int port, int flags);
}
