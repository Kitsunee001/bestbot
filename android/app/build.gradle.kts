// BestBot phone app (2026-12-15): a thin Android shell around phone/follower.py, which places the hosted bot's
// orders with the PC's own executor (bot/capital_com.py). Build: see android/README.md.
import java.util.Properties

plugins {
    id("com.android.application")
    id("com.chaquo.python")
}

// The release signing key lives outside the repository (BESTBOT_SIGNING = path of a .properties file).
val signing = Properties().apply {
    System.getenv("BESTBOT_SIGNING")?.let { p -> file(p).takeIf { it.exists() }?.inputStream()?.use { load(it) } }
}

android {
    namespace = "com.bestbot.phone"
    compileSdk = 35
    buildToolsVersion = "35.0.0"

    defaultConfig {
        applicationId = "com.bestbot.phone"
        minSdk = 24
        targetSdk = 35
        versionCode = 15
        // the commit it was built from, so the app's own log proves which code runs
        versionName = "1.14 (" + providers.exec { commandLine("git", "describe", "--always", "--dirty", "--abbrev=7", "--exclude=*") }
            .standardOutput.asText.get().trim() + ")"
        ndk { abiFilters += listOf("arm64-v8a") }     // phones; x86_64 (emulators) doubled the APK past 30 MB
    }

    signingConfigs {
        create("release") {
            if (!signing.isEmpty) {
                storeFile = file(signing.getProperty("storeFile"))
                storePassword = signing.getProperty("storePassword")
                keyAlias = signing.getProperty("keyAlias")
                keyPassword = signing.getProperty("keyPassword")
            }
        }
    }
    buildTypes {
        release {
            isMinifyEnabled = false           // Python calls the Java bridge by name: nothing may be renamed
            if (!signing.isEmpty) signingConfig = signingConfigs.getByName("release")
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
        pip { install("requests") }
        pyc { src = false }
    }
    sourceSets {
        getByName("main") { srcDir("build/python-src") }
    }
}

// The phone runs the repository's own files: the executor, its package, the follower, and a two-line brokers shim.
val stagePython by tasks.registering(Sync::class) {
    from("../../bot") { include("__init__.py", "capital_com.py", "shared_config.py"); into("bot") }
    from("../../phone") { include("brokers.py"); into("bot") }
    from("../../phone") { include("follower.py", "dashboard.py") }
    into(layout.buildDirectory.dir("python-src"))
}
tasks.configureEach { if (name != "stagePython" && "Python" in name) dependsOn(stagePython) }
