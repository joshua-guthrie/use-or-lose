package com.westmouthbay.useorlose.share

import android.content.ClipData
import android.content.Context
import android.content.Intent
import androidx.core.content.FileProvider
import java.io.File
import java.util.UUID

/**
 * Row 8, 8C: the report-share cache.
 *
 * Every Share writes the shared renderer's exact bytes to a NEW file with a
 * random name under `cacheDir/report-share/`. Repeating a share never
 * overwrites an earlier file, so a delayed reader (for example an email app
 * that opens the first attachment only after a second share) still gets the
 * right bytes. The pretty filename the receiver sees is carried on the
 * intent's ClipData, not in the on-disk name.
 */
class ReportShareCache(private val context: Context) {

    val directory: File = File(context.cacheDir, "report-share")

    /** Write one shared artifact and run the retention cleanup. */
    fun write(bytes: ByteArray, extension: String, preferredName: String? = null): File {
        check(directory.exists() || directory.mkdirs()) { "Cannot create the report-share cache directory." }
        // Issue #16: the pretty file name now lands on disk too, because the
        // system share sheet preview shows the provider's file name, not the
        // ClipData label. A same-day duplicate gets a " (2)" suffix instead
        // of being overwritten, so a delayed reader still gets its bytes.
        val target = if (preferredName != null) {
            val base = preferredName
                .replace(Regex("[^A-Za-z0-9 ._\\-\\[\\]]"), "_")
                .takeIf { it.isNotBlank() }
            if (base == null) {
                File(directory, "${UUID.randomUUID()}.$extension")
            } else {
                val stem = if (base.endsWith(".$extension")) base.removeSuffix(".$extension") else base
                var candidate = File(directory, "$stem.$extension")
                var n = 2
                while (candidate.exists()) {
                    candidate = File(directory, "$stem ($n).$extension")
                    n += 1
                }
                candidate
            }
        } else {
            File(directory, "${UUID.randomUUID()}.$extension")
        }
        target.writeBytes(bytes)
        evict()
        return target
    }

    fun uri(file: File) = FileProvider.getUriForFile(context, "${context.packageName}.share", file)

    fun revokeReadGrant(file: File) {
        context.revokeUriPermission(uri(file), Intent.FLAG_GRANT_READ_URI_PERMISSION)
    }

    /**
     * Best-effort cleanup. It never throws into the caller and never touches
     * anything outside `report-share/`: the canonical store, the backup cache,
     * the leave-year-share cache and the legacy report cache are all out of
     * scope. Runs after each successful share and once at app start.
     */
    fun evict(nowMillis: Long = System.currentTimeMillis()) {
        val files = directory.listFiles() ?: return
        for (file in ReportSharePolicy.evictCandidates(files.toList(), nowMillis)) {
            runCatching { revokeReadGrant(file) }
            runCatching { file.delete() }
        }
    }
}

/**
 * The pure retention policy with the planner's pinned numbers:
 * a shared file older than 7 days (168 hours) is removed, and when more than
 * 64 files exist the oldest are removed first. This object has no Android
 * dependency so the JVM unit tests can pin the rules exactly.
 */
object ReportSharePolicy {

    /** Seven days, in milliseconds (the admission brief's 168-hour age bound). */
    const val MAX_AGE_MILLIS: Long = 7L * 24 * 60 * 60 * 1000

    /** Keep at most this many shared files. */
    const val MAX_COUNT: Int = 64

    fun evictCandidates(files: List<File>, nowMillis: Long): List<File> {
        val byOldest = files.sortedBy { it.lastModified() }
        val candidates = LinkedHashSet<File>()
        for (file in byOldest) {
            if (nowMillis - file.lastModified() > MAX_AGE_MILLIS) {
                candidates += file
            }
        }
        if (byOldest.size > MAX_COUNT) {
            candidates += byOldest.take(byOldest.size - MAX_COUNT)
        }
        return candidates.toList()
    }
}

/** Build the read-only Sharesheet intent for one shared file. */
fun reportShareIntent(context: Context, file: File, visibleName: String, mimeType: String): Intent {
    val uri = FileProvider.getUriForFile(context, "${context.packageName}.share", file)
    return Intent(Intent.ACTION_SEND).apply {
        type = mimeType
        putExtra(Intent.EXTRA_STREAM, uri)
        clipData = ClipData.newRawUri(visibleName, uri)
        addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION)
    }
}

/** Build the read-only Sharesheet intent for several shared files (issue #85). */
fun reportShareIntentMultiple(
    context: Context,
    files: List<File>,
    visibleNames: List<String>,
    mimeType: String,
): Intent {
    val uris = files.map { FileProvider.getUriForFile(context, "${context.packageName}.share", it) }
    return Intent(Intent.ACTION_SEND_MULTIPLE).apply {
        type = mimeType
        putParcelableArrayListExtra(Intent.EXTRA_STREAM, ArrayList(uris))
        clipData = ClipData.newRawUri(visibleNames.firstOrNull() ?: "", uris.firstOrNull())
        uris.drop(1).forEach { clipData?.addItem(ClipData.Item(it)) }
        addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION)
    }
}

/** Wrap a send intent in the system chooser. */
fun shareChooser(context: Context, sendIntent: Intent, titleRes: Int): Intent =
    Intent.createChooser(sendIntent, context.getString(titleRes))
