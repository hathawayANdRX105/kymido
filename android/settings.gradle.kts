pluginManagement {
    repositories {
        google {
            content {
                includeGroupByRegex("com\\.android.*")
                includeGroupByRegex("com\\.google.*")
                includeGroupByRegex("androidx.*")
            }
        }
        mavenCentral()
        gradlePluginPortal()
    }
    plugins {
        // 与 Chaquopy 17.2 demo 相同的组合：Chaquopy 17.2.0 + AGP 9.5.3 + Gradle 9.6.0
        // （9.4.1 实测 javac 拿不到 android.jar，所有 android.* 符号失败，退到 demo 同版）。
        id("com.android.application") version "9.5.3"
        id("com.chaquo.python") version "17.2.0"
    }
}

dependencyResolutionManagement {
    repositoriesMode.set(RepositoriesMode.FAIL_ON_PROJECT_REPOS)
    repositories {
        google()
        mavenCentral()
    }
}

include(":app")
