package dev.argus.companion

import android.content.Context

/** Where Argus is and the worker token, kept on the phone only. */
class Prefs(context: Context) {
    private val sp = context.getSharedPreferences("argus", Context.MODE_PRIVATE)

    var url: String
        get() = sp.getString("url", "") ?: ""
        set(v) = sp.edit().putString("url", v.trim().trimEnd('/')).apply()

    var token: String
        get() = sp.getString("token", "") ?: ""
        set(v) = sp.edit().putString("token", v.trim()).apply()

    var worker: Boolean
        get() = sp.getBoolean("worker", true)
        set(v) = sp.edit().putBoolean("worker", v).apply()

    /** Clipboard and link sync with the PC (off: nothing is read or sent, incoming clips are refused). */
    var clipSync: Boolean
        get() = sp.getBoolean("clip_sync", true)
        set(v) = sp.edit().putBoolean("clip_sync", v).apply()

    /** The device clips go to; the PC unless changed. */
    var clipPeer: String
        get() = sp.getString("clip_peer", "pc") ?: "pc"
        set(v) = sp.edit().putString("clip_peer", v.trim().ifEmpty { "pc" }).apply()

    /** When Wake was last pressed here, and how long the PC took the last time the card followed it. */
    var wakePressedAt: Long
        get() = sp.getLong("wake_pressed_at", 0)
        set(v) = sp.edit().putLong("wake_pressed_at", v).apply()
    var lastWakeS: Int
        get() = sp.getInt("last_wake_s", 0)
        set(v) = sp.edit().putInt("last_wake_s", v).apply()

    /** GET /island as last read: your shortcuts, for the widget. */
    var island: String
        get() = sp.getString("island", "") ?: ""
        set(v) = sp.edit().putString("island", v).apply()

    val ready: Boolean get() = url.startsWith("http://") || url.startsWith("https://")
}
