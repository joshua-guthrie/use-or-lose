package com.westmouthbay.useorlose.storage

import androidx.test.ext.junit.runners.AndroidJUnit4
import androidx.test.platform.app.InstrumentationRegistry
import com.chaquo.python.Python
import com.chaquo.python.android.AndroidPlatform
import com.westmouthbay.useorlose.core.DeleteEntryRequest
import com.westmouthbay.useorlose.core.EditPreview
import com.westmouthbay.useorlose.core.EditingBridge
import kotlinx.coroutines.runBlocking
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNotEquals
import org.junit.Assert.assertTrue
import org.junit.Before
import org.junit.Test
import org.junit.runner.RunWith
import java.io.File
import java.nio.file.Files

@RunWith(AndroidJUnit4::class)
class PrivateStoreTest {

    private val pinnedDigest = "03e9e1757f73015b356b900703a13a88390e854f274c7bce78bd2f9f00c7aea9"

    private val fixtureNames = listOf(
        "config.json",
        "leave_years/2026.json",
        "holiday_cache/federal_holidays_2026.json",
    )

    private fun targetContext() = InstrumentationRegistry.getInstrumentation().targetContext

    private fun assetsContext() = InstrumentationRegistry.getInstrumentation().context

    @Before
    fun resetStoreBetweenSuites() {
        // The I05 UI suites also publish fixture stores into the shared app
        // data directory; reset it so imports below always start clean and
        // test order cannot affect the result.
        StorePaths.forContext(targetContext()).deleteRecursively()
    }

    private fun tree(dir: File): Map<String, String> =
        Files.walk(dir.toPath())
            .filter { Files.isRegularFile(it) }
            .toList()
            .associate { it.toString() to it.toFile().readText(Charsets.UTF_8) }

    @Test
    fun fixtureImportsUnderNoBackupDirectoryAndReopens() = runBlocking {
        val storeRoot = StorePaths.forContext(targetContext())
        val coordinator = StoreCoordinator(storeRoot)

        val result = DeveloperFixture.importNamedAssets(assetsContext(), coordinator, fixtureNames)
        assertTrue(result is PublishResult.Published)
        assertEquals(pinnedDigest, (result as PublishResult.Published).generationId)

        val noBackup = targetContext().noBackupFilesDir.absolutePath
        assertTrue(storeRoot.absolutePath.startsWith(noBackup))

        val before = tree(storeRoot)
        val reopened = StoreCoordinator(storeRoot).open()
        assertTrue(reopened is OpenResult.Ready)
        assertEquals(pinnedDigest, (reopened as OpenResult.Ready).snapshot.generationId)
        assertEquals(before, tree(storeRoot))
    }

    @Test
    fun malformedCandidateIsRejectedWithoutReplacingTheStore() = runBlocking {
        val storeRoot = StorePaths.forContext(targetContext())
        val coordinator = StoreCoordinator(storeRoot)
        DeveloperFixture.importNamedAssets(assetsContext(), coordinator, fixtureNames)

        val candidate = StoreCandidate()
        for (name in fixtureNames) {
            candidate.put(name, assetsContext().assets.open(name).use { it.readBytes().decodeToString() })
        }
        candidate.put(
            "leave_years/2026.json",
            """{"schema_version": 1, "leave_year": 2026""",
        )

        val rejected = coordinator.publish(candidate, pinnedDigest, "test")
        assertTrue(rejected is PublishResult.Rejected)

        val reopened = StoreCoordinator(storeRoot).open()
        assertTrue(reopened is OpenResult.Ready)
        assertEquals(pinnedDigest, (reopened as OpenResult.Ready).snapshot.generationId)
    }

    @Test
    fun deletingFromAnOldCrlfLedgerPublishesExactlyTheCliBytes() = runBlocking {
        val context = targetContext()
        InstrumentationRegistry.getInstrumentation().runOnMainSync {
            if (!Python.isStarted()) Python.start(AndroidPlatform(context))
        }
        val root = StorePaths.forContext(context)
        val coordinator = StoreCoordinator(root)
        val ledgerName = "leave_years/2026.json"
        val files = fixtureNames.associateWith { name ->
            val text = assetsContext().assets.open(name).use { it.readBytes().decodeToString() }
            if (name == ledgerName) text.replace("\n", "\r\n") else text
        }
        val old = coordinator.publish(StoreCandidate(files), expectedBase = null, fingerprint = "sc2-crlf")
        assertTrue(old is PublishResult.Published)
        val base = (coordinator.open() as OpenResult.Ready).snapshot
        assertEquals(files, base.files)
        val beforeReview = tree(root)
        val request = DeleteEntryRequest(2026, "20260116-001", base.files.getValue(ledgerName), base.files)
        val bridge = EditingBridge()
        val reviewed = bridge.previewDeleteEntry(request)
        assertEquals(beforeReview, tree(root)) // Discarding this review requires no write.
        assertEquals(92.0, (reviewed.preview as EditPreview.Delete).value.entryDateBalanceHours!!, 0.0)

        // CLI void --id 20260116-001 --json on a Calendar 2026 scratch copy
        // with only the ledger's LF converted to CRLF before the edit.
        val expectedSha = "cba701c31379c19698e2c9a47ebc30bb08f37058a816ea8258ce5718c7a9a455"
        assertEquals(setOf(ledgerName), reviewed.files.keys)
        val edited = reviewed.files.getValue(ledgerName)
        assertEquals(expectedSha, StoreDigest.sha256(edited.toByteArray(Charsets.UTF_8)))
        val applied = coordinator.publish(
            StoreCandidate(base.files).put(ledgerName, edited),
            expectedBase = base.generationId,
            fingerprint = "sc2-delete",
        )
        assertTrue(applied is PublishResult.Published)
        val fresh = (coordinator.open() as OpenResult.Ready).snapshot
        assertNotEquals(base.generationId, fresh.generationId)
        val generation = StorePaths.generationDir(root, fresh.generationId)
        assertEquals(expectedSha, StoreDigest.sha256(File(generation, ledgerName).readBytes()))
        assertEquals(files - ledgerName, fresh.files - ledgerName)
        val prior = StorePaths.generationDir(root, base.generationId)
        assertEquals(files.getValue(ledgerName), File(prior, ledgerName).readText(Charsets.UTF_8))
    }

    @Test
    fun invalidUtf8FixtureFailsStrictDecoding() {
        val bytes = assetsContext().assets.open("invalid-utf8/leave_years/2026.json").use { it.readBytes() }
        val failure = runCatching { StoreValidator.decodeUtf8Strict(bytes) }.exceptionOrNull()
        assertTrue(failure is java.nio.charset.CharacterCodingException)
    }
}
