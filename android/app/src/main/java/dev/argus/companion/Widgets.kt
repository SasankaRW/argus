package dev.argus.companion

import android.app.PendingIntent
import android.appwidget.AppWidgetManager
import android.appwidget.AppWidgetProvider
import android.content.BroadcastReceiver
import android.content.ComponentName
import android.content.Context
import android.content.Intent
import android.net.Uri
import android.os.Bundle
import android.os.Handler
import android.os.Looper
import android.os.SystemClock
import android.util.Log
import android.view.View
import android.widget.RemoteViews
import dev.argus.companion.WidgetCore.State
import org.json.JSONArray
import org.json.JSONObject
import kotlin.concurrent.thread

/** The home screen widget: the PC, Wake, Ari and the inbox. Made small, it is one button: the PC. */
class ArgusWidget : AppWidgetProvider() {
    /** Placed or the phone restarted: draw what we know, then ask Argus. */
    override fun onUpdate(ctx: Context, mgr: AppWidgetManager, ids: IntArray) {
        Widgets.redraw(ctx)
        runCatching { WorkerService.start(ctx) }  // its widget loop keeps them fresh
        WorkerService.refreshWidgets()
    }

    override fun onAppWidgetOptionsChanged(ctx: Context, mgr: AppWidgetManager, id: Int, options: Bundle) = Widgets.redraw(ctx)
}

/** Every press on the widget that isn't "open this page". */
class WidgetTap : BroadcastReceiver() {
    override fun onReceive(ctx: Context, intent: Intent) {
        val what = intent.action ?: return
        val id = intent.getStringExtra("id").orEmpty()
        if (Widgets.turn(ctx, what) || (what != Widgets.WAKE && !Widgets.sure(ctx, what, id))) return
        val pending = goAsync()
        if (what == Widgets.WAKE)
            Widgets.draw(ctx, WidgetCore.Look(State.WAKING, "", Widgets.last?.needs ?: 0, System.currentTimeMillis()))
        thread(name = "argus-widget-tap", isDaemon = true) {
            try {
                when (what) {
                    Widgets.WAKE -> {
                        val why = PcWake.send(ctx)
                        if (why == null) Widgets.refresh(ctx)
                        else Widgets.draw(ctx, WidgetCore.Look(State.AWAY, why.substringAfter(". ", why)))
                    }
                    Widgets.APPROVE, Widgets.SKIP -> Widgets.answer(ctx, id, what == Widgets.APPROVE)
                    else -> Widgets.run(ctx, what, id)
                }
                WorkerService.refreshWidgets()
            } catch (e: Exception) {
                Log.w("argus-widget", "tap", e)
            } finally {
                pending.finish()
            }
        }
    }
}

/**
 * Draws the widget. The PC's state picks the colours, the words and the picture; the page (the PC, the inbox, your
 * shortcuts) is what you turned to. Both are ViewFlippers, so the launcher itself slides between them, and each picture
 * is an animated drawing (tools/widget_scenes.py). A flip replays its animation, so only what changed is set.
 */
object Widgets {
    const val WAKE = "wake"
    const val APPROVE = "approve"
    const val SKIP = "skip"
    private const val CUT = "cut"  // cut0..cut3
    private const val TURN = "turn"  // turn0..turn2
    private const val PC = 0
    private const val ASK = 1
    private const val CUTS = 2
    private const val SURE_MS = 6_000L  // how long "Tap again" waits
    private const val SAID_MS = 2_500L
    private const val TURNED_MS = 60_000L  // back to the PC when you leave it on another page

    @Volatile var last: WidgetCore.Look? = null
        private set

    /** What you did on it: the page, the button waiting for its second tap, and what one says for a moment. */
    private data class Ui(val page: Int = PC, val at: Long = 0, val sure: String = "", val said: String = "", val on: String = "")

    @Volatile private var ui = Ui()
    private var drawn: Ui? = null
    private var cuts: List<WidgetCore.Cut> = emptyList()
    private var cutsAt = 0L
    private val lock = Any()
    private val main = Handler(Looper.getMainLooper())
    private val subs = intArrayOf(R.id.sub_off, 0, R.id.sub_on, R.id.sub_need, R.id.sub_away)
    private val cutIds = listOf(
        Triple(R.id.cut_0, R.id.cut_icon_0, R.id.cut_text_0), Triple(R.id.cut_1, R.id.cut_icon_1, R.id.cut_text_1),
        Triple(R.id.cut_2, R.id.cut_icon_2, R.id.cut_text_2), Triple(R.id.cut_3, R.id.cut_icon_3, R.id.cut_text_3))

    fun placed(ctx: Context): Boolean = ids(ctx).isNotEmpty()

    private fun ids(ctx: Context): IntArray =
        AppWidgetManager.getInstance(ctx).getAppWidgetIds(ComponentName(ctx, ArgusWidget::class.java))

    /** Ask Argus and draw the answer. Blocking. */
    fun refresh(ctx: Context): WidgetCore.Look {
        val prefs = Prefs(ctx)
        val api = Api(prefs.url, prefs.token)
        val power = PcWake.power(ctx)
        val waiting = if (power == null) null else runCatching {
            api.call("GET", "/approvals?state=pending&limit=20").takeIf { it.status < 300 }?.let { JSONArray(it.body) }
        }.getOrNull()
        if (power != null && System.currentTimeMillis() - cutsAt > 5 * 60_000L) runCatching {
            api.call("GET", "/island").takeIf { it.status < 300 }?.let {
                prefs.island = it.body
                cutsAt = System.currentTimeMillis()
            }
        }
        val look = WidgetCore.look(power, waiting, prefs.wakePressedAt, System.currentTimeMillis())
        draw(ctx, look)
        return look
    }

    fun redraw(ctx: Context) = draw(ctx, last ?: WidgetCore.Look(State.AWAY, "Connecting"), all = true)

    // ---- presses

    private fun change(ctx: Context, next: Ui) {
        synchronized(lock) { ui = next }
        val look = last
        if (look != null) draw(ctx, look) else redraw(ctx)
    }

    /** Go to another page. False when [what] isn't that. */
    fun turn(ctx: Context, what: String): Boolean {
        if (!what.startsWith(TURN)) return false
        change(ctx, Ui(what.removePrefix(TURN).toIntOrNull() ?: PC, System.currentTimeMillis()))
        return true
    }

    /** True when this press counts: at once, or on the second tap for what can't be taken back. */
    fun sure(ctx: Context, what: String, id: String): Boolean {
        val key = "$what:$id"
        val twice = what == APPROVE || WidgetCore.Cut("", id).sure
        val now = System.currentTimeMillis()
        if (!twice || (ui.sure == key && now - ui.at < SURE_MS)) return true
        change(ctx, Ui(if (what.startsWith(CUT)) CUTS else ASK, now, sure = key))
        later(ctx, SURE_MS)
        return false
    }

    /** Let "Tap again" or a short message go, unless something else was pressed since. */
    private fun later(ctx: Context, ms: Long) {
        val mine = ui
        val app = ctx.applicationContext
        main.postDelayed({ if (ui == mine) change(app, Ui(mine.page, mine.at)) }, ms)
    }

    private fun say(ctx: Context, page: Int, on: String, words: String) {
        change(ctx, Ui(page, System.currentTimeMillis(), said = words, on = on))
        later(ctx, SAID_MS)
    }

    /** Answer an approval. Blocking. */
    fun answer(ctx: Context, id: String, yes: Boolean) {
        if (id.isEmpty()) return
        change(ctx, Ui(ASK, System.currentTimeMillis(), said = "Sending", on = APPROVE))
        val prefs = Prefs(ctx)
        val status = runCatching {
            Api(prefs.url, prefs.token).post("/approvals/${Uri.encode(id)}/decide",
                JSONObject().put("answer", if (yes) "approve" else "reject").put("by", "phone")).status
        }.getOrDefault(0)
        if (status !in 200..299) return say(ctx, ASK, APPROVE, if (status == 0) "No connection" else "Didn't work")
        synchronized(lock) { ui = Ui(ASK, System.currentTimeMillis()) }
        if (refresh(ctx).ask == null) change(ctx, Ui())
    }

    /** Run a shortcut. Blocking. */
    fun run(ctx: Context, what: String, action: String) {
        val prefs = Prefs(ctx)
        change(ctx, Ui(CUTS, System.currentTimeMillis(), said = "Sending", on = what))
        val status = runCatching {
            Api(prefs.url, prefs.token).post("/island/run", JSONObject().put("action", action)).status
        }.getOrDefault(0)
        say(ctx, CUTS, what, when (status) { in 200..299 -> "On it"; 0 -> "No connection"; else -> "Didn't work" })
    }

    // ---- drawing

    fun draw(ctx: Context, look: WidgetCore.Look, all: Boolean = false): Unit = synchronized(lock) {
        val old = last
        val was = drawn
        val saved = WidgetCore.cuts(Prefs(ctx).island)
        val newCuts = saved != cuts
        cuts = saved
        if (ui.page != PC && System.currentTimeMillis() - ui.at > TURNED_MS) ui = Ui()
        if (look.state == State.WAKING || look.state == State.AWAY) ui = Ui()
        if (old == look && was == ui && !all && !newCuts) return
        last = look
        drawn = ui
        val whole = all || old == null || was == null
        val state = whole || old?.state != look.state
        val page = whole || was?.page != ui.page
        val mgr = AppWidgetManager.getInstance(ctx)
        for (id in ids(ctx)) {
            val size = mgr.getAppWidgetOptions(id)  // upright, a widget is its least width by its greatest height
            val small = WidgetCore.small(size.getInt(AppWidgetManager.OPTION_APPWIDGET_MIN_WIDTH),
                size.getInt(AppWidgetManager.OPTION_APPWIDGET_MAX_HEIGHT))
            val v = RemoteViews(ctx.packageName, if (small) R.layout.widget_pc else R.layout.widget_wide)
            if (small) small(ctx, v, look, state) else wide(ctx, v, look, state, page)
            if (whole) mgr.updateAppWidget(id, v) else mgr.partiallyUpdateAppWidget(id, v)
        }
    }

    private fun wide(ctx: Context, v: RemoteViews, look: WidgetCore.Look, state: Boolean, page: Boolean) {
        val s = look.state
        subs[s.ordinal].takeIf { it != 0 }?.let { v.setTextViewText(it, look.sub) }
        v.setTextViewText(R.id.needs, if (look.needs > 9) "9+" else look.needs.toString())
        v.setViewVisibility(R.id.needs, if (look.needs > 0) View.VISIBLE else View.GONE)
        ask(ctx, v, look.ask)
        cuts(ctx, v)
        if (page) v.setDisplayedChild(R.id.page, ui.page)
        if (state) for (id in intArrayOf(R.id.bg, R.id.scene, R.id.say)) v.setDisplayedChild(id, s.ordinal)
        if (state || page) {
            v.setDisplayedChild(R.id.main_button, if (ui.page == PC) s.ordinal else State.entries.size + s.ordinal)
            v.setOnClickPendingIntent(R.id.main_button, when {
                ui.page != PC -> tap(ctx, TURN + PC)
                s == State.OFF -> tap(ctx, WAKE)
                s == State.ON || s == State.NEEDS_YOU -> tap(ctx, TURN + CUTS)
                else -> open(ctx, 1, HOME)
            })
            v.setOnClickPendingIntent(R.id.inbox, when {
                ui.page == ASK -> tap(ctx, TURN + PC)
                s == State.AWAY || s == State.WAKING -> open(ctx, 2, INBOX)
                else -> tap(ctx, TURN + ASK)
            })
        }
        if (state && s == State.WAKING) v.setChronometer(R.id.sub_wake,
            SystemClock.elapsedRealtime() - (System.currentTimeMillis() - look.wakeAtMs).coerceAtLeast(0), "Started %s ago", true)
        v.setOnClickPendingIntent(R.id.hero, open(ctx, 1, HOME))
        v.setOnClickPendingIntent(R.id.ari, open(ctx, 3, ARI))
        v.setOnClickPendingIntent(R.id.look, open(ctx, 2, INBOX))
    }

    private fun ask(ctx: Context, v: RemoteViews, a: WidgetCore.Ask?) {
        v.setTextViewText(R.id.ask_title, a?.title ?: "Nothing needs you")
        v.setTextViewText(R.id.ask_text, a?.text ?: "Argus will tell you when something does")
        v.setViewVisibility(R.id.ask_text, if (a?.text == "") View.GONE else View.VISIBLE)
        v.setViewVisibility(R.id.ask_buttons, if (a == null) View.GONE else View.VISIBLE)
        if (a == null) return
        v.setTextViewText(R.id.approve_text, when {
            ui.on == APPROVE -> ui.said
            ui.sure == "$APPROVE:${a.id}" -> "Tap again"
            else -> "Approve"
        })
        v.setOnClickPendingIntent(R.id.approve, tap(ctx, APPROVE, a.id))  // the one on screen, not whatever is first by then
        v.setOnClickPendingIntent(R.id.skip, tap(ctx, SKIP, a.id))
    }

    private fun cuts(ctx: Context, v: RemoteViews) {
        v.setViewVisibility(R.id.cuts_none, if (cuts.isEmpty()) View.VISIBLE else View.GONE)
        v.setViewVisibility(R.id.cuts_0, if (cuts.isEmpty()) View.GONE else View.VISIBLE)
        v.setViewVisibility(R.id.cuts_1, if (cuts.size < 3) View.GONE else View.VISIBLE)
        cutIds.forEachIndexed { i, (box, icon, text) ->
            val c = cuts.getOrNull(i)
            v.setViewVisibility(box, if (c == null) View.INVISIBLE else View.VISIBLE)
            if (c == null) return@forEachIndexed
            val me = CUT + i
            val again = ui.sure == "$me:${c.action}"
            v.setTextViewText(text, if (ui.on == me) ui.said else if (again) "Tap again" else c.label)
            v.setInt(box, "setBackgroundResource", if (ui.on == me || again) R.drawable.widget_cut_go else R.drawable.widget_cut)
            v.setImageViewResource(icon, when (c.action.substringBefore(':')) {
                "power", "laptop" -> R.drawable.widget_ic_switch
                "show", "url" -> R.drawable.widget_ic_page
                "phone" -> R.drawable.widget_ic_bell
                else -> R.drawable.widget_ic_play
            })
            v.setOnClickPendingIntent(box, when {
                c.action.startsWith("show:") -> open(ctx, 10 + i, "/helios/?app=1#" + c.action.substring(5))
                c.action.startsWith("url:") -> PendingIntent.getActivity(ctx, 20 + i,
                    Intent(Intent.ACTION_VIEW, Uri.parse(c.action.substring(4))).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK), FLAGS)
                else -> tap(ctx, me, c.action)
            })
        }
    }

    private fun small(ctx: Context, v: RemoteViews, look: WidgetCore.Look, flip: Boolean) {
        if (!flip) return
        val s = look.state
        v.setDisplayedChild(R.id.bg, s.ordinal)
        v.setDisplayedChild(R.id.scene, s.ordinal)
        v.setTextViewText(R.id.label, when (s) {
            State.OFF -> "Wake PC"
            State.WAKING -> "Waking"
            State.AWAY -> "No connection"
            State.NEEDS_YOU -> "Needs you"
            State.ON -> "PC is on"
        })
        v.setOnClickPendingIntent(R.id.root, when (s) {
            State.OFF -> tap(ctx, WAKE)
            State.NEEDS_YOU -> open(ctx, 2, INBOX)
            else -> open(ctx, 1, HOME)
        })
    }

    private const val HOME = "/helios/?app=1"
    private const val INBOX = "/helios/?app=1#inbox"
    private const val ARI = "/helios/?app=1&mic=1#ari"
    private const val FLAGS = PendingIntent.FLAG_IMMUTABLE or PendingIntent.FLAG_UPDATE_CURRENT

    private fun tap(ctx: Context, what: String, id: String = "") =
        PendingIntent.getBroadcast(ctx, 0, Intent(ctx, WidgetTap::class.java).setAction(what).putExtra("id", id), FLAGS)

    private fun open(ctx: Context, code: Int, path: String) = PendingIntent.getActivity(ctx, code,
        Intent(ctx, MainActivity::class.java).setAction("dev.argus.companion.OPEN").setData(Uri.parse("argus-widget:$code"))
            .putExtra("path", path).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK or Intent.FLAG_ACTIVITY_CLEAR_TOP), FLAGS)
}
