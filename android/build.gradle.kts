// 顶层构建文件：只声明插件版本，模块级 build.gradle.kts 再应用。
plugins {
    id("com.android.application") version "9.4.1" apply false
    id("com.chaquo.python") version "17.2.0" apply false
}
