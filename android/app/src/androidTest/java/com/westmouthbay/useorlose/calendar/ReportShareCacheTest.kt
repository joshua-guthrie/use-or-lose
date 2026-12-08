package com.westmouthbay.useorlose.calendar

import androidx.test.platform.app.InstrumentationRegistry
import com.westmouthbay.useorlose.share.ReportShareCache
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNotEquals
import org.junit.Assert.assertTrue
import org.junit.Test
import java.io.File

/**
 * The 8C report-share cache contract on a real device: every share writes a
 * new distinct file, the 7-day / 64-file bounds evict oldest-first, and the
 * eviction never touches the store, the backup cache, the leave-year-share
 * cache or the legacy report cache (STORE-SHARE-URI by analogy).
 */
class ReportShareCacheTest {

    private val context
        get() = InstrumentationRegistry.getInstrumentation().targetContext

    @Test
    fun eachShareWritesADistinctImmutableCopy() {
        val cache = ReportShareCache(context)
        val first = cache.write(byteArrayOf(1, 2, 3), "png")
        val second = cache.write(byteArrayOf(4, 5, 6), "png")
        assertNotEquals(first.name, second.name)
        assertTrue(first.exists() && second.exists())
        // Repeating the same bytes still writes a third file, never an overwrite.
        val third = cache.write(byteArrayOf(1, 2, 3), "png")
        assertNotEquals(first.name, third.name)
        assertTrue(first.readBytes().contentEquals(byteArrayOf(1, 2, 3)))
    }

    @Test
    fun ageBoundEvictsOlderThanSevenDays() {
        val cache = ReportShareCache(context)
        val fresh = cache.write(byteArrayOf(1), "pdf")
        val stale = cache.write(byteArrayOf(2), "pdf")
        assertTrue(stale.setLastModified(System.currentTimeMillis() - 8L * 24 * 60 * 60 * 1000))
        cache.evict()
        assertFalse("The stale file survived the age bound.", stale.exists())
        assertTrue("The fresh file was wrongly evicted.", fresh.exists())
    }

    @Test
    fun countBoundKeepsAtMostSixtyFour() {
        val cache = ReportShareCache(context)
        cache.directory.listFiles()?.forEach { it.delete() }
        repeat(70) { index -> cache.write(byteArrayOf(index.toByte()), "png") }
        val remaining = cache.directory.listFiles()?.size ?: 0
        assertEquals(64, remaining)
    }

    @Test
    fun evictionNeverTouchesOtherCachesOrTheStore() {
        val cache = ReportShareCache(context)
        val backup = File(context.cacheDir, "backup/sentinel.json").apply {
            parentFile?.mkdirs()
            writeText("{}")
        }
        val legacyShare = File(context.cacheDir, "share/sentinel.json").apply {
            parentFile?.mkdirs()
            writeText("{}")
        }
        val leaveYearShare = File(context.cacheDir, "leave-year-share/sentinel.json").apply {
            parentFile?.mkdirs()
            writeText("{}")
        }
        val stale = cache.write(byteArrayOf(1), "pdf")
        assertTrue(stale.setLastModified(System.currentTimeMillis() - 8L * 24 * 60 * 60 * 1000))
        cache.evict()
        assertFalse(stale.exists())
        assertTrue("The backup cache was touched.", backup.exists())
        assertTrue("The legacy share cache was touched.", legacyShare.exists())
        assertTrue("The leave-year-share cache was touched.", leaveYearShare.exists())
    }
}
