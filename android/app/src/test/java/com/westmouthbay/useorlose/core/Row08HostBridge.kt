package com.westmouthbay.useorlose.core

import org.json.JSONObject
import java.io.File

/**
 * Row 8 test-only transport that runs the packaged-source renderer in
 * isolated mode (`python -I`, the generated `prepareBridgePython` directory
 * as the only project import root) and returns the rendered bytes' SHA-256,
 * proving the bridged renderer subset produces the same bytes as the desktop
 * goldens recorded by `tools/capture_renderer_goldens.py`.
 *
 * The Gradle JVM test task supplies `row08.bridgeDriver` and
 * `row08.bridgeSource` system properties (see `android/app/build.gradle.kts`).
 * A missing Python, envelope failure or non-stdlib import is a test failure,
 * not a skip.
 */
object Row08HostBridge {

    /** Run one renderer call: [operation] is "render_png" or "render_calendar_pdf". */
    fun call(operation: String, payload: JSONObject): JSONObject {
        val driver = System.getProperty("row08.bridgeDriver")
            ?: error("Missing row08.bridgeDriver system property; run through the Gradle test task.")
        val source = System.getProperty("row08.bridgeSource")
            ?: error("Missing row08.bridgeSource system property; run through the Gradle test task.")
        if (!File(driver).isFile) error("Bridge driver missing: $driver")
        if (!File(source, "useorlose").isDirectory) error("Bridge source directory missing: $source")
        val request = JSONObject().put("operation", operation).put("payload", payload.toString())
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
                "Row 8 host bridge failed (exit $exit): ${stderr.takeIf { it.isNotBlank() } ?: stdout}",
            )
        }
        return JSONObject(stdout.trim())
    }
}
