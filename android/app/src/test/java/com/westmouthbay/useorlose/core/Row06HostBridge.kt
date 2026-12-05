package com.westmouthbay.useorlose.core

import org.json.JSONObject
import java.io.File

/**
 * Row 6 test-only transport that runs the packaged-source Python bridge in
 * isolated mode (`python -I`, the generated `prepareBridgePython` directory
 * as the only project import root). Mirrors the production wire envelopes
 * without a desktop CLI or Chaquopy dependency.
 *
 * The Gradle JVM test task supplies `row06.bridgeDriver` and
 * `row06.bridgeSource` system properties (see `android/app/build.gradle.kts`).
 * A missing Python, envelope failure or non-stdlib import is a test failure,
 * not a skip.
 */
object Row06HostBridge {

    /** Run one bridge call: [module] is "editing" or "maintenance". */
    fun call(module: String, payload: JSONObject): JSONObject {
        val driver = System.getProperty("row06.bridgeDriver")
            ?: error("Missing row06.bridgeDriver system property; run through the Gradle test task.")
        val source = System.getProperty("row06.bridgeSource")
            ?: error("Missing row06.bridgeSource system property; run through the Gradle test task.")
        if (!File(driver).isFile) error("Bridge driver missing: $driver")
        if (!File(source, "useorlose").isDirectory) error("Bridge source directory missing: $source")
        val request = JSONObject().put("module", module).put("payload", payload.toString())
        val process = ProcessBuilder("python", "-I", driver, source)
            .redirectErrorStream(false)
            .start()
        process.outputStream.bufferedWriter().use { writer ->
            writer.write(request.toString())
            writer.newLine()
        }
        process.outputStream.close()
        val stdout = process.inputStream.bufferedReader().readText()
        val stderr = process.errorStream.bufferedReader().readText()
        val exit = process.waitFor()
        if (exit != 0 || stdout.isBlank()) {
            throw AssertionError(
                "Row 6 host bridge failed (exit $exit): ${stderr.takeIf { it.isNotBlank() } ?: stdout}",
            )
        }
        return JSONObject(stdout.trim())
    }
}
