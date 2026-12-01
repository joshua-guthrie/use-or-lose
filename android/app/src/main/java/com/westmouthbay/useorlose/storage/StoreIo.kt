package com.westmouthbay.useorlose.storage

import java.io.File
import java.nio.channels.FileChannel
import java.nio.file.Files
import java.nio.file.LinkOption.NOFOLLOW_LINKS
import java.nio.file.NoSuchFileException
import java.nio.file.StandardCopyOption.ATOMIC_MOVE
import java.nio.file.StandardCopyOption.REPLACE_EXISTING
import java.nio.file.StandardOpenOption.READ
import java.nio.file.attribute.BasicFileAttributes
import java.time.Instant

interface StoreIo {
    fun write(path: File, bytes: ByteArray)

    fun read(path: File): ByteArray

    fun move(source: File, target: File)

    fun syncDirectory(path: File)

    fun lastModified(path: File): Instant

    fun delete(path: File)

    fun exists(path: File): Boolean

    fun list(path: File): List<File>

    fun mkdirs(path: File)
}

class DiskStoreIo : StoreIo {

    override fun write(path: File, bytes: ByteArray) {
        path.parentFile?.let(::mkdirs)
        java.io.FileOutputStream(path).use { stream ->
            stream.write(bytes)
            stream.fd.sync()
        }
    }

    override fun read(path: File): ByteArray = path.readBytes()

    override fun move(source: File, target: File) {
        target.parentFile?.let(::mkdirs)
        Files.move(source.toPath(), target.toPath(), ATOMIC_MOVE, REPLACE_EXISTING)
    }

    override fun syncDirectory(path: File) {
        FileChannel.open(path.toPath(), READ).use { it.force(true) }
    }

    override fun lastModified(path: File): Instant =
        Files.getLastModifiedTime(path.toPath(), NOFOLLOW_LINKS).toInstant()

    override fun delete(path: File) {
        path.deleteRecursively()
    }

    override fun exists(path: File): Boolean = try {
        Files.readAttributes(path.toPath(), BasicFileAttributes::class.java, NOFOLLOW_LINKS)
        true
    } catch (_: NoSuchFileException) {
        false
    }

    override fun list(path: File): List<File> = try {
        Files.newDirectoryStream(path.toPath()).use { entries -> entries.map { it.toFile() } }
    } catch (_: NoSuchFileException) {
        emptyList()
    }

    override fun mkdirs(path: File) {
        Files.createDirectories(path.toPath())
    }
}
