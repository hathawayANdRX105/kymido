package com.kymido.blood;

import android.content.Context;
import android.util.Log;

import java.io.ByteArrayOutputStream;
import java.io.File;
import java.io.IOException;
import java.io.InputStream;
import java.nio.charset.StandardCharsets;
import java.util.ArrayList;
import java.util.List;
import java.util.concurrent.TimeUnit;

/**
 * 方案 A 的 shell 执行器：用 jniLibs 里可 exec 的 proot 跑 Alpine rootfs 里的命令。
 *
 * 为什么能 exec（Android 10+ / targetSdk 36）：
 *   Android 只禁 execve 自己「家目录」（data/data/...）里的文件；
 *   nativeLibraryDir（/data/app/.../lib/arm64）由安装器解出、只读，
 *   是 Google tracker 明示的合法 exec 位置（wrap.sh 与 AndCode 都走这条）。
 *   前提：gradle 里 useLegacyPackaging = true（让 .so 真解出来而不是留符号链接）。
 *
 * rootfs：filesDir/runtime/rootfs（APK assets/runtime/rootfs.tgz 启动时解压）。
 * proot 三件套：nativeLibraryDir 里的 libkymido_proot.so / _loader.so / libtalloc.so / libandroid-shmem.so。
 */
final class RuntimeShell {

    private static final String TAG = "kymido-blood";
    /** guest 内的 PATH（Alpine 默认），proot 不继承宿主 PATH。 */
    static final String GUEST_PATH =
            "/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin";

    static final class Result {
        final String output;
        final int exitCode;
        final boolean timedOut;

        Result(String output, int exitCode, boolean timedOut) {
            this.output = output;
            this.exitCode = exitCode;
            this.timedOut = timedOut;
        }
    }

    /** 运行时是否就绪（jniLibs 的 proot 在，rootfs 已解压）。 */
    static String ready(Context ctx) {
        File nativeLib = new File(ctx.getApplicationInfo().nativeLibraryDir);
        if (!new File(nativeLib, "libkymido_proot.so").canExecute()) {
            return "proot 不可执行：" + new File(nativeLib, "libkymido_proot.so")
                    + "（检查 useLegacyPackaging）";
        }
        File rootfs = new File(ctx.getFilesDir(), "runtime/rootfs");
        if (!new File(rootfs, "bin/sh").exists()) {
            return "rootfs 未解压（assets/runtime/rootfs.tgz 缺失或解压失败）";
        }
        return null;
    }

    /**
     * 在 proot + Alpine 里跑一条命令。
     *
     * @param command 要跑的 sh 命令串（guest 的 /bin/sh -c）
     * @param timeoutMs 超时（到点杀进程，timedOut=true）
     */
    static Result run(Context ctx, String command, long timeoutMs) {
        String notReady = ready(ctx);
        if (notReady != null) {
            return new Result(notReady, -1, false);
        }
        File nativeLib = new File(ctx.getApplicationInfo().nativeLibraryDir);
        File filesDir = ctx.getFilesDir();
        File rootfs = new File(filesDir, "runtime/rootfs");
        File workspace = new File(filesDir, "workspace");
        workspace.mkdirs();
        File prootTmp = new File(ctx.getCacheDir(), "proot-tmp");
        prootTmp.mkdirs();

        List<String> cmd = new ArrayList<>();
        cmd.add(new File(nativeLib, "libkymido_proot.so").getAbsolutePath());
        cmd.add("--kill-on-exit");
        cmd.add("--link2symlink");
        cmd.add("-0");                       // fake root：guest 里 uid=0，apk 这类工具要 root 语义
        cmd.add("-r"); cmd.add(rootfs.getAbsolutePath());
        cmd.add("-b"); cmd.add("/dev");
        cmd.add("-b"); cmd.add("/proc");
        cmd.add("-b"); cmd.add("/sys");
        cmd.add("-b"); cmd.add("/system");   // 宿主 toybox 兜底工具
        cmd.add("-b"); cmd.add(workspace.getAbsolutePath() + ":/workspace");
        cmd.add("-w"); cmd.add("/workspace");
        cmd.add("/bin/sh"); cmd.add("-c"); cmd.add(command);

        ProcessBuilder pb = new ProcessBuilder(cmd);
        pb.environment().clear();
        pb.environment().put("PATH", GUEST_PATH);
        // bionic 链接器要在 nativeLibraryDir 里找 libtalloc / libandroid-shmem。
        pb.environment().put("LD_LIBRARY_PATH", nativeLib.getAbsolutePath());
        pb.environment().put("PROOT_LOADER",
                new File(nativeLib, "libkymido_proot_loader.so").getAbsolutePath());
        pb.environment().put("PROOT_TMP_DIR", prootTmp.getAbsolutePath());
        pb.redirectErrorStream(true);

        Process process = null;
        try {
            process = pb.start();
            final Process p = process;
            Thread reaper = new Thread(() -> {
                try {
                    if (!p.waitFor(timeoutMs, TimeUnit.MILLISECONDS)) p.destroyForcibly();
                } catch (InterruptedException ignored) {
                    Thread.currentThread().interrupt();
                }
            }, "shell-timeout");
            reaper.setDaemon(true);
            reaper.start();

            ByteArrayOutputStream buf = new ByteArrayOutputStream();
            try (InputStream in = p.getInputStream()) {
                byte[] chunk = new byte[8192];
                int n;
                while ((n = in.read(chunk)) > 0) buf.write(chunk, 0, n);
            }
            boolean finished = p.waitFor(5, TimeUnit.SECONDS);
            if (!finished) p.destroyForcibly();
            int code = finished ? p.exitValue() : -1;
            boolean timedOut = code == -1;
            String out = buf.toString("UTF-8");
            if (timedOut && out.isEmpty()) out = "（超时 " + timeoutMs + "ms，已终止）";
            return new Result(out, code, timedOut);
        } catch (IOException | InterruptedException fail) {
            Log.w(TAG, "shell 运行失败", fail);
            return new Result("运行失败：" + fail, -1, false);
        } finally {
            if (process != null) process.destroyForcibly();
        }
    }
}
