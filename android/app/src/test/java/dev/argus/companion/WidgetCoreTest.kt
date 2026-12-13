package dev.argus.companion

import dev.argus.companion.WidgetCore.State
import org.json.JSONArray
import org.json.JSONObject
import org.junit.Assert.assertEquals
import org.junit.Test
import java.time.ZoneId
import java.time.ZonedDateTime

class WidgetCoreTest {
    private val zone = ZoneId.of("Asia/Colombo")
    private val now = ZonedDateTime.of(2026, 12, 13, 18, 42, 0, 0, zone).toInstant().toEpochMilli()
    private fun at(day: Int, h: Int, m: Int) = ZonedDateTime.of(2026, 12, day, h, m, 0, 0, zone).toEpochSecond().toDouble()
    private fun power(online: Boolean, seen: Double = at(13, 16, 10), check: String = "null") =
        JSONObject("""{"pc_online": $online, "pc": {"last_seen": $seen}, "wake_check": $check}""")
    private val none = JSONArray()
    private val one = JSONArray("""[{"title": "Send the invoice?"}]""")
    private fun look(p: JSONObject?, a: JSONArray = none, pressed: Long = 0) = WidgetCore.look(p, a, pressed, now, zone)

    @Test fun offSaysSinceWhen() {
        assertEquals(WidgetCore.Look(State.OFF, "Since 16:10"), look(power(false)))
        assertEquals("yesterday 23:05", WidgetCore.since(power(false, at(12, 23, 5)), now, zone))
        assertEquals("Wednesday", WidgetCore.since(power(false, at(9, 8, 0)), now, zone))
        assertEquals("1 Dec", WidgetCore.since(power(false, at(1, 8, 0)), now, zone))
        assertEquals("", WidgetCore.since(JSONObject("""{"pc": null}"""), now, zone))
        assertEquals("Argus is fine", look(JSONObject("""{"pc_online": false, "pc": null, "wake_check": null}""")).sub)
    }

    @Test fun onOrSomethingNeedsYou() {
        assertEquals(State.ON, look(power(true)).state)
        assertEquals(WidgetCore.Look(State.NEEDS_YOU, "Send the invoice?", 1), look(power(true), one))
        assertEquals("Open Argus to see it", look(power(true), JSONArray("""[{"title": null}]""")).sub)
    }

    @Test fun offKeepsTheWakeButtonEvenWhenSomethingWaits() {
        val l = look(power(false), one)
        assertEquals(State.OFF, l.state)
        assertEquals(1, l.needs)
    }

    @Test fun wakingFromAnywhereThenOnOrNoAnswer() {
        val sent = now / 1000.0 - 12
        val waiting = """{"at": $sent, "result": "waiting"}"""
        assertEquals(State.WAKING, look(power(false, check = waiting)).state)
        assertEquals(now - 12_000, look(power(false, check = waiting)).wakeAtMs)
        assertEquals(State.ON, look(power(true, check = waiting)).state)
        assertEquals("It didn't wake", look(power(false, check = """{"at": ${sent - 160}, "result": "no_answer"}""")).sub)
        assertEquals("Since 16:10", look(power(false, check = """{"at": ${sent - 7200}, "result": "no_answer"}""")).sub)
        assertEquals(State.OFF, look(power(false, check = """{"at": ${sent - 600}, "result": "waiting"}""")).state)
    }

    @Test fun aPressShowsAtOnceButNotForever() {
        assertEquals(State.WAKING, look(power(false), pressed = now - 1_000).state)
        assertEquals(State.OFF, look(power(false), pressed = now - 11_000).state)
        assertEquals(State.OFF, look(power(false), pressed = 0).state)
    }

    @Test fun outOfReachIsItsOwnState() = assertEquals(State.AWAY, look(null).state)

    @Test fun restsWhileTheScreenIsOff() {
        assertEquals(20, WidgetCore.nextPollS(State.ON, true))
        assertEquals(900, WidgetCore.nextPollS(State.ON, false))
        assertEquals(2, WidgetCore.nextPollS(State.WAKING, false))
    }

    @Test fun onlyThePcWhenMadeSmall() {
        assertEquals(true, WidgetCore.small(170, 200))
        assertEquals(true, WidgetCore.small(360, 110))
        assertEquals(false, WidgetCore.small(280, 200))
        assertEquals(false, WidgetCore.small(0, 0))
    }

    @Test fun theInboxShowsWhatToAnswer() {
        val waiting = org.json.JSONArray("""[{"id": "a1", "title": "Keep it?", "summary": "Two  lines"}, {"id": "a2", "title": "x"}]""")
        val on = org.json.JSONObject("""{"pc_online": true}""")
        assertEquals(WidgetCore.Ask("a1", "Keep it?", "Two lines"), WidgetCore.look(on, waiting, 0, 1_000_000).ask)
        assertEquals(null, WidgetCore.look(null, waiting, 0, 1_000_000).ask)  // out of reach: nothing to press
    }

    @Test fun shortcutsComeFromTheIsland() {
        val cuts = WidgetCore.cuts("""{"shortcuts": [{"label": "Lock", "action": "power:lock"}, {"label": "", "action": "x"},
            {"label": "Work", "action": "routine:work mode"}, {"label": "Wake", "action": "power:wake"},
            {"label": "Site", "action": "url:https://a.b"}, {"label": "Fifth", "action": "show:map"}]}""")
        assertEquals(listOf("Lock", "Work", "Wake", "Site"), cuts.map { it.label })
        assertEquals(listOf(true, false, false, false), cuts.map { it.sure })
        assertEquals(emptyList<WidgetCore.Cut>(), WidgetCore.cuts("not json"))
    }

    @Test fun hintUsesTheLastWake() {
        assertEquals("Last time it took 24 seconds", WidgetCore.hint(24))
        assertEquals("This can take a minute", WidgetCore.hint(0))
    }
}
