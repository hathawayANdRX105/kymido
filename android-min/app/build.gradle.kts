plugins {
    id("com.android.application")
    id("com.chaquo.python")
}

// 最小 Chaquopy 测试：只验证 Python 运行时初始化，不带任何 kymido 代码。
// 一个 python 文件都不需要——只测 AndroidPlatform.start()。

android {
    namespace = "com.kymido.min"
    compileSdk = 36

    defaultConfig {
        applicationId = "com.kymido.min"
        minSdk = 24
        targetSdk = 36
        versionCode = 1
        versionName = "0.0.1"
        ndk {
            abiFilters += (System.getenv("KYMIDO_ABIS") ?: "arm64-v8a").split(Regex("""\s+"""))
        }
    }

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

    packaging {
        jniLibs.useLegacyPackaging = true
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

    compileOptions {
        sourceCompatibility = JavaVersion.VERSION_17
        targetCompatibility = JavaVersion.VERSION_17
    }
}

chaquopy {
    defaultConfig {
        version = "3.14"
    }
}
