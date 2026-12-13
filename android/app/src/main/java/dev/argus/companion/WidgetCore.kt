package dev.argus.companion

import org.json.JSONArray
import org.json.JSONObject
import java.time.Instant
import java.time.LocalDate
import java.time.ZoneId
import java.time.format.DateTimeFormatter
import java.util.Locale

/** What the home screen widget shows, worked out from Argus's answers. Pure, so it is tested on the JVM. */
object WidgetCore {
    /** In the order of the pages in the widget layouts' flippers. */
    enum class State { OFF, WAKING, ON, NEEDS_YOU, AWAY }

    data class Look(val state: State, val sub: String, val needs: Int = 0, val wakeAtMs: Long = 0)

    const val ANSWER_MS = 150_000L  // Argus gives a woken PC this long too (power.WAKE_ANSWER_S)
    private const val SENT_MS = 10_000L  // just pressed here: Argus may not say "waiting" yet
    private const val MISSED_MS = 15 * 60_000L

    /** [power] is GET /power (null: Argus is out of reach), [pending] the waiting approvals, [pressedMs] when Wake
     *  was pressed on this phone (0: not). */
    fun look(power: JSONObject?, pending: JSONArray?, pressedMs: Long, nowMs: Long, zone: ZoneId = ZoneId.systemDefault()): Look {
        if (power == null) return Look(State.AWAY, "Is Tailscale on?")
        val needs = pending?.length() ?: 0
        if (power.optBoolean("pc_online")) {
            if (needs == 0) return Look(State.ON, "PC and Argus are on")
            val title = pending!!.optJSONObject(0)?.let { text(it, "title") }.orEmpty()
            return Look(State.NEEDS_YOU, title.ifBlank { "Open Argus to see it" }, needs)
        }
        val check = power.optJSONObject("wake_check")
        val at = ((check?.optDouble("at", 0.0) ?: 0.0) * 1000).toLong()
        if (check?.optString("result") == "waiting" && nowMs - at < ANSWER_MS) return Look(State.WAKING, "", needs, at)
        if (nowMs - pressedMs in 0 until SENT_MS) return Look(State.WAKING, "", needs, pressedMs)
        if (check?.optString("result") == "no_answer" && nowMs - at < MISSED_MS) return Look(State.OFF, "It didn't wake", needs)
        val since = since(power, nowMs, zone)
        return Look(State.OFF, if (since.isEmpty()) "Argus is fine" else "Since $since", needs)
    }

    /** When Argus last heard from the PC: "16:10", "yesterday 16:10", "Tuesday", "3 Dec", or "" when it doesn't know. */
    fun since(power: JSONObject, nowMs: Long, zone: ZoneId = ZoneId.systemDefault()): String {
        val seen = power.optJSONObject("pc")?.optDouble("last_seen", 0.0) ?: 0.0
        if (seen.isNaN() || seen <= 0) return ""
        val t = Instant.ofEpochMilli((seen * 1000).toLong()).atZone(zone)
        val today: LocalDate = Instant.ofEpochMilli(nowMs).atZone(zone).toLocalDate()
        fun f(p: String) = t.format(DateTimeFormatter.ofPattern(p, Locale.ENGLISH))
        return when (today.toEpochDay() - t.toLocalDate().toEpochDay()) {
            0L -> f("HH:mm")
            1L -> "yesterday " + f("HH:mm")
            in 2L..6L -> f("EEEE")
            else -> f("d MMM")
        }
    }

    /** Too small (in dp) for the buttons: show the PC only. 0 is a launcher that doesn't say. */
    fun small(width: Int, height: Int): Boolean = width in 1 until 240 || height in 1 until 130

    /** The card's line while it waits. */
    fun hint(lastWakeS: Int): String = if (lastWakeS in 1..149) "Last time it took $lastWakeS seconds" else "This can take a minute"

    /** Seconds until the widget is worth refreshing again. Screen off: nobody is looking. */
    fun nextPollS(state: State, screenOn: Boolean): Long = when {
        state == State.WAKING -> 2
        !screenOn -> 15 * 60
        else -> 20
    }

    private fun text(o: JSONObject, key: String) = if (o.isNull(key)) "" else o.optString(key)
}
