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
import android.os.SystemClock
import android.view.View
import android.widget.RemoteViews
import dev.argus.companion.WidgetCore.State
import org.json.JSONArray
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

/** The Wake button. */
class WidgetTap : BroadcastReceiver() {
    override fun onReceive(ctx: Context, intent: Intent) {
        val pending = goAsync()
        Widgets.draw(ctx, WidgetCore.Look(State.WAKING, "", Widgets.last?.needs ?: 0, System.currentTimeMillis()))
        thread(name = "argus-widget-wake", isDaemon = true) {
            try {
                val why = PcWake.send(ctx)
                if (why == null) Widgets.refresh(ctx)
                else Widgets.draw(ctx, WidgetCore.Look(State.AWAY, why.substringAfter(". ", why)))
                WorkerService.refreshWidgets()
            } finally {
                pending.finish()
            }
        }
    }
}

/**
 * Draws the widgets. Each state is a page of a ViewFlipper, so the launcher itself slides from one to the next, and each
 * page's picture is an animated drawing (tools/widget_scenes.py). A flip replays the animation, so a page is only set
 * when the state changed; otherwise just the words are updated.
 */
object Widgets {
    @Volatile var last: WidgetCore.Look? = null
        private set
    private val lock = Any()
    private val subs = intArrayOf(R.id.sub_off, 0, R.id.sub_on, R.id.sub_need, R.id.sub_away)

    fun placed(ctx: Context): Boolean = ids(ctx).isNotEmpty()

    private fun ids(ctx: Context): IntArray =
        AppWidgetManager.getInstance(ctx).getAppWidgetIds(ComponentName(ctx, ArgusWidget::class.java))

    /** Ask Argus and draw the answer. Blocking. */
    fun refresh(ctx: Context): WidgetCore.Look {
        val prefs = Prefs(ctx)
        val power = PcWake.power(ctx)
        val waiting = if (power == null) null else runCatching {
            Api(prefs.url, prefs.token).call("GET", "/approvals?state=pending&limit=20").takeIf { it.status < 300 }
                ?.let { JSONArray(it.body) }
        }.getOrNull()
        val look = WidgetCore.look(power, waiting, prefs.wakePressedAt, System.currentTimeMillis())
        draw(ctx, look)
        return look
    }

    fun redraw(ctx: Context) = draw(ctx, last ?: WidgetCore.Look(State.AWAY, "Connecting"), all = true)

    fun draw(ctx: Context, look: WidgetCore.Look, all: Boolean = false): Unit = synchronized(lock) {
        val old = last
        if (old == look && !all) return
        last = look
        val flip = all || old?.state != look.state
        val mgr = AppWidgetManager.getInstance(ctx)
        for (id in ids(ctx)) {
            val size = mgr.getAppWidgetOptions(id)  // upright, a widget is its least width by its greatest height
            val small = WidgetCore.small(size.getInt(AppWidgetManager.OPTION_APPWIDGET_MIN_WIDTH),
                size.getInt(AppWidgetManager.OPTION_APPWIDGET_MAX_HEIGHT))
            val v = RemoteViews(ctx.packageName, if (small) R.layout.widget_pc else R.layout.widget_wide)
            if (small) small(ctx, v, look, flip) else wide(ctx, v, look, flip)
            if (flip) mgr.updateAppWidget(id, v) else mgr.partiallyUpdateAppWidget(id, v)
        }
    }

    private fun wide(ctx: Context, v: RemoteViews, look: WidgetCore.Look, flip: Boolean) {
        val s = look.state
        subs[s.ordinal].takeIf { it != 0 }?.let { v.setTextViewText(it, look.sub) }
        v.setTextViewText(R.id.needs, if (look.needs > 9) "9+" else look.needs.toString())
        v.setViewVisibility(R.id.needs, if (look.needs > 0) View.VISIBLE else View.GONE)
        if (!flip) return
        for (id in intArrayOf(R.id.bg, R.id.scene, R.id.say, R.id.main_button)) v.setDisplayedChild(id, s.ordinal)
        if (s == State.WAKING) v.setChronometer(R.id.sub_wake,
            SystemClock.elapsedRealtime() - (System.currentTimeMillis() - look.wakeAtMs).coerceAtLeast(0), "Started %s ago", true)
        v.setOnClickPendingIntent(R.id.root, open(ctx, 1, HOME))
        v.setOnClickPendingIntent(R.id.main_button, when (s) {
            State.OFF -> wake(ctx)
            State.NEEDS_YOU -> open(ctx, 2, INBOX)
            else -> open(ctx, 1, HOME)
        })
        v.setOnClickPendingIntent(R.id.ari, open(ctx, 3, ARI))
        v.setOnClickPendingIntent(R.id.inbox, open(ctx, 2, INBOX))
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
            State.OFF -> wake(ctx)
            State.NEEDS_YOU -> open(ctx, 2, INBOX)
            else -> open(ctx, 1, HOME)
        })
    }

    private const val HOME = "/helios/?app=1"
    private const val INBOX = "/helios/?app=1#inbox"
    private const val ARI = "/helios/?app=1&mic=1#ari"
    private const val FLAGS = PendingIntent.FLAG_IMMUTABLE or PendingIntent.FLAG_UPDATE_CURRENT

    private fun wake(ctx: Context) = PendingIntent.getBroadcast(ctx, 0, Intent(ctx, WidgetTap::class.java), FLAGS)

    private fun open(ctx: Context, code: Int, path: String) = PendingIntent.getActivity(ctx, code,
        Intent(ctx, MainActivity::class.java).setAction("dev.argus.companion.OPEN").setData(Uri.parse("argus-widget:$code"))
            .putExtra("path", path).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK or Intent.FLAG_ACTIVITY_CLEAR_TOP), FLAGS)
}
