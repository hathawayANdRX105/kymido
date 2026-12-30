// 顶层构建文件：只声明插件版本，模块级 build.gradle.kts 再应用。
// 与 android-min 保持同一套 AGP/Gradle（Chaquopy 不在，插件表里也不该出现）。
plugins {
    id("com.android.application") version "9.5.3" apply false
}
