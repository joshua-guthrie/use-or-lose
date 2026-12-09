package com.westmouthbay.useorlose.storage

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Rule
import org.junit.Test
import org.junit.rules.TemporaryFolder
import java.io.File

class StoreMigrationTest {

    @get:Rule
    val temporary = TemporaryFolder()

    private val generationId = "a".repeat(64)

    private fun legacyRoot(): File = File(temporary.root, "no_backup/useorlose")

    private fun newRoot(): File = File(temporary.root, "files/useorlose")

    private fun seedStore(root: File) {
        val generation = File(root, "generations/$generationId")
        File(generation, "leave_years").mkdirs()
        File(root, StorePaths.POINTER).writeText(
            """{"schema_version":1,"generation_id":"$generationId"}""",
        )
        File(generation, StorePaths.CONFIG).writeText("""{"schema_version":1}""")
        File(generation, "leave_years/2026.json").writeText("""{"leave_year":2026}""")
    }

    @Test
    fun movesLegacyStoreIntoBackupEligibleRootWithoutRewritingIt() {
        seedStore(legacyRoot())
        val before = snapshotOf(legacyRoot())

        assertTrue(StoreMigration.migrate(legacyRoot(), newRoot()))

        assertFalse(legacyRoot().exists())
        assertTrue(newRoot().exists())
        assertEquals(before, snapshotOf(newRoot()))
    }

    @Test
    fun leavesNewRootAloneWhenItAlreadyHasContent() {
        seedStore(newRoot())
        seedStore(legacyRoot())
        val before = snapshotOf(newRoot())

        assertFalse(StoreMigration.migrate(legacyRoot(), newRoot()))

        assertTrue(legacyRoot().exists())
        assertEquals(before, snapshotOf(newRoot()))
    }

    @Test
    fun doesNothingWhenNeitherRootHasContent() {
        assertFalse(StoreMigration.migrate(legacyRoot(), newRoot()))
        assertFalse(newRoot().exists())
    }

    @Test
    fun isIdempotentAcrossRepeatedCalls() {
        seedStore(legacyRoot())

        assertTrue(StoreMigration.migrate(legacyRoot(), newRoot()))
        assertFalse(StoreMigration.migrate(legacyRoot(), newRoot()))
    }

    private fun snapshotOf(root: File): Map<String, String> =
        root.walkTopDown()
            .filter { it.isFile }
            .associate { it.relativeTo(root).path to it.readText(Charsets.UTF_8) }
}
