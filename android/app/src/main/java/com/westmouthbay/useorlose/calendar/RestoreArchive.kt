package com.westmouthbay.useorlose.calendar

import com.westmouthbay.useorlose.core.CoreError
import com.westmouthbay.useorlose.storage.StoreDigest
import com.westmouthbay.useorlose.storage.StoreValidator
import java.io.ByteArrayOutputStream
import java.io.IOException
import java.io.InputStream
import java.nio.charset.CharacterCodingException

class RestoreArchive internal constructor(
    val displayName: String?,
    val text: String,
    val identity: String,
) {
    companion object {
        private const val MAX_BYTES = 20 * 1024 * 1024

        internal fun read(input: InputStream, displayName: String?, maxBytes: Int = MAX_BYTES): RestoreArchive {
            val output = ByteArrayOutputStream()
            val buffer = ByteArray(8192)
            while (true) {
                val remaining = maxBytes - output.size()
                val count = input.read(buffer, 0, minOf(buffer.size, remaining + 1))
                if (count < 0) break
                if (count == 0) throw IOException("The backup stream did not provide any data.")
                if (count > remaining) {
                    throw CoreError.Read("BACKUP_TOO_LARGE", "archive", "The backup exceeds the 20 MiB limit.")
                }
                output.write(buffer, 0, count)
            }
            val bytes = output.toByteArray()
            val text = try {
                StoreValidator.decodeUtf8Strict(bytes)
            } catch (_: CharacterCodingException) {
                throw CoreError.Read("BACKUP_NOT_UTF8", "archive", "The backup is not valid UTF-8.")
            }
            return RestoreArchive(displayName, text, StoreDigest.sha256(bytes))
        }
    }
}
