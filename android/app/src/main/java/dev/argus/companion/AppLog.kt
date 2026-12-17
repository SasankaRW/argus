package dev.argus.companion

import android.content.Context
import android.util.Log
import java.io.File
import java.text.SimpleDateFormat
import java.util.Date
import java.util.Locale

/**
 * A small log of what the app decided (the "You're home" card, arrivals, wakes), kept so a miss can be explained
 * later. One file, at most [MAX] bytes: past that only the newest half is kept. It sits in the app's own folder on
 * shared storage, so `adb pull /sdcard/Android/data/dev.argus.companion/files/argus-log.txt` reads it.
 */
object AppLog {
    const val MAX = 64 * 1024
    private const val NAME = "argus-log.txt"
    private val lock = Any()

    fun i(ctx: Context, tag: String, msg: String) {
        Log.i("argus-$tag", msg)
        runCatching {
            val dir = ctx.applicationContext.getExternalFilesDir(null) ?: return
            val f = File(dir, NAME)
            val stamp = SimpleDateFormat("yyyy-MM-dd HH:mm:ss", Locale.US).format(Date())
            synchronized(lock) {
                f.appendText("$stamp $tag: $msg\n")
                if (f.length() > MAX) f.writeText(trimmed(f.readText(), MAX))
            }
        }
    }

    /** The newest whole lines of [text] that fit in half of [max]. */
    fun trimmed(text: String, max: Int): String {
        if (text.length <= max) return text
        val tail = text.substring(text.length - max / 2)
        val nl = tail.indexOf('\n')
        return if (nl in 0 until tail.length - 1) tail.substring(nl + 1) else tail
    }
}
