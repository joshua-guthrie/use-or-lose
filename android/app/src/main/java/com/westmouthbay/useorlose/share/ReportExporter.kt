package com.westmouthbay.useorlose.share

import android.content.ClipData
import android.content.Context
import android.content.Intent
import android.graphics.Bitmap
import android.graphics.Canvas
import android.graphics.Color
import android.graphics.Paint
import android.graphics.pdf.PdfDocument
import androidx.core.content.FileProvider
import com.westmouthbay.useorlose.R
import com.westmouthbay.useorlose.calendar.BalancePresentation
import java.io.File
import java.io.FileOutputStream

/** The report text lines handed to the renderer (I15). */
data class ReportPage(
    val title: String,
    val sections: List<ReportSection>,
) {
    data class ReportSection(
        val heading: String,
        val rows: List<Pair<String, String>>,
    )
}

/**
 * The share renderer: the current report as a text PDF or PNG in the app's
 * share cache, handed to the system Sharesheet through the FileProvider.
 * One tap opens the chooser; a failed render throws so the caller can offer
 * Retry without opening the Sharesheet.
 */
class ReportExporter(private val context: Context) {

    fun renderPdf(page: ReportPage, fileName: String): File {
        val directory = shareDirectory()
        val target = File(directory, fileName)
        val document = PdfDocument()
        val density = context.resources.displayMetrics.density
        val pageWidth = (595 * density).toInt()
        val pageHeight = (842 * density).toInt()
        val info = PdfDocument.PageInfo.Builder(pageWidth, pageHeight, 1).create()
        val pdfPage = document.startPage(info)
        drawPage(pdfPage.canvas, pageWidth, pageHeight, density, page)
        document.finishPage(pdfPage)
        FileOutputStream(target).use(document::writeTo)
        document.close()
        return target
    }

    fun renderPng(page: ReportPage, fileName: String): File {
        val directory = shareDirectory()
        val target = File(directory, fileName)
        val density = context.resources.displayMetrics.density
        val width = (595 * density).toInt()
        val height = (842 * density).toInt()
        val bitmap = Bitmap.createBitmap(width, height, Bitmap.Config.ARGB_8888)
        val canvas = Canvas(bitmap)
        drawPage(canvas, width, height, density, page)
        FileOutputStream(target).use { output -> bitmap.compress(Bitmap.CompressFormat.PNG, 100, output) }
        return target
    }

    private fun drawPage(
        canvas: Canvas,
        width: Int,
        height: Int,
        density: Float,
        page: ReportPage,
    ) {
        canvas.drawColor(Color.WHITE)
        val text = Paint(Paint.ANTI_ALIAS_FLAG).apply { color = Color.BLACK }
        val heading = Paint(Paint.ANTI_ALIAS_FLAG).apply {
            color = Color.BLACK
            this.textSize = 20 * density
            isFakeBoldText = true
        }
        val section = Paint(Paint.ANTI_ALIAS_FLAG).apply {
            color = Color.DKGRAY
            this.textSize = 14 * density
            isFakeBoldText = true
        }
        text.textSize = 12 * density
        var y = 40f * density
        canvas.drawText(page.title, 24f * density, y, heading)
        y += 24 * density
        for (block in page.sections) {
            canvas.drawText(block.heading, 24f * density, y, section)
            y += 18 * density
            for ((label, value) in block.rows) {
                val line = "$label: $value"
                canvas.drawText(line, 24f * density, y, text)
                y += 16 * density
                if (y > height - 24f * density) {
                    y = 40f * density
                }
            }
            y += 8 * density
        }
    }

    fun shareUri(file: File): Intent {
        val uri = fileUri(file)
        return Intent(Intent.ACTION_SEND).apply {
            type = when (file.extension) {
                "json" -> "application/json"
                "png" -> "image/png"
                else -> "application/pdf"
            }
            putExtra(Intent.EXTRA_STREAM, uri)
            clipData = ClipData.newRawUri(file.name, uri)
            addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION)
        }
    }

    fun revokeReadGrant(file: File) {
        context.revokeUriPermission(fileUri(file), Intent.FLAG_GRANT_READ_URI_PERMISSION)
    }

    private fun fileUri(file: File) = FileProvider.getUriForFile(context, "${context.packageName}.share", file)

    private fun shareDirectory(): File {
        val directory = File(context.cacheDir, "share")
        if (!directory.exists()) {
            check(directory.mkdirs()) { "Cannot create the share cache directory." }
        }
        return directory
    }

    companion object {
        fun chooser(context: Context, sendIntent: Intent, titleRes: Int): Intent =
            Intent.createChooser(sendIntent, context.getString(titleRes))
    }
}

private val DAY_FORMAT = java.time.format.DateTimeFormatter.ofPattern("MMM d", java.util.Locale.getDefault())

/** The month-report page (T-REP-MONTH-01, T-REP-SHARE-01). */
fun monthReportPage(
    result: com.westmouthbay.useorlose.core.MonthReportResult,
    context: Context,
    includeToday: Boolean = true,
): ReportPage {
    val sections = result.periods.mapIndexed { index, period ->
        val rows = buildList {
            add(context.getString(R.string.share_period_span, DAY_FORMAT.format(period.start), DAY_FORMAT.format(period.end)) to "")
            add(context.getString(R.string.share_payday) to (period.payday?.let(DAY_FORMAT::format) ?: "—"))
            for (category in period.close.keys.sorted()) {
                val label = BalancePresentation.fullLabel(context, category)
                val earned = BalancePresentation.formatHours(period.earned[category] ?: 0.0)
                val used = BalancePresentation.formatHours(period.used[category] ?: 0.0)
                val close = BalancePresentation.formatHours(period.close[category] ?: 0.0)
                add(label to context.getString(R.string.share_period_totals, earned, used, close))
            }
        }
        ReportPage.ReportSection(
            heading = context.getString(R.string.share_period_heading, index + 1),
            rows = rows,
        )
    }
    val sectionsBuilder = sections.toMutableList()
    if (includeToday) {
        sectionsBuilder += ReportPage.ReportSection(
            heading = context.getString(R.string.share_today_heading),
            rows = result.today.keys.sorted().map { category ->
                BalancePresentation.fullLabel(context, category) to
                    (BalancePresentation.formatHours(result.today[category] ?: 0.0) + " h")
            },
        )
    }
    return ReportPage(
        title = context.getString(R.string.share_month_title, result.year, result.month),
        sections = sectionsBuilder,
    )
}
