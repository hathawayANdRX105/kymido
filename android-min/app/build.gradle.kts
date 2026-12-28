plugins {
    id("com.android.application")
}

// v3：极简对照——无 Chaquopy、无 Python。只测「这个工具链打出的 APK 在 vivo 上
// 能不能显示一个 TextView」。

android {
    namespace = "com.kymido.min"
    compileSdk = 36

    defaultConfig {
        applicationId = "com.kymido.min"
        minSdk = 24
        targetSdk = 36
        versionCode = 3
        versionName = "0.0.3"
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
