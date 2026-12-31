plugins {
    alias(libs.plugins.android.application)
    alias(libs.plugins.kotlin.android)
    alias(libs.plugins.kotlin.compose)
    alias(libs.plugins.chaquopy)
}

import java.util.Properties

// Release signing resolves from android/keystore.properties (local, gitignored)
// with an optional system-keyring fallback for the passwords. Secrets are
// never committed; see android/README.md "Release signing" and issue #200.
val keystorePropertiesFile = rootProject.file("keystore.properties")
val keystoreProperties = Properties().apply {
    if (keystorePropertiesFile.exists()) {
        keystorePropertiesFile.inputStream().use { load(it) }
    }
}

fun resolveSigningSecret(key: String): String? {
    // 1) An explicit file value wins (unless it is the @keyring sentinel).
    val fromFile = keystoreProperties.getProperty(key)?.trim().orEmpty()
    if (fromFile.isNotEmpty() && fromFile != "@keyring") return fromFile
    // 2) Optional system-keyring fallback (owner host only).
    val cmd = if (System.getProperty("os.name").startsWith("Mac")) {
        listOf("security", "find-generic-password", "-s", "useorlose-upload", "-w")
    } else {
        listOf("secret-tool", "lookup", "useorlose-upload", key)
    }
    return runCatching {
        ProcessBuilder(cmd).start().inputStream.bufferedReader().use { it.readText().trim() }
            .takeIf { it.isNotEmpty() }
    }.getOrNull()
}

val releaseSigningMissing: String? = run {
    if (!keystorePropertiesFile.exists()) {
        "android/keystore.properties is missing"
    } else {
        listOf("storeFile", "storePassword", "keyAlias", "keyPassword")
            .filter { key ->
                if (key == "storeFile" || key == "keyAlias") {
                    keystoreProperties.getProperty(key).isNullOrBlank()
                } else {
                    resolveSigningSecret(key) == null
                }
            }
            .takeIf { it.isNotEmpty() }
            ?.let { "missing/empty key(s): ${it.joinToString(", ")}" }
    }
}

val bridgePythonSrc = layout.buildDirectory.dir("generated/bridge-python")

val prepareBridgePython by tasks.registering(Sync::class) {
    from(rootProject.file("../src/useorlose")) {
        include("__init__.py")
        include("categories.py")
        include("transaction_effects.py")
        include("ledger.py")
        include("payperiods.py")
        include("storage.py")
        include("storage_guard.py")
        include("expirations.py")
        include("cross_year.py")
        include("parental.py")
        include("accounting_settings.py")
        include("read_api.py")
        include("rule_defaults.py")
        include("config_models.py")
        include("validation.py")
        include("network.py")
        include("opm_ics.py")
        include("opm_leave_year.py")
        include("pure_models.py")
        include("transaction_model.py")
        include("editing.py")
        include("import_storage.py")
        include("importing.py")
        include("report_data.py")
        include("report_labels.py")
        include("report_format.py")
        include("seasonality.py")
        include("usage_comparison.py")
        include("render/*.py")
        include("render/layouts/*.py")
        into("useorlose")
    }
    from(rootProject.file("bridge/src")) {
        include("useorlose_probe.py")
        include("useorlose_creation.py")
        include("useorlose_editing.py")
        include("useorlose_maintenance.py")
    }
    into(bridgePythonSrc)
}

tasks.withType<Test>().configureEach {
    dependsOn(prepareBridgePython)
    val driver = rootProject.file("bridge/tests/row06_host_bridge.py")
    val row08Driver = rootProject.file("bridge/tests/row08_host_bridge.py")
    val source = bridgePythonSrc.get().asFile
    inputs.files(driver, row08Driver)
    inputs.dir(source)
    systemProperty("row06.bridgeDriver", driver.absolutePath)
    systemProperty("row06.bridgeSource", source.absolutePath)
    systemProperty("row08.bridgeDriver", row08Driver.absolutePath)
    systemProperty("row08.bridgeSource", source.absolutePath)
}

android {
    namespace = "com.westmouthbay.useorlose"
    compileSdk = 36

    defaultConfig {
        applicationId = "com.westmouthbay.useorlose"
        minSdk = 26
        targetSdk = 36
        versionCode = 4
        versionName = rootProject.file("../VERSION").readText().trim()
        testInstrumentationRunner = "androidx.test.runner.AndroidJUnitRunner"
        // I197: the app has no native code of its own. Every bundled .so is
        // Chaquopy's prebuilt, already-stripped CPython 3.13 runtime and its
        // stdlib extension modules (base/assets/chaquopy/bootstrap-native/...).
        // ndk.debugSymbolLevel is deliberately NOT set: it only extracts symbols
        // for NDK-compiled sources, and there are none. Play's "native code, no
        // debug symbols" warning is advisory; native crashes are diagnosed from
        // the exact Chaquopy (17.2.0) / Python (3.13) version in the release record.
        ndk {
            abiFilters += listOf("arm64-v8a", "x86_64")
        }
    }

    signingConfigs {
        if (releaseSigningMissing == null) {
            create("release") {
                storeFile = rootProject.file(keystoreProperties.getProperty("storeFile"))
                storePassword = resolveSigningSecret("storePassword")
                keyAlias = keystoreProperties.getProperty("keyAlias")
                keyPassword = resolveSigningSecret("keyPassword")
            }
        }
    }

    buildTypes {
        release {
            // I196: R8/minification is deliberately OFF. The app is not
            // obfuscated, so no mapping.txt is produced and none is uploaded;
            // Play's "no deobfuscation file" warning is advisory. Enabling
            // minifyEnabled + shrinkResources requires the Chaquopy keep rules
            // and full bridge + connected regression pinned in I196 before it
            // is safe — do not flip these without that brief.
            isMinifyEnabled = false
            proguardFiles(getDefaultProguardFile("proguard-android-optimize.txt"), "proguard-rules.pro")
            // Never fall back to the debug keystore. The release variant is
            // signed only when the owner's upload key resolves; otherwise the
            // guard below fails bundleRelease/assembleRelease loudly (#200).
            if (releaseSigningMissing == null) {
                signingConfig = signingConfigs.getByName("release")
            }
        }
    }
    compileOptions {
        sourceCompatibility = JavaVersion.VERSION_17
        targetCompatibility = JavaVersion.VERSION_17
    }
    buildFeatures {
        compose = true
    }
    sourceSets {
        getByName("androidTest") {
            assets.srcDirs(
                rootProject.file("qa/fixtures/calendar-2026"),
                rootProject.file("qa/fixtures/carryover-fixture"),
                rootProject.file("qa/fixtures/editable-fixture"),
                rootProject.file("qa/fixtures/history-fixture"),
                rootProject.file("qa/golden/calendar-2026"),
                rootProject.file("qa/fixtures/storage"),
                rootProject.file("qa/fixtures/marker-fixture"),
            )
        }
        getByName("test") {
            // The pinned calendar fixture doubles as the JVM test metadata
            // input for CalendarViewModel tests.
            resources.srcDirs(rootProject.file("qa/fixtures/calendar-2026"))
        }
    }
}

// Fail loudly at execution time when the owner-only release signing is not
// configured. Configuration stays clean so debug/CI builds never need secrets.
// The guard covers the packaging/signing tasks themselves (not only the
// assemble/bundle entry points), so a failed run never leaves an unsigned
// release artifact in build/outputs by accident.
val releaseArtifactTasks = setOf(
    "bundleRelease",
    "assembleRelease",
    "packageReleaseBundle",
    "signReleaseBundle",
    "packageRelease",
    "validateSigningRelease",
)

tasks.matching { it.name in releaseArtifactTasks }.configureEach {
    doFirst {
        val missing = releaseSigningMissing
        if (missing != null) {
            throw GradleException(
                "Release signing is not configured: $missing. " +
                    "Release builds require the owner-only Play upload key and will NOT " +
                    "fall back to the debug keystore. Create android/keystore.properties " +
                    "with storeFile, storePassword, keyAlias, keyPassword (storeFile " +
                    "relative to android/, e.g. keystore/useorlose-upload.jks) — or run " +
                    "assembleDebug instead."
            )
        }
    }
}

chaquopy {
    defaultConfig {
        version = "3.13"
    }
    sourceSets {
        getByName("main") {
            srcDir(bridgePythonSrc.get().asFile)
        }
    }
}

afterEvaluate {
    tasks.named("preBuild").configure { dependsOn(prepareBridgePython) }
    tasks.matching { it.name.startsWith("merge") && it.name.contains("PythonSources") }.configureEach {
        dependsOn(prepareBridgePython)
    }
}

kotlin {
    compilerOptions {
        jvmTarget.set(org.jetbrains.kotlin.gradle.dsl.JvmTarget.JVM_17)
    }
}

dependencies {
    implementation(libs.androidx.core.ktx)
    implementation(libs.androidx.lifecycle.runtime.ktx)
    implementation(libs.androidx.lifecycle.viewmodel.ktx)
    implementation(libs.androidx.lifecycle.viewmodel.compose)
    implementation(libs.androidx.navigation.compose)
    implementation(libs.androidx.activity.compose)
    implementation(platform(libs.androidx.compose.bom))
    implementation(libs.androidx.ui)
    implementation(libs.androidx.ui.graphics)
    implementation(libs.androidx.ui.tooling.preview)
    implementation(libs.androidx.material3)
    debugImplementation(libs.androidx.ui.tooling)

    testImplementation(libs.junit)
    testImplementation("org.json:json:20240303")

    androidTestImplementation(libs.androidx.junit)
    androidTestImplementation(libs.androidx.espresso.core)
    androidTestImplementation(libs.androidx.uiautomator)
    androidTestImplementation(platform(libs.androidx.compose.bom))
    androidTestImplementation(libs.androidx.ui.test.junit4)
    debugImplementation(libs.androidx.ui.test.manifest)
}
