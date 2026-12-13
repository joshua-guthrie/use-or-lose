plugins {
    alias(libs.plugins.android.application)
    alias(libs.plugins.kotlin.android)
    alias(libs.plugins.kotlin.compose)
    alias(libs.plugins.chaquopy)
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
        versionCode = 1
        versionName = "0.1.0-pre-alpha"
        testInstrumentationRunner = "androidx.test.runner.AndroidJUnitRunner"
        ndk {
            abiFilters += listOf("arm64-v8a", "x86_64")
        }
    }

    buildTypes {
        release {
            isMinifyEnabled = false
            proguardFiles(getDefaultProguardFile("proguard-android-optimize.txt"), "proguard-rules.pro")
            // Issue #133: the pre-alpha APK is sideloaded, so it is signed
            // with the auto-generated debug keystore (never committed) to be
            // installable. The Play signing key stays owner-gated.
            signingConfig = signingConfigs.getByName("debug")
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
