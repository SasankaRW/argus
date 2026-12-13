package dev.argus.companion

import android.annotation.SuppressLint
import android.app.KeyguardManager
import android.app.NotificationManager
import android.content.Context
import android.content.res.Configuration
import android.graphics.Color
import android.graphics.PixelFormat
import android.os.Build
import android.os.Handler
import android.os.Looper
import android.os.PowerManager
import android.provider.Settings
import android.util.Log
import android.view.HapticFeedbackConstants
import android.view.KeyEvent
import android.view.ViewGroup.LayoutParams.MATCH_PARENT
import android.view.WindowInsets
import android.view.WindowManager
import android.webkit.JavascriptInterface
import android.webkit.WebView
import android.widget.FrameLayout
import org.json.JSONObject
import kotlin.concurrent.thread

/**
 * The "You're home" card: an animated page (assets/card) in a window over whatever is on the screen, with a slider that
 * wakes the PC and follows it until it is on. It needs "display over other apps" and an unlocked phone held upright.
 * Until then the same message is an ordinary notification, and the card waits for the unlock (the phone usually joins
 * the Wi-Fi in a pocket).
 */
object ArriveCard {
    private const val TAG = "argus-card"
    private const val WAIT_MS = 30 * 60_000L
    private const val LOAD_MS = 8_000L
    private val main = Handler(Looper.getMainLooper())
    private var view: FrameLayout? = null  // main thread only
    @Volatile private var waitNid = 0
    @Volatile private var waitUntil = 0L

    /** A message that asks for the card came in, already shown as notification [nid]: the card takes over when it can. */
    fun offer(ctx: Context, nid: Int, atMs: Long) {
        if (!Settings.canDrawOverlays(ctx) || System.currentTimeMillis() - atMs > WAIT_MS) return
        waitNid = nid
        waitUntil = atMs + WAIT_MS
        tryNow(ctx)
    }

    /** Also called when the phone is unlocked. */
    fun tryNow(ctx: Context) {
        val nid = waitNid
        if (nid == 0 || !canShow(ctx)) return
        waitNid = 0
        if (System.currentTimeMillis() > waitUntil) return
        val nm = ctx.getSystemService(NotificationManager::class.java)
        if (nm.activeNotifications.none { it.id == nid }) return  // answered or swiped away already
        thread(name = "argus-card", isDaemon = true) {
            val power = PcWake.power(ctx) ?: return@thread  // no Argus: the notification stays
            if (power.optBoolean("pc_online")) nm.cancel(nid)  // someone turned it on meanwhile
            else show(ctx, power, demo = false) { nm.cancel(nid) }
        }
    }

    /** The setup page's "Show the card": plays it through without waking anything. */
    fun demo(ctx: Context) = show(ctx, JSONObject(), demo = true) {}

    private fun canShow(ctx: Context): Boolean =
        Settings.canDrawOverlays(ctx) &&
            ctx.getSystemService(PowerManager::class.java).isInteractive &&
            !ctx.getSystemService(KeyguardManager::class.java).isKeyguardLocked &&
            ctx.resources.configuration.orientation != Configuration.ORIENTATION_LANDSCAPE

    @SuppressLint("SetJavaScriptEnabled")
    private fun show(ctx0: Context, power: JSONObject, demo: Boolean, shown: () -> Unit) = main.post {
        val ctx = ctx0.applicationContext
        if (view != null || !Settings.canDrawOverlays(ctx)) return@post
        val wm = ctx.getSystemService(WindowManager::class.java)
        try {
            val web = WebView(ctx)
            val box = object : FrameLayout(ctx) {
                override fun dispatchKeyEvent(e: KeyEvent): Boolean {
                    if (e.keyCode != KeyEvent.KEYCODE_BACK) return super.dispatchKeyEvent(e)
                    if (e.action == KeyEvent.ACTION_UP) js(web, "card.close()")
                    return true
                }
            }
            web.setBackgroundColor(Color.TRANSPARENT)
            web.settings.javaScriptEnabled = true
            web.settings.useWideViewPort = true  // the page is drawn 360 wide and scaled to the screen
            web.settings.blockNetworkLoads = true  // only the app's own page
            web.settings.textZoom = 100
            web.addJavascriptInterface(Bridge(ctx, web, box, power, demo, shown), "ArgusCard")
            box.addView(web, FrameLayout.LayoutParams(MATCH_PARENT, MATCH_PARENT))
            val lp = WindowManager.LayoutParams(MATCH_PARENT, MATCH_PARENT,
                WindowManager.LayoutParams.TYPE_APPLICATION_OVERLAY,
                WindowManager.LayoutParams.FLAG_LAYOUT_IN_SCREEN or WindowManager.LayoutParams.FLAG_LAYOUT_NO_LIMITS or
                    WindowManager.LayoutParams.FLAG_HARDWARE_ACCELERATED, PixelFormat.TRANSLUCENT)
            if (Build.VERSION.SDK_INT >= 28) lp.layoutInDisplayCutoutMode =
                WindowManager.LayoutParams.LAYOUT_IN_DISPLAY_CUTOUT_MODE_SHORT_EDGES
            wm.addView(box, lp)
            view = box
            box.tag = false  // true once the page is up
            web.loadUrl("file:///android_asset/card/index.html")
            // an invisible window must never sit on the screen: gone if the page didn't come up
            main.postDelayed({ if (box.tag == false) remove(ctx, box, web) }, LOAD_MS)
        } catch (e: Exception) {
            Log.w(TAG, "can't show the card", e)  // the notification is still there
        }
    }

    private fun remove(ctx: Context, box: FrameLayout, web: WebView) {
        if (view !== box) return
        view = null
        runCatching { ctx.getSystemService(WindowManager::class.java).removeView(box) }
        box.removeAllViews()
        web.destroy()
    }

    private fun js(web: WebView, code: String) = main.post { runCatching { web.evaluateJavascript(code, null) } }

    /** What the page can ask for. Its calls come on WebView's own thread. */
    private class Bridge(private val ctx: Context, private val web: WebView, private val box: FrameLayout,
                         private val power: JSONObject, private val demo: Boolean,
                         private val shown: () -> Unit) {
        private val here get() = view === box

        @JavascriptInterface
        fun ready() {
            main.post {
                box.tag = true
                shown()  // only now does the notification go
                val since = WidgetCore.since(power, System.currentTimeMillis())
                val o = JSONObject().put("nav", navCss())
                    .put("off", if (since.isEmpty()) "Your PC is off" else "Your PC is off, since $since")
                    .put("hint", if (demo) "Just showing, nothing is woken" else WidgetCore.hint(Prefs(ctx).lastWakeS))
                js(web, "card.show($o)")
            }
        }

        @JavascriptInterface
        fun tick() {
            main.post {
                web.performHapticFeedback(if (Build.VERSION.SDK_INT >= 30) HapticFeedbackConstants.CONFIRM
                    else HapticFeedbackConstants.LONG_PRESS)
            }
        }

        @JavascriptInterface
        fun closed() {
            main.post { remove(ctx, box, web) }
        }

        @JavascriptInterface
        fun wake() {
            thread(name = "argus-card-wake", isDaemon = true) {
                if (demo) { Thread.sleep(5_000); js(web, "card.on(5)"); return@thread }
                PcWake.send(ctx)?.let { why -> js(web, "card.fail(${JSONObject.quote(why)})"); return@thread }
                WorkerService.refreshWidgets()
                val t0 = System.currentTimeMillis()
                while (System.currentTimeMillis() - t0 < WidgetCore.ANSWER_MS) {
                    Thread.sleep(2_000)
                    if (PcWake.power(ctx)?.optBoolean("pc_online") != true) continue
                    val s = ((System.currentTimeMillis() - t0) / 1000).toInt()
                    Prefs(ctx).lastWakeS = s
                    js(web, "card.on($s)")  // closed meanwhile: there is no page left to hear it
                    WorkerService.refreshWidgets()
                    return@thread
                }
                if (here) js(web, "card.fail(\"Check that the PC has power\")")
            }
        }

        /** The navigation bar's height in the page's own pixels (the page is 360 wide). */
        private fun navCss(): Int {
            val i = box.rootWindowInsets ?: return 0
            @Suppress("DEPRECATION")
            val px = if (Build.VERSION.SDK_INT >= 30) i.getInsets(WindowInsets.Type.navigationBars()).bottom
                else i.systemWindowInsetBottom
            return if (box.width > 0) px * 360 / box.width else 0
        }
    }
}
