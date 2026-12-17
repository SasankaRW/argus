package dev.argus.companion

import android.content.Context
import android.util.Log
import org.json.JSONObject

/** Waking the PC, shared by the "You're home" card and the widgets. Blocking: call from a thread. */
object PcWake {
    private const val TAG = "argus-wake"

    /** Ask Argus to send the wake signal. Null when it was sent, else why not, in words for the screen. */
    fun send(ctx: Context): String? {
        val prefs = Prefs(ctx)
        return try {
            val r = Api(prefs.url, prefs.token).post("/power/wake", JSONObject())
            AppLog.i(ctx, "wake", "asked Argus to wake the PC: ${r.status}")
            when {
                r.status < 300 -> { prefs.wakePressedAt = System.currentTimeMillis(); null }
                r.status in 401..403 -> "Argus refused this phone's token"
                else -> "Argus couldn't send the signal"
            }
        } catch (e: Exception) {
            Log.w(TAG, "wake", e)
            AppLog.i(ctx, "wake", "asked Argus to wake the PC: can't reach it (${e.javaClass.simpleName})")
            "Can't reach Argus. Is Tailscale on?"
        }
    }

    /** GET /power, or null when Argus is out of reach or refuses. */
    fun power(ctx: Context): JSONObject? = try {
        val prefs = Prefs(ctx)
        Api(prefs.url, prefs.token).call("GET", "/power").takeIf { it.status < 300 }?.json()
    } catch (e: Exception) {
        Log.w(TAG, "power", e)
        null
    }
}
