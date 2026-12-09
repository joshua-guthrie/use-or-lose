package com.westmouthbay.useorlose.share

import org.junit.Assert.assertEquals
import org.junit.Rule
import org.junit.Test
import org.junit.rules.TemporaryFolder
import java.io.File

/**
 * Pins the planner's retention numbers (admission brief section 3.4) without
 * any Android dependency: files older than 7 days are always evicted, and
 * more than 64 files evict the oldest first.
 */
class ReportSharePolicyTest {

    @get:Rule
    val tmp = TemporaryFolder()

    private val day = 24L * 60 * 60 * 1000

    private fun file(name: String, ageMillis: Long): File {
        val file = tmp.newFile(name)
        file.setLastModified(System.currentTimeMillis() - ageMillis)
        return file
    }

    @Test
    fun olderThanSevenDaysAreCandidates() {
        val fresh = file("fresh.png", day)
        val old = file("old.png", 8 * day)
        val candidates = ReportSharePolicy.evictCandidates(listOf(fresh, old), System.currentTimeMillis())
        assertEquals(listOf(old), candidates)
    }

    @Test
    fun justUnderSevenDaysIsKept() {
        val boundary = file("boundary.png", 7 * day - 1_000)
        val candidates = ReportSharePolicy.evictCandidates(listOf(boundary), System.currentTimeMillis())
        assertEquals(emptyList<File>(), candidates)
    }

    @Test
    fun justOverSevenDaysIsEvicted() {
        val boundary = file("boundary.png", 7 * day + 1_000)
        val candidates = ReportSharePolicy.evictCandidates(listOf(boundary), System.currentTimeMillis())
        assertEquals(listOf(boundary), candidates)
    }

    @Test
    fun overSixtyFourFilesEvictsOldestFirst() {
        // One minute apart: a filesystem that stores file times at second
        // granularity must not collapse two files onto the same timestamp,
        // because a tie would let the stable sort evict in creation order.
        val files = (1..65).map { file("f$it.png", 60_000L * it) }
        val candidates = ReportSharePolicy.evictCandidates(files, System.currentTimeMillis())
        // f65 has the largest age, so it is the oldest and must go first.
        assertEquals(listOf(files.last()), candidates)
    }

    @Test
    fun combinedBoundsEvictAgeThenOverflow() {
        val old = (1..10).map { file("old$it.png", 8 * day) }
        val young = (1..60).map { file("young$it.png", 60_000L * it) }
        val candidates = ReportSharePolicy.evictCandidates(old + young, System.currentTimeMillis())
        // 10 too-old files evicted; 60 young files are under the 64 bound, so nothing else.
        assertEquals(old.toSet(), candidates.toSet())
    }
}
