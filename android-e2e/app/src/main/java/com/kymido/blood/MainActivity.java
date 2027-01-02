package com.kymido.blood;

import android.app.Activity;
import android.content.ContentValues;
import android.net.Uri;
import android.os.Build;
import android.os.Bundle;
import android.os.Handler;
import android.os.Looper;
import android.provider.MediaStore;
import android.util.Log;
import android.view.Gravity;
import android.view.ViewGroup;
import android.webkit.WebView;
import android.webkit.WebViewClient;
import android.widget.Button;
import android.widget.EditText;
import android.widget.LinearLayout;
import android.widget.ScrollView;
import android.widget.TextView;

import java.io.File;
import java.io.FileOutputStream;
import java.io.IOException;
import java.io.InputStream;
import java.io.OutputStream;
import java.net.HttpURLConnection;
import java.net.URL;
import java.text.SimpleDateFormat;
import java.util.Date;
import java.util.Locale;

/**
 * 分阶段诊断壳：每一步先把进度写进日志文件，再往下走。
 *
 * 闪退时进程直接没了，Java 的 catch 抓不到 native 的 trap，屏幕日志也留不下；
 * 所以每个阶段都 fsync 一个文件（应用私有目录 + 公共 Download），
 * 崩溃点就是文件里最后一行。
 *
 * 阶段：
 *   0 进程起来        Activity.onCreate 跑完，UI 已 setContentView
 *   1 UI 可用         能 log、能改状态文本
 *   2 native 已加载   System.loadLibrary("kymido") 返回
 *   3 JNI 可调用      Native.version() 返回值
 *   4 服务线程已启动   Native.start() 线程 start() 返回
 *   5 serve 在跑      /healthz 200
 *   6 WebView 已加载
 */
public class MainActivity extends Activity {

    private static final String TAG = "kymido-blood";
    private static final int PORT = 3123;
    private static final String BASE_URL = "http://127.0.0.1:" + PORT;
    private static final String LOG_NAME = "kymido-boot.log";
    /** 上游配置存在 SharedPreferences：密钥不进代码、不打进 APK。 */
    private static final String PREFS = "kymido";
    private static final String PREF_KEY = "upstream_key";
    private static final String PREF_URL = "upstream_url";
    private static final String PREF_MODEL = "upstream_model";
    /** 默认上游：key 由用户在界面上填。 */
    private static final String DEFAULT_URL = "https://api.hcnsec.cn";
    private static final String DEFAULT_MODEL = "auto";

    private final Handler ui = new Handler(Looper.getMainLooper());
    private LinearLayout root;
    private ScrollView logScroll;
    private TextView logView;
    private TextView statusView;
    private WebView webView;

    /** 同时写私有文件与公共 Download；后者是 Termux 里唯一读得到的路径。 */
    private File privateLog;
    /** 传给 native 的日志路径：和 Java 侧同一个文件，两边按时间顺序交错。 */
    private String logPath;
    private Uri publicLogUri;
    private android.content.SharedPreferences prefs;

    @Override
    protected void onCreate(Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);

        prefs = getSharedPreferences(PREFS, MODE_PRIVATE);
        privateLog = new File(getFilesDir(), LOG_NAME);
        logPath = privateLog.getAbsolutePath();

        Thread.setDefaultUncaughtExceptionHandler((t, e) -> {
            stage("崩溃 " + t.getName() + "：" + e);
            for (StackTraceElement f : e.getStackTrace()) stage("  at " + f);
            stage("进程将退出");
            android.os.Process.killProcess(android.os.Process.myPid());
        });

        try {
            root = new LinearLayout(this);
            root.setOrientation(LinearLayout.VERTICAL);
            statusView = new TextView(this);
            statusView.setTextSize(16);
            statusView.setPadding(28, 48, 28, 8);
            statusView.setText("kymido blood · 启动中");
            logView = new TextView(this);
            logView.setTextSize(12);
            logView.setGravity(Gravity.START);
            logView.setPadding(28, 8, 28, 8);
            logScroll = new ScrollView(this);
            logScroll.addView(logView, new ViewGroup.LayoutParams(
                    ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT));
            LinearLayout buttons = new LinearLayout(this);
            buttons.setOrientation(LinearLayout.HORIZONTAL);
            Button reload = new Button(this);
            reload.setText("重新加载页面");
            reload.setOnClickListener(v -> loadInWebView());
            Button settings = new Button(this);
            settings.setText("模型设置");
            settings.setOnClickListener(v -> showUpstreamDialog());
            Button shellBtn = new Button(this);
            shellBtn.setText("测试 Shell");
            shellBtn.setOnClickListener(v -> runShellProbe());
            for (Button b : new Button[] { reload, settings, shellBtn }) {
                buttons.addView(b,
                        new LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1f));
            }
            root.addView(statusView);
            // 关键：日志区必须有 height=0 + weight，否则 200 行日志把剩余高度全占掉，
            // WebView(weight=1) 分到 0 高度 —— 屏幕上就是一片白。日志 1 份、WebView 5 份。
            root.addView(logScroll, new LinearLayout.LayoutParams(
                    ViewGroup.LayoutParams.MATCH_PARENT, 0, 1f));
            root.addView(buttons);
            setContentView(root);
        } catch (Throwable error) {
            stage("阶段0 UI 构造失败：" + error);
            throw error;
        }

        stage("阶段0 进程起来 · " + Build.MODEL + " / API " + Build.VERSION.SDK_INT
                + " / " + Build.SUPPORTED_ABIS[0]);
        try {
            File libDir = new File(getApplicationInfo().nativeLibraryDir);
            StringBuilder libs = new StringBuilder();
            File[] found = libDir.listFiles();
            if (found != null) {
                for (File f : found) libs.append(f.getName()).append(' ');
            }
            stage("  nativeLibraryDir 内容：" + (libs.length() == 0 ? "（空）" : libs.toString().trim()));
        } catch (Throwable error) {
            stage("  读 nativeLibraryDir 失败：" + error);
        }
        stage("  包名 " + getPackageName() + " · 私有目录 " + getFilesDir());
        stage("阶段1 UI 可用");

        startLogMirror();
        new Thread(this::boot, "kymido-boot").start();
    }

    // ── 启动链 ─────────────────────────────────────────────

    private void boot() {
        try {
            setStatus("解压前端资源…");
            int files = unpackWeb();
            stage("  前端资源 " + files + " 个文件 → files/web");

            setStatus("解压运行时 rootfs…");
            int rt = unpackRuntime();
            stage("  运行时 rootfs " + rt + " 个文件 → files/runtime/rootfs");

            // 用户工作目录：Blood 的 home_dir() 回退到 files/workspace，前端默认目录也在这。
            // 必须在 boot 建好（RuntimeShell 只在执行时才建，而前端要先列目录）。
            File workspace = new File(getFilesDir(), "workspace");
            if (workspace.mkdirs()) {
                stage("  用户工作目录 " + workspace + " 已就绪");
            }

            setStatus("加载 native 库…");
            stage("  即将 System.loadLibrary(\"kymido\") · nativeLibraryDir="
                    + getApplicationInfo().nativeLibraryDir);
            try {
                // 第一次触碰 Native 类时执行它的 static { System.loadLibrary } 块。
                // 失败会抛 UnsatisfiedLinkError，这里把完整原因写进日志。
                int abi = Native.version();
                stage("阶段2 native 已加载 · 阶段3 JNI 可调用 ABI=" + abi);
            } catch (UnsatisfiedLinkError linkError) {
                stage("阶段2 System.loadLibrary 失败：" + linkError.getMessage());
                for (StackTraceElement f : linkError.getStackTrace()) stage("  at " + f);
                throw linkError;
            } catch (Throwable error) {
                stage("阶段2 native 初始化失败：" + error);
                for (StackTraceElement f : error.getStackTrace()) stage("  at " + f);
                throw error;
            }

            setStatus("启动 Blood 服务…");
            Thread server = new Thread(() -> {
                stage("阶段4 服务线程进入，准备 http.serve(" + PORT + ")");
                try {
                    // 上游配置写文件给 native 读（JNI 只传标量，理由见 Native.java）。
                    boolean hasUpstream = writeUpstreamConf();
                    if (!hasUpstream) {
                        stage("  没有配置上游密钥：prompt 将返回占位回复（界面上可以填）");
                    }
                    int flags = 1 | (hasUpstream ? 2 : 0);
                    int rc = Native.start(PORT, flags);
                    stage("服务线程正常退出 rc=" + rc);
                    setStatus("服务已退出（rc=" + rc + "）");
                } catch (Throwable error) {
                    stage("服务线程抛异常：" + error);
                }
            }, "kymido-server");
            server.setDaemon(true);
            server.start();
            stage("阶段4 服务线程已启动");

            if (!waitHealthz(60)) {
                stage("阶段5 失败：30 秒内没有 /healthz");
                setStatus("服务 30 秒内没有响应 /healthz");
                return;
            }
            stage("阶段5 serve 在跑 · healthz 200");
            setStatus("已就绪 · " + BASE_URL);
            ui.post(this::loadInWebView);
        } catch (Throwable error) {
            stage("boot 失败：" + error);
            for (StackTraceElement frame : error.getStackTrace()) stage("  at " + frame);
            setStatus("启动失败：" + error);
        }
    }

    /**
     * 加载前端。必须在主线程建 WebView，但主线程不许发网络请求
     * （Android 的 NetworkOnMainThreadException），所以 /healthz 的先探放到后台线程里做。
     */
    private void loadInWebView() {
        new Thread(() -> {
            boolean up = ping();
            ui.post(() -> {
                if (!up) {
                    stage("WebView 没加载：healthz 不通过");
                    return;
                }
                try {
                    if (webView == null) {
                        webView = new WebView(this);
                        // chrome://inspect 能直接挂进来看白屏现场（release 也开：这是旁加载工具，没风险）。
                        WebView.setWebContentsDebuggingEnabled(true);
                        webView.getSettings().setJavaScriptEnabled(true);
                        webView.getSettings().setDomStorageEnabled(true);
                        // 前端 JS 报错直接进启动日志：白屏时不用猜，看 kymido-boot.log 就知道崩在哪。
                        webView.addJavascriptInterface(new Object() {
                            @SuppressWarnings("unused")
                            @android.webkit.JavascriptInterface
                            public void log(String message) {
                                stage("JS " + message);
                            }
                        }, "Kymido");
                        // SPA 用 history.pushState 换路由，不能让它去申请文件访问。
                        webView.getSettings().setAllowFileAccess(false);
                        webView.getSettings().setAllowContentAccess(false);
                        // 视口按手机宽度来，不然前端按桌面宽排版。
                        webView.getSettings().setLoadWithOverviewMode(true);
                        webView.getSettings().setUseWideViewPort(false);
                        webView.setWebViewClient(new WebViewClient() {
                            @Override
                            public void onPageStarted(WebView view, String url, android.graphics.Bitmap icon) {
                                stage("阶段6 WebView 开始加载 " + url);
                            }

                            @Override
                            public void onPageFinished(WebView view, String url) {
                                stage("阶段6 WebView 已加载 " + url);
                                // 装 JS 错误转发（不改前端源码，运行时注入）。整段必须是一条语句。
                                String bootJs =
                                        "window.addEventListener('error',function(e){"
                                        + "if(window.Kymido){Kymido.log('error: '+(e.message||'')+' @'"
                                        + "+(e.filename||'')+':'+(e.lineno||''));}});"
                                        + "window.addEventListener('unhandledrejection',function(e){"
                                        + "if(window.Kymido){Kymido.log('rejection: '+String(e.reason));}});1";
                                view.evaluateJavascript(bootJs, null);
                                // 3 秒后检查挂载点：有 head 但没子节点 = Svelte 没跑起来（白屏根因）。
                                view.postDelayed(() -> view.evaluateJavascript(
                                        "(document.getElementById('app')||{}).childElementCount||0",
                                        value -> stage("  前端挂载点子节点数=" + value
                                                + ("0".equals(value) ? "（白屏：JS 没执行）" : ""))), 3000);
                            }

                            @Override
                            public void onReceivedError(WebView view, android.webkit.WebResourceRequest request,
                                                        android.webkit.WebResourceError error) {
                                stage("WebView 资源错误 " + request.getUrl() + "："
                                        + error.getDescription());
                            }

                            @Override
                            public void onReceivedHttpError(WebView view, android.webkit.WebResourceRequest request,
                                                           android.webkit.WebResourceResponse errorResponse) {
                                if (request.isForMainFrame()) {
                                    stage("WebView 主帧 HTTP " + errorResponse.getStatusCode() + " " + request.getUrl());
                                }
                            }
                        });
                        root.addView(webView, new LinearLayout.LayoutParams(
                                ViewGroup.LayoutParams.MATCH_PARENT, 0, 5f));
                    }
                    webView.loadUrl(BASE_URL + "/");
                    stage("  请求 WebView 加载 " + BASE_URL + "/");
                } catch (Throwable error) {
                    stage("WebView 失败：" + error);
                    for (StackTraceElement frame : error.getStackTrace()) stage("  at " + frame);
                }
            });
        }, "kymido-webview-ping").start();
    }

    /** 把 assets/web（Vite 产物）解到 files/web；每次启动覆盖。 */
    private int unpackWeb() throws IOException {
        String[] entries = getAssets().list("web");
        if (entries == null || entries.length == 0) {
            stage("  警告：assets/web 为空（APK 里没带前端）");
            return 0;
        }
        File target = new File(getFilesDir(), "web");
        deleteTree(target);
        return copyTree("web", target);
    }

    /**
     * 解压 assets/runtime/rootfs.tgz（Alpine + 基本 shell + apk + 常用工具，方案 A 的 rootfs）
     * 到 files/runtime/rootfs。已有同版本时跳过（避免每次启动重解 19MB）。
     * rootfs 由 proot 解释执行（jniLibs 里的 proot 可 exec，见 nativeLibraryDir），
     * 不在私有目录 exec，不触 Android 10+ 的 W^X 限制。
     */
    private int unpackRuntime() throws IOException {
        String[] entries = getAssets().list("runtime");
        if (entries == null || entries.length == 0) {
            stage("  警告：assets/runtime 为空（APK 没带 rootfs，shell 工具不可用）");
            return 0;
        }
        File marker = new File(new File(getFilesDir(), "runtime"), "rootfs.ready");
        File target = new File(marker.getParentFile(), "rootfs");
        // 版本变了会重新解：assets/runtime/VERSION 是 CI 里跟着 rootfs 一起更新的。
        String version = readAssetText("runtime/VERSION");
        // 就绪门禁：光有版本标记不够，还必须真有 bin/sh（Alpine 里它是 busybox 链接）。
        // 曾有 bug 解到第 20 个条目就静默停住、却已写标记，靠这个门禁自愈——不清数据也能重解。
        File shellIn = new File(target, "bin/sh");
        if (marker.exists() && shellIn.exists() && version.equals(readTextFile(marker))) {
            stage("  rootfs 已就绪（" + version.trim() + "），跳过解压");
            return 0;
        }
        if (marker.exists() && !shellIn.exists()) {
            stage("  rootfs 不完整（bin/sh 缺失），清掉重新解压");
        }
        deleteTree(target);
        deleteTree(marker);
        int count;
        try {
            count = extractTgz("runtime/rootfs.tgz", target);
        } catch (IOException extractError) {
            // 不致命：前端/HTTP 都不依赖 rootfs，只降级 shell 工具，日志里讲清原因。
            stage("  rootfs 解压失败：" + extractError.getMessage());
            stage("  → shell 工具不可用，其余功能照常");
            return -1;
        }
        // 完整性自证：入口数必须与打包时的 manifest 对得上，否则就是半路停了。
        String want = readAssetText("runtime/rootfs.manifest");
        int expected = -1;
        for (String line : want.split("\\n")) {
            if (line.startsWith("count=")) expected = Integer.parseInt(line.substring(6).trim());
        }
        if (expected >= 0 && count != expected) {
            stage("  rootfs 不完整：解出 " + count + " 项，打包时是 " + expected + " 项");
            stage("  → 不写就绪标记，下次启动重新解压");
            return -1;
        }
        if (!shellIn.exists()) {
            // 不写就绪标记：宁可下次启动再解一次，也不能把残缺 rootfs 当“就绪”永远跳过。
            stage("  rootfs 不完整：解完 " + count + " 项仍没有 bin/sh，不写就绪标记");
            stage("  → shell 工具不可用，下次启动会重新解压");
            return -1;
        }
        writeTextFile(marker, version);
        stage("  rootfs 解压完成 " + count + " 个文件，版本 " + version.trim());
        return count;
    }

    /** 解一个 .tgz（不引第三方库：tar + 两级 gzip，用 java.util.zip）。 */
    private int extractTgz(String assetPath, File targetDir) throws IOException {
        targetDir.mkdirs();
        int count = 0;
        try (InputStream raw = getAssets().open(assetPath);
             java.util.zip.GZIPInputStream gz = new java.util.zip.GZIPInputStream(raw)) {
            byte[] header = new byte[512];
            byte[] longName = null; // GNU 'L' 长名载体的下一块内容（rootfs 里没有，但不认会错位）
            int zeroBlocks = 0;
            int entries = 0;
            while (readFully(gz, header)) {
                String name = entryName(header);
                if (name.isEmpty()) {
                    // 结束标记是**两个**连续的全零块；碰到杂零/杂文直接停下会静默截断，
                    // 靠下面的入口数不等异常把那种“半路停”暴露出来，不让它装作成功。
                    zeroBlocks++;
                    if (zeroBlocks >= 2) break;
                    continue;
                }
                zeroBlocks = 0;
                entries++;
                char type = (char) (header[156] & 0xff);
                long size = parseOctal(header, 124, 12);

                // GNU 长名/长链接名载体：下一块是名字，本块 size 字节。
                if (type == 'L' || type == 'K') {
                    longName = readExactly(gz, size);
                    skipPadding(gz, size); // 载体块同样按 512 对齐
                    continue;
                }
                if (longName != null) {
                    name = new String(longName, java.nio.charset.StandardCharsets.UTF_8).replace("\0", "");
                    longName = null;
                }

                File outFile = new File(targetDir, name);
                if (!outFile.getCanonicalPath().startsWith(targetDir.getCanonicalPath())) {
                    throw new IOException("归档条目逃出目标目录: " + name); // 防 path traversal
                }

                if (type == '5') {
                    outFile.mkdirs();
                } else if (type == '2') {
                    // 符号链接：bin/sh -> busybox 这类。写成空文件会让 proot 没有 shell。
                    int le = 0;
                    while (le < 100 && header[157 + le] != 0) le++;
                    String target = new String(header, 157, le, java.nio.charset.StandardCharsets.UTF_8);
                    outFile.getParentFile().mkdirs();
                    java.nio.file.Files.createSymbolicLink(
                            outFile.toPath(), java.nio.file.Paths.get(target));
                    count++;
                } else if (type == '0' || type == '\0' || type == '\u0000') {
                    outFile.getParentFile().mkdirs();
                    byte[] data = readExactly(gz, size);
                    try (FileOutputStream out = new FileOutputStream(outFile)) {
                        out.write(data);
                    }
                    // 保可执行位（busybox/sh/apk 必须可 exec）。
                    int mode = (int) parseOctal(header, 100, 8);
                    if ((mode & 0111) != 0) outFile.setExecutable(true, false);
                    count++;
                    // 关键：数据后面的补零要跳掉。漏了它，下一个头读到补零尾部 →
                    // name 为空 → 被当成"归档结束"，rootfs 解到一半静默停住
                    // （真机表现：只解出 1 个文件、marker 却写成完成、Shell 报未就绪）。
                    skipPadding(gz, size);
                } else if (type == '3' || type == '4') {
                    // 字符/块设备节点：打包脚本已不产（proot 用 -b /dev 绑宿主），
                    // 但老 APK 里可能还有；设备节点解不出来只会拖死整个解压，
                    // 而 rootfs 功能不依赖它们 → 跳过（数据 size 读完再对齐）。
                    byte[] dev = readExactly(gz, size);
                    skipPadding(gz, size);
                } else {
                    // 其他类型（硬链接 '1' 等）在 rootfs 里不该出现；出现就明确报，
                    // 静默跳过会让符号链接悄悄变空文件（这正是要防的那类 bug）。
                    throw new IOException("rootfs 里有未实现的 tar 条目类型 '" + type + "': " + name);
                }
                // tar 按 512 对齐；真正的结束标记是两个连续全零块（上面 zeroBlocks）。
            }
            stage("  tar 解析：" + entries + " 个条目，解出 " + count + " 项");
        }
        return count;
    }

    private static boolean readFully(InputStream in, byte[] buf) throws IOException {
        int off = 0;
        while (off < buf.length) {
            int n = in.read(buf, off, buf.length - off);
            if (n < 0) return false; // 半截头 = 归档坏尾（返回 true 会拿着上一轮残留字节当头用）
            off += n;
        }
        return true;
    }

    /**
     * tar 把每个条目对齐到 512 字节块：size 不是 512 整数倍时，数据后面有补零。
     * 不跳过这些补零，流的位置就错位（下一块头读到的是补零尾部）。
     */
    private static void skipPadding(InputStream in, long size) throws IOException {
        long rem = size % 512;
        if (rem == 0) return;
        long pad = 512 - rem;
        while (pad > 0) {
            long n = in.skip(pad);
            if (n <= 0) { // skip 不给力（EOF/不支持）时逐字节读
                if (in.read() < 0) throw new IOException("归档截断（padding 不完整）");
                n = 1;
            }
            pad -= n;
        }
    }

    private static byte[] readExactly(InputStream in, long size) throws IOException {
        byte[] out = new byte[(int) size];
        int off = 0;
        while (off < out.length) {
            int n = in.read(out, off, out.length - off);
            if (n < 0) throw new IOException("归档截断");
            off += n;
        }
        return out;
    }

    private static String entryName(byte[] header) {
        int end = 0;
        while (end < 100 && header[end] != 0) end++;
        if (end == 0) return "";
        return new String(header, 0, end, java.nio.charset.StandardCharsets.UTF_8);
    }

    private static long parseOctal(byte[] b, int off, int len) {
        long v = 0;
        for (int i = 0; i < len; i++) {
            byte c = b[off + i];
            if (c < '0' || c > '7') break;
            v = (v << 3) | (c - '0');
        }
        return v;
    }

    private String readAssetText(String path) {
        try (InputStream in = getAssets().open(path)) {
            return new String(in.readAllBytes(), java.nio.charset.StandardCharsets.UTF_8);
        } catch (IOException noVersion) {
            return "";
        }
    }

    private static String readTextFile(File f) {
        try {
            return new String(java.nio.file.Files.readAllBytes(f.toPath()),
                    java.nio.charset.StandardCharsets.UTF_8);
        } catch (IOException unreadable) {
            return "";
        }
    }

    private static void writeTextFile(File f, String text) {
        try {
            f.getParentFile().mkdirs();
            java.nio.file.Files.write(f.toPath(), text.getBytes(java.nio.charset.StandardCharsets.UTF_8));
        } catch (IOException unwritable) {
            // 版本标记写不上只会导致下次启动多解一次，不影响功能。
        }
    }

    /**
     * 把上游配置写成 filesDir/upstream.conf（三行：key / url / model）。
     * native 侧在 start 时读它，所以改完配置要重启 App 才生效。
     * 返回 true 表示密钥非空。
     */
    private boolean writeUpstreamConf() {
        String key = prefs.getString(PREF_KEY, "").trim();
        String url = prefs.getString(PREF_URL, DEFAULT_URL).trim();
        String model = prefs.getString(PREF_MODEL, DEFAULT_MODEL).trim();
        if (url.isEmpty()) url = DEFAULT_URL;
        if (model.isEmpty()) model = DEFAULT_MODEL;
        File conf = new File(getFilesDir(), "upstream.conf");
        try (FileOutputStream out = new FileOutputStream(conf)) {
            out.write((key + "\n" + url + "\n" + model + "\n").getBytes(java.nio.charset.StandardCharsets.UTF_8));
            out.getFD().sync();
        } catch (Throwable error) {
            stage("  写 upstream.conf 失败：" + error);
            return false;
        }
        // 只记录是否配了密钥，绝不打印密钥本身。
        stage("  上游配置：url=" + url + " model=" + model + " key=" + (key.isEmpty() ? "（未配置）" : "已配置"));
        return !key.isEmpty();
    }

    private int copyTree(String assetPath, File target) throws IOException {
        String[] children = getAssets().list(assetPath);
        if (children == null || children.length == 0) {
            target.getParentFile().mkdirs();
            try (InputStream in = getAssets().open(assetPath);
                 OutputStream out = new FileOutputStream(target)) {
                byte[] buffer = new byte[16 * 1024];
                int n;
                while ((n = in.read(buffer)) > 0) out.write(buffer, 0, n);
                return 1;
            }
        }
        target.mkdirs();
        int count = 0;
        for (String child : children) {
            count += copyTree(assetPath + "/" + child, new File(target, child));
        }
        return count;
    }

    private static void deleteTree(File file) {
        // 符号链接：删链本身，绝不跟着它走进目标（listFiles() 会解引用，
        // 一旦链指向外部目录就把别人的文件删了）。
        if (java.nio.file.Files.isSymbolicLink(file.toPath())) {
            file.delete();
            return;
        }
        if (!file.exists()) return;
        File[] children = file.listFiles();
        if (children != null) for (File child : children) deleteTree(child);
        file.delete();
    }

    private boolean waitHealthz(int seconds) {
        for (int i = 0; i < seconds * 4; i++) {
            if (ping()) return true;
            try {
                Thread.sleep(250);
            } catch (InterruptedException interrupted) {
                Thread.currentThread().interrupt();
                return false;
            }
        }
        return false;
    }

    private boolean ping() {
        HttpURLConnection connection = null;
        try {
            connection = (HttpURLConnection) new URL(BASE_URL + "/healthz").openConnection();
            connection.setConnectTimeout(800);
            connection.setReadTimeout(800);
            int code = connection.getResponseCode();
            return code == 200;
        } catch (IOException unreachable) {
            return false;
        } finally {
            if (connection != null) connection.disconnect();
        }
    }

    // ── 日志：界面 + 私有文件 + 公共 Download ─────────────

    /**
     * 上游模型配置：地址、模型名、密钥。
     * 密钥存在 SharedPreferences（本 App 私有），不打进 APK、不写日志。
     * 改完要把服务重启一次才生效（native 侧在 start 时读配置）。
     */
    private void showUpstreamDialog() {
        LinearLayout box = new LinearLayout(this);
        box.setOrientation(LinearLayout.VERTICAL);
        int pad = (int) (20 * getResources().getDisplayMetrics().density);
        box.setPadding(pad, pad, pad, pad);

        TextView urlLabel = new TextView(this);
        urlLabel.setText("上游地址");
        EditText urlInput = new EditText(this);
        urlInput.setText(prefs.getString(PREF_URL, DEFAULT_URL));

        TextView modelLabel = new TextView(this);
        modelLabel.setText("模型名");
        EditText modelInput = new EditText(this);
        modelInput.setText(prefs.getString(PREF_MODEL, DEFAULT_MODEL));

        TextView keyLabel = new TextView(this);
        keyLabel.setText("API 密钥（sk- 开头）");
        EditText keyInput = new EditText(this);
        keyInput.setText(prefs.getString(PREF_KEY, ""));
        keyInput.setInputType(android.text.InputType.TYPE_CLASS_TEXT
                | android.text.InputType.TYPE_TEXT_VARIATION_PASSWORD);

        box.addView(urlLabel);
        box.addView(urlInput);
        box.addView(modelLabel);
        box.addView(modelInput);
        box.addView(keyLabel);
        box.addView(keyInput);

        new android.app.AlertDialog.Builder(this)
                .setTitle("模型设置")
                .setView(box)
                .setPositiveButton("保存", (d, w) -> {
                    prefs.edit()
                            .putString(PREF_URL, urlInput.getText().toString().trim())
                            .putString(PREF_MODEL, modelInput.getText().toString().trim())
                            .putString(PREF_KEY, keyInput.getText().toString().trim())
                            .apply();
                    stage("模型设置已保存；重启 App 生效");
                    setStatus("设置已保存，重启 App 生效");
                })
                .setNegativeButton("取消", null)
                .show();
    }

    /** 方案 A 的 shell 探测：在后台线程里经 proot + Alpine 跑一条自检链，结果写进日志。 */
    private void runShellProbe() {
        stage("── 测试 Shell（proot + Alpine 19MB rootfs）──");
        String notReady = RuntimeShell.ready(this);
        if (notReady != null) {
            stage("  未就绪：" + notReady);
            return;
        }
        setStatus("Shell 自检中…");
        new Thread(() -> {
            String script =
                    "set -e; "
                    + "echo 1. shell: $(/bin/sh -c 'echo OK'); "
                    + "echo 2. awk: $(awk 'BEGIN{print 6*7}'); "
                    + "echo 3. grep: $(echo hello | grep -c hello); "
                    + "echo 4. git: $(git --version); "
                    + "echo 5. 目录: $(pwd)/$(ls | wc -l) 个文件; "
                    + "echo 6. apk: $(apk info | wc -l) 个包; "
                    + "echo ALL_DONE";
            long t0 = System.currentTimeMillis();
            RuntimeShell.Result r = RuntimeShell.run(this, script, 30_000);
            long ms = System.currentTimeMillis() - t0;
            stage("  退出码=" + r.exitCode + " 耗时=" + ms + "ms" + (r.timedOut ? "（超时）" : ""));
            for (String line : r.output.split("\\n")) {
                if (!line.trim().isEmpty()) stage("  | " + line);
            }
            boolean ok = r.output.contains("ALL_DONE") && r.exitCode == 0;
            stage(ok ? "  ✓ Shell 链路通过（proot → Alpine → 工具可用）"
                    : "  ✗ Shell 链路失败（看上面）");
            setStatus(ok ? "Shell 就绪 · 19MB rootfs" : "Shell 自检失败（看日志）");
        }, "kymido-shell-probe").start();
    }

    private void setStatus(String text) {
        ui.post(() -> statusView.setText("kymido blood · " + text));
    }

    /** 记一行：先落盘（决定性证据），再上屏。 */
    private void stage(String line) {
        String stamped = new SimpleDateFormat("HH:mm:ss.SSS", Locale.US).format(new Date()) + " " + line;
        Log.i(TAG, line);
        writeLog(stamped);
        ui.post(() -> {
            logView.setText(appendLine(logView.getText().toString(), line));
            logScroll.post(() -> logScroll.fullScroll(ScrollView.FOCUS_DOWN));
        });
    }

    private static String appendLine(String existing, String line) {
        String out = existing.isEmpty() ? line : existing + "\n" + line;
        String[] lines = out.split("\n");
        if (lines.length <= 200) return out;
        StringBuilder kept = new StringBuilder();
        for (int i = lines.length - 200; i < lines.length; i++) {
            kept.append(lines[i]);
            if (i + 1 < lines.length) kept.append('\n');
        }
        return kept.toString();
    }

    private void writeLog(String line) {
        byte[] bytes = (line + "\n").getBytes(java.nio.charset.StandardCharsets.UTF_8);
        try {
            if (privateLog == null) {
                privateLog = new File(getFilesDir(), LOG_NAME);
                logPath = privateLog.getAbsolutePath();
            }
            try (FileOutputStream out = new FileOutputStream(privateLog, true)) {
                out.write(bytes);
                out.getFD().sync();
            }
        } catch (Throwable ignored) {
        }
    }

    /**
     * 每 400ms 把私有日志整个镜像到公共 Download 的 kymido-boot.log。
     * native 侧（Blood 的 trace）只写私有文件；崩溃后 Termux 读不到私有目录，
     * 所以镜像必须持续跑，而不是等启动结束。
     */
    private void startLogMirror() {
        Thread mirror = new Thread(() -> {
            while (true) {
                try {
                    if (privateLog != null && privateLog.exists()) {
                        byte[] all = java.nio.file.Files.readAllBytes(privateLog.toPath());
                        mirrorToPublic(all);
                    }
                    Thread.sleep(400);
                } catch (Throwable ignored) {
                    try { Thread.sleep(1000); } catch (InterruptedException stop) { return; }
                }
            }
        }, "kymido-log-mirror");
        mirror.setDaemon(true);
        mirror.start();
    }

    private void mirrorToPublic(byte[] all) {
        try {
            if (publicLogUri == null) publicLogUri = createPublicLog();
            if (publicLogUri == null) return;
            try (OutputStream out = getContentResolver().openOutputStream(publicLogUri, "wt")) {
                if (out == null) return;
                out.write(all);
                out.flush();
            }
        } catch (Throwable ignored) {
        }
    }

    /**
     * 在公共 Download 里建 kymido-boot.log。
     * Android 10+ 用 MediaStore，不需要存储权限；Termux 能直接读到这个文件。
     */
    private Uri createPublicLog() {
        if (Build.VERSION.SDK_INT < Build.VERSION_CODES.Q) return null;
        try {
            ContentValues values = new ContentValues();
            values.put(MediaStore.Downloads.DISPLAY_NAME, LOG_NAME);
            values.put(MediaStore.Downloads.MIME_TYPE, "text/plain");
            values.put(MediaStore.Downloads.RELATIVE_PATH,
                    android.os.Environment.DIRECTORY_DOWNLOADS);
            // 覆盖上一轮的日志，避免新一次启动混在旧记录里看不清。
            getContentResolver().delete(MediaStore.Downloads.EXTERNAL_CONTENT_URI,
                    MediaStore.Downloads.DISPLAY_NAME + "=?", new String[]{LOG_NAME});
            return getContentResolver().insert(MediaStore.Downloads.EXTERNAL_CONTENT_URI, values);
        } catch (Throwable error) {
            Log.w(TAG, "公共日志不可用：" + error);
            return null;
        }
    }

    @Override
    protected void onDestroy() {
        if (webView != null) {
            webView.destroy();
            webView = null;
        }
        super.onDestroy();
    }
}
