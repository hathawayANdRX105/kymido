plugins {
    id("com.android.application")
    id("com.chaquo.python")
}

// 仓库根：android/ 的上级。Python 与前端构建产物都从这里取，构建时汇成 Chaquopy
// 的 python 源目录（app/src/main/python/，不入库）。
val repoRoot: File = rootProject.projectDir.parentFile!!
val frontendDist = File(repoRoot, "apps/mobile/web/dist")

val stagePython = tasks.register<Sync>("stagePython") {
    group = "kymido"
    description = "汇出 Chaquopy 的 python 源目录：src/ 各模块 + apps/mobile/*.py + 前端构建产物"
    doFirst {
        if (!frontendDist.isDirectory) {
            throw GradleException("缺少前端构建产物 $frontendDist；先运行 just web-build。")
        }
    }
    from(File(repoRoot, "src")) {
        exclude("**/.deps/**")
        exclude("**/__pycache__/**")
        exclude("**/*.pyc")
    }
    from(File(repoRoot, "apps/mobile")) {
        include("*.py")
        into("mobile")
    }
    from(frontendDist) {
        into("mobile/web/dist")
    }
    into(file("src/main/python"))
}

tasks.named("preBuild") {
    dependsOn(stagePython)
}

// Chaquopy 的 merge<Variant>PythonSources 把 src/main/python 当输入目录，而
// stagePython 会重写这个目录：不声明依赖会被 Gradle 9 的隐式依赖校验拒绝
// （uses this output of task ':app:stagePython' without declaring a dependency）。
tasks.matching { it.name.startsWith("merge") && it.name.endsWith("PythonSources") }.configureEach {
    dependsOn(stagePython)
}

android {
    namespace = "com.kymido.app"
    compileSdk = 36

    defaultConfig {
        applicationId = "com.kymido"
        // Chaquopy 17.2 的下限，也是 aiohttp 的 Android wheel 标签（android_24）。
        minSdk = 24
        targetSdk = 36
        // CI 传入版本号；本地默认 0.0.1。versionCode 必须单调递增才能覆盖安装：
        // CI 用 run_number（14、15、…），用户可读的 versionName 按需求另算（0.0.x）。
        versionCode = (System.getenv("KYMIDO_VERSION_CODE") ?: "1").toInt()
        versionName = System.getenv("KYMIDO_VERSION_NAME") ?: "0.0.1"
        ndk {
            abiFilters += (System.getenv("KYMIDO_ABIS") ?: "arm64-v8a x86_64").split(Regex("""\s+"""))
        }
    }

    // 签名来自环境变量（CI Secrets 写入）：本地没有密钥库时 release 构建仍跑通，
    // 只是产物未签名，装不进已装过另一个签名的设备。
    signingConfigs {
        val keystorePath = System.getenv("KYMIDO_KEYSTORE")
        if (keystorePath != null && file(keystorePath).exists()) {
            create("release") {
                storeFile = file(keystorePath)
                storePassword = System.getenv("KYMIDO_KEYSTORE_PASSWORD")
                keyAlias = System.getenv("KYMIDO_KEY_ALIAS") ?: "kymido"
                keyPassword = System.getenv("KYMIDO_KEY_ALIAS_PASSWORD") ?: System.getenv("KYMIDO_KEYSTORE_PASSWORD")
            }
        }
    }

    // vivo 兼容：AGP 9 默认 native 库不解压（从 APK 直接 mmap 执行），
    // 在 vivo 上初始化卡死（v3 对照包定位）。改为安装时解压到 lib/ 再加载，
    // 与 Termux 的 python 相同的加载路径。
    packaging {
        jniLibs.useLegacyPackaging = true
    }

    buildTypes {
        getByName("release") {
            val releaseConfig = signingConfigs.findByName("release")
            if (releaseConfig != null) {
                signingConfig = releaseConfig
            }
            // Python 侧不参与 R8；Java 只有一个 Activity，压缩没有收益。
            isMinifyEnabled = false
        }
    }

    compileOptions {
        sourceCompatibility = JavaVersion.VERSION_17
        targetCompatibility = JavaVersion.VERSION_17
    }

    lint {
        // 尚无自适应图标；图标与本地化是后续项，不该卡住构建。
        disable += listOf("MissingApplicationIcon", "GradleDependency")
        abortOnError = true
    }
}

chaquopy {
    defaultConfig {
        // 与仓库 requires-python 一致；构建机的 Python 主次版本必须相同。
        version = "3.14"
        pip {
            // aiohttp 3.14 起在 PyPI 上发 Android wheel（cp314 / android_24 / arm64-v8a）；
            // yarl、frozenlist、propcache 等走纯 Python wheel。
            install("aiohttp==3.14.5")
        }
    }
}
