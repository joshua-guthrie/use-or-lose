package com.westmouthbay.useorlose.calendar

import com.westmouthbay.useorlose.core.CoreError
import com.westmouthbay.useorlose.storage.StoreDigest
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNotEquals
import org.junit.Assert.assertThrows
import org.junit.Test
import java.io.ByteArrayInputStream

class RestoreArchiveTest {
    @Test
    fun selectionKeepsTheExactBytesAndNameAtTheSizeLimit() {
        val text = "{\"description\":\"Café\"}\n"
        val bytes = text.toByteArray(Charsets.UTF_8)
        val selected = RestoreArchive.read(ByteArrayInputStream(bytes), "selected.json", maxBytes = bytes.size)
        assertEquals("selected.json", selected.displayName)
        assertEquals(text, selected.text)
        assertEquals(StoreDigest.sha256(bytes), selected.identity)

        val editedBytes = text.trimEnd().toByteArray(Charsets.UTF_8)
        val edited = RestoreArchive.read(ByteArrayInputStream(editedBytes), null, maxBytes = bytes.size)
        assertNotEquals(selected.identity, edited.identity)
    }

    @Test
    fun oversizedSelectionReadsOnlyOneBytePastTheLimit() {
        val input = ByteArrayInputStream(ByteArray(17))
        val error = assertThrows(CoreError.Read::class.java) {
            RestoreArchive.read(input, null, maxBytes = 10)
        }
        assertEquals("BACKUP_TOO_LARGE", error.code)
        assertEquals(6, input.available())
    }

    @Test
    fun malformedUtf8FailsBeforeBecomingARestoreSelection() {
        val input = ByteArrayInputStream(byteArrayOf(0xC3.toByte(), 0x28))
        val error = assertThrows(CoreError.Read::class.java) { RestoreArchive.read(input, null) }
        assertEquals("BACKUP_NOT_UTF8", error.code)
    }
}
