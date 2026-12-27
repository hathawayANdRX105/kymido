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
        // 与 Chaquopy 17.2 demo 相同的组合：Chaquopy 17.2.0 + AGP 9.4.1 + Gradle 9.6.0。
        id("com.android.application") version "9.4.1"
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
