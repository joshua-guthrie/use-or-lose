package com.westmouthbay.useorlose.storage

import java.io.File
import java.nio.file.Files
import java.nio.file.StandardCopyOption

/**
 * One-time relocation of the canonical store (issue #25).
 *
 * Before #25 the store lived under `noBackupFilesDir/useorlose`, which Android
 * always excludes from automatic cloud backup. It now lives under
 * `filesDir/useorlose` ([StorePaths.forContext]), which the app's backup rules
 * include. Existing stores are moved exactly once, at the composition root,
 * before any coordinator opens them.
 */
object StoreMigration {

    /**
     * Moves the whole store tree from [legacyRoot] into [newRoot] and returns
     * `true` when a move happened.
     *
     * Rules:
     * - If [newRoot] already holds content, it is authoritative and nothing is
     *   touched. A reinstall that restored from cloud backup lands directly at
     *   the new location, so the legacy directory is simply ignored.
     * - Otherwise, if [legacyRoot] holds content, it is renamed (atomically, on
     *   the same filesystem) into [newRoot]. No file is copied or rewritten, so
     *   generation digests and the pointer stay byte-identical.
     * - Otherwise nothing exists to migrate and `false` is returned.
     *
     * The two roots sit under the same app data directory on the same
     * filesystem, so [Files.move] is a rename, not a copy-and-delete.
     */
    fun migrate(legacyRoot: File, newRoot: File): Boolean {
        if (hasContent(newRoot)) return false
        if (!hasContent(legacyRoot)) return false
        newRoot.parentFile?.let { if (!it.isDirectory) it.mkdirs() }
        Files.move(legacyRoot.toPath(), newRoot.toPath(), StandardCopyOption.REPLACE_EXISTING)
        return true
    }

    private fun hasContent(root: File): Boolean =
        root.isDirectory && (root.listFiles()?.isNotEmpty() == true)
}
