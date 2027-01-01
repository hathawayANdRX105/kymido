plugins {
    id("com.android.application")
}

// Blood 后端的最小 APK：一个 Java Activity + 一个 Blood 编译出的 libkymido.so。
// 没有 Python、没有子进程、没有运行时解压——这正是要验证的形态。
//
// 前端构建产物：CI 里先把 apps/mobile/web 构建到 dist，再拷进 app/src/main/assets/web。
// Blood 库：CI 里 cross-compile 出 libkymido.so，放到 app/src/main/jniLibs/arm64-v8a/。

android {
    namespace = "com.kymido.blood"
    compileSdk = 36

    defaultConfig {
        applicationId = "com.kymido.blood"
        // Blood 的 android-arm64 目标是 API 28+。
        minSdk = 28
        targetSdk = 36
        versionCode = (System.getenv("KYMIDO_VERSION_CODE") ?: "1").toInt()
        versionName = System.getenv("KYMIDO_VERSION_NAME") ?: "0.0.1"
        ndk {
            abiFilters += "arm64-v8a"
        }
    }

    signingConfigs {
        val keystorePath = System.getenv("KYMIDO_KEYSTORE")
        if (keystorePath != null && file(keystorePath).exists()) {
            create("release") {
                storeFile = file(keystorePath)
                storePassword = System.getenv("KYMIDO_KEYSTORE_PASSWORD")
                keyAlias = System.getenv("KYMIDO_KEY_ALIAS") ?: "kymido"
                keyPassword = System.getenv("KYMIDO_KEY_ALIAS_PASSWORD")
                    ?: System.getenv("KYMIDO_KEYSTORE_PASSWORD")
            }
        }
    }

    buildTypes {
        getByName("release") {
            val releaseConfig = signingConfigs.findByName("release")
            if (releaseConfig != null) {
                signingConfig = releaseConfig
            }
            isMinifyEnabled = false
        }
    }

    packaging {
        jniLibs {
            // 方案 A 的命脉：.so 必须真的解压到 nativeLibraryDir（/data/app/.../lib/arm64），
            // proot 才从那儿 exec（Android 10+ 唯一合法的 exec 位置）。默认（不压缩不解出）
            // 时 .so 只是压缩条目，exec 会被 SELinux 拒（W^X）。
            useLegacyPackaging = true
        }
    }

    compileOptions {
        sourceCompatibility = JavaVersion.VERSION_17
        targetCompatibility = JavaVersion.VERSION_17
    }

    lint {
        disable += listOf("MissingApplicationIcon", "GradleDependency")
        abortOnError = false
    }
}
