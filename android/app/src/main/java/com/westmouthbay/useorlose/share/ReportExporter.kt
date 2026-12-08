package com.westmouthbay.useorlose.share

import android.content.ClipData
import android.content.Context
import android.content.Intent
import androidx.core.content.FileProvider
import java.io.File

/**
 * The JSON backup share helper (I16, I17).
 *
 * Image and PDF report sharing no longer lives in this file. Row 8 cut the
 * phone over to the shared renderer: the PNG and PDF bytes are produced by
 * the same renderer the desktop and CLI use, and are written through
 * [ReportShareCache]. Only the JSON envelope shares (backup and leave-year)
 * still use this helper.
 */
class ReportExporter(private val context: Context) {

    fun shareUri(file: File): Intent {
        val uri = fileUri(file)
        return Intent(Intent.ACTION_SEND).apply {
            type = "application/json"
            putExtra(Intent.EXTRA_STREAM, uri)
            clipData = ClipData.newRawUri(file.name, uri)
            addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION)
        }
    }

    fun revokeReadGrant(file: File) {
        context.revokeUriPermission(fileUri(file), Intent.FLAG_GRANT_READ_URI_PERMISSION)
    }

    private fun fileUri(file: File) = FileProvider.getUriForFile(context, "${context.packageName}.share", file)

    companion object {
        fun chooser(context: Context, sendIntent: Intent, titleRes: Int): Intent =
            Intent.createChooser(sendIntent, context.getString(titleRes))
    }
}
