package com.westmouthbay.useorlose.storage

import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.sync.Mutex
import kotlinx.coroutines.sync.withLock
import kotlinx.coroutines.withContext
import org.json.JSONException
import org.json.JSONObject
import org.json.JSONTokener
import java.io.File
import java.io.IOException
import java.time.Clock
import java.util.Collections
import java.util.UUID

class StoreCoordinator(
    private val root: File,
    private val io: StoreIo = DiskStoreIo(),
    private val clock: Clock = Clock.systemUTC(),
) {

    private val mutex = Mutex()
    private val generationsDir = StorePaths.generationsDir(root)
    private val candidatesDir = StorePaths.candidatesDir(root)
    private val pointerFile = StorePaths.pointerFile(root)

    suspend fun open(): OpenResult = withStore { openLocked() }

    suspend fun beginCandidate(baseGenerationId: String?): StoreCandidate = withStore {
        if (baseGenerationId != null) {
            val opened = openLocked()
            require(opened is OpenResult.Ready && opened.snapshot.generationId == baseGenerationId) {
                "Base generation $baseGenerationId is not the active generation."
            }
        }
        StoreCandidate()
    }

    suspend fun publish(
        candidate: StoreCandidate,
        expectedBase: String?,
        fingerprint: String,
    ): PublishResult = withStore {
        val current = when (val opened = openLocked()) {
            OpenResult.Empty -> null
            is OpenResult.Ready -> opened.snapshot.generationId
            is OpenResult.Recoverable -> return@withStore PublishResult.Rejected(
                listOf(ValidationIssue("RECOVERY_REQUIRED", StorePaths.POINTER, "Recover saved data before writing.")),
            )
        }
        if (expectedBase != current) {
            return@withStore PublishResult.StaleBase
        }
        val files = candidate.files()
        val issues = StoreValidator.validate(files)
        if (issues.isNotEmpty()) {
            return@withStore PublishResult.Rejected(issues)
        }
        val generationId = StoreDigest.treeOfStrings(files)
        if (generationId == current) {
            return@withStore PublishResult.Published(generationId)
        }

        try {
            stageGeneration(generationId, files)
            writePointer(generationId, fingerprint)
        } catch (error: IOException) {
            return@withStore PublishResult.Failed(error.message ?: "store write failed")
        }
        try {
            cleanupLocked(keep = setOfNotNull(current, generationId))
        } catch (_: IOException) {
            // The new pointer is already durable. Cleanup can wait for another publish.
        }
        PublishResult.Published(generationId)
    }

    suspend fun recover(generationId: String): OpenResult = withStore {
        val opened = openLocked()
        if (opened is OpenResult.Recoverable && opened.choices.any { it.generationId == generationId }) {
            writePointer(generationId, fingerprint = "")
            openLocked()
        } else {
            opened
        }
    }

    /**
     * Restore verification seam (SC3): confirm a just-published restore is
     * the durable active generation. Returns exact [OpenResult.Ready] when
     * the pointer identity and fingerprint match the expected commit, passes
     * through [OpenResult.Recoverable], and returns null otherwise. With
     * [retryPointerDirectorySync], retries only the root directory flush
     * after a match and returns null if that flush fails. No rewrite,
     * cleanup, or publication happens here.
     */
    suspend fun verifyPublishedRestore(
        expectedGenerationId: String,
        fingerprint: String,
        retryPointerDirectorySync: Boolean,
    ): OpenResult? = withStore {
        try {
            val opened = openLocked()
            when (opened) {
                is OpenResult.Ready -> {
                    val pointer = readPointer()
                    if (opened.snapshot.generationId == expectedGenerationId &&
                        pointer != null &&
                        pointer.generationId == expectedGenerationId &&
                        pointer.fingerprint == fingerprint
                    ) {
                        if (retryPointerDirectorySync) {
                            try {
                                io.syncDirectory(root)
                            } catch (_: IOException) {
                                return@withStore null
                            }
                        }
                        opened
                    } else {
                        null
                    }
                }
                is OpenResult.Recoverable -> opened
                else -> null
            }
        } catch (_: IOException) {
            null
        }
    }

    private fun stageGeneration(generationId: String, files: Map<String, String>) {
        val destination = StorePaths.generationDir(root, generationId)
        if (io.exists(destination)) {
            if (loadGeneration(destination, generationId) != files) {
                throw IOException("A saved copy with this identity is damaged.")
            }
        } else {
            val staging = File(candidatesDir, UUID.randomUUID().toString())
            for ((name, text) in files) {
                io.write(File(staging, name), text.toByteArray(Charsets.UTF_8))
            }
            if (loadGeneration(staging, generationId) != files) {
                throw IOException("The staged copy failed verification.")
            }
            files.keys.asSequence().filter { '/' in it }.map { it.substringBefore('/') }.distinct()
                .forEach { io.syncDirectory(File(staging, it)) }
            io.syncDirectory(staging)
            io.move(staging, destination)
            io.syncDirectory(candidatesDir)
        }
        io.syncDirectory(generationsDir)
        // The parent files directory must also retain the root entry on first publication.
        root.parentFile?.let(io::syncDirectory)
    }

    private fun writePointer(generationId: String, fingerprint: String) {
        val pointer = JSONObject()
            .put("schema_version", 1)
            .put("generation_id", generationId)
            .put("committed_at", clock.instant().toString())
            .put("fingerprint", fingerprint)
        val temporary = File(root, "active.json.tmp")
        io.write(temporary, pointer.toString().toByteArray(Charsets.UTF_8))
        // Flush the generation and temporary pointer entries before switching the active pointer.
        io.syncDirectory(root)
        io.move(temporary, pointerFile)
        io.syncDirectory(root)
    }

    private fun openLocked(): OpenResult = try {
        if (io.exists(pointerFile)) {
            val pointer = readPointer()
            val snapshot = pointer?.let {
                loadGeneration(StorePaths.generationDir(root, it.generationId), it.generationId)
                    ?.let { files -> StorageSnapshot(it.generationId, files) }
            }
            if (snapshot == null) {
                OpenResult.Recoverable(recoveryChoices(io.list(generationsDir), pointer))
            } else {
                OpenResult.Ready(snapshot)
            }
        } else {
            val generations = io.list(generationsDir)
            if (generations.isEmpty()) OpenResult.Empty
            else OpenResult.Recoverable(recoveryChoices(generations, pointer = null))
        }
    } catch (_: IOException) {
        OpenResult.Recoverable(emptyList())
    }

    private fun loadGeneration(directory: File, generationId: String): Map<String, String>? {
        return try {
            val files = linkedMapOf<String, String>()
            for (entry in io.list(directory)) {
                when (entry.name) {
                    StorePaths.CONFIG -> files[entry.name] = StoreValidator.decodeUtf8Strict(io.read(entry))
                    "leave_years", "holiday_cache" -> {
                        for (file in io.list(entry)) {
                            val name = "${entry.name}/${file.name}"
                            if (StorePaths.isCanonical(name)) {
                                files[name] = StoreValidator.decodeUtf8Strict(io.read(file))
                            }
                        }
                    }
                }
            }
            if (StoreDigest.treeOfStrings(files) == generationId && StoreValidator.validate(files).isEmpty()) {
                Collections.unmodifiableMap(files)
            } else {
                null
            }
        } catch (_: IOException) {
            null
        }
    }

    private fun recoveryChoices(generations: List<File>, pointer: Pointer?): List<GenerationRef> =
        generations.mapNotNull { directory ->
            val id = directory.name
            if (!GENERATION_ID.matches(id)) return@mapNotNull null
            val files = loadGeneration(directory, id) ?: return@mapNotNull null
            GenerationRef(
                generationId = id,
                committedAt = pointer?.takeIf { it.generationId == id }?.committedAt ?: try {
                    io.lastModified(directory).toString()
                } catch (_: IOException) {
                    null
                },
                years = files.keys.mapNotNull(StorePaths::yearOf).sorted(),
            )
        }.sortedWith(compareByDescending<GenerationRef> { it.committedAt }.thenBy { it.generationId })

    private data class Pointer(val generationId: String, val committedAt: String?, val fingerprint: String?)

    private fun readPointer(): Pointer? {
        return try {
            val tokener = JSONTokener(StoreValidator.decodeUtf8Strict(io.read(pointerFile)))
            val value = tokener.nextValue() as? JSONObject ?: return null
            val id = value.opt("generation_id") as? String ?: return null
            if (tokener.nextClean() == '\u0000' && value.opt("schema_version") == 1 && GENERATION_ID.matches(id)) {
                Pointer(
                    id,
                    value.opt("committed_at") as? String,
                    value.opt("fingerprint") as? String,
                )
            } else {
                null
            }
        } catch (_: IOException) {
            null
        } catch (_: JSONException) {
            null
        }
    }

    private fun cleanupLocked(keep: Set<String>) {
        for (directory in io.list(generationsDir)) {
            if (directory.name !in keep && GENERATION_ID.matches(directory.name) &&
                loadGeneration(directory, directory.name) != null
            ) {
                io.delete(directory)
            }
        }
        for (candidate in io.list(candidatesDir)) {
            io.delete(candidate)
        }
    }

    private suspend fun <T> withStore(block: () -> T): T =
        withContext(Dispatchers.IO) { mutex.withLock { block() } }

    private companion object {
        val GENERATION_ID = Regex("[0-9a-f]{64}")
    }
}
