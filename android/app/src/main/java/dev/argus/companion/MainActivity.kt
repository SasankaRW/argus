package dev.argus.companion

import dev.argus.companion.send.ClipHub
import dev.argus.companion.send.ClipRules
import dev.argus.companion.send.PhoneMine
import dev.argus.companion.send.SendHub
import android.Manifest
import android.annotation.SuppressLint
import android.app.Activity
import android.app.NotificationManager
import android.content.ClipboardManager
import android.content.Intent
import android.content.pm.ActivityInfo
import android.content.pm.PackageManager
import android.graphics.Color
import android.graphics.Typeface
import android.graphics.drawable.GradientDrawable
import android.net.Uri
import android.os.Build
import android.os.Bundle
import android.os.PowerManager
import android.provider.Settings
import android.text.InputType
import android.view.Gravity
import android.view.View
import android.view.ViewGroup
import android.view.WindowInsets
import android.view.ViewGroup.LayoutParams.MATCH_PARENT
import android.view.ViewGroup.LayoutParams.WRAP_CONTENT
import android.webkit.JavascriptInterface
import android.webkit.PermissionRequest
import android.webkit.WebChromeClient
import android.webkit.WebResourceError
import android.webkit.WebResourceRequest
import android.webkit.WebResourceResponse
import android.webkit.WebSettings
import android.webkit.WebView
import android.webkit.WebViewClient
import android.widget.Button
import android.widget.EditText
import android.widget.FrameLayout
import android.widget.LinearLayout
import android.widget.ScrollView
import android.widget.TextView
import org.json.JSONObject
import kotlin.concurrent.thread

/**
 * Helios (the same web UI as on the PC) full screen, plus a small setup page: where Argus is, the token, and the
 * phone permissions Ari's phone tools need. The setup page opens on first start and from the app's long-press menu.
 */
class MainActivity : Activity() {

    private var web: WebView? = null
    private var onSetup = false
    private val bg = Color.parseColor("#07090C")
    private val ink = Color.parseColor("#E4E7EE")
    private val dim = Color.parseColor("#7D8699")

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        WorkerService.channels(this)
        if (Build.VERSION.SDK_INT >= 33 &&
            checkSelfPermission(Manifest.permission.POST_NOTIFICATIONS) != PackageManager.PERMISSION_GRANTED) {
            requestPermissions(arrayOf(Manifest.permission.POST_NOTIFICATIONS), 1)
        }
        route(intent)
    }

    override fun onNewIntent(intent: Intent) {
        super.onNewIntent(intent)
        route(intent)
    }

    private fun route(intent: Intent?) {
        val prefs = Prefs(this)
        if (!prefs.ready || intent?.action == "dev.argus.companion.SETTINGS") setup()
        else helios(intent?.getStringExtra("path"))  // a notification's tap opens its page
    }

    // ------------------------------------------------------------------ Helios

    private var fromCache = false  // Helios is being shown from the saved copy (Argus out of reach)

    @SuppressLint("SetJavaScriptEnabled")
    private fun helios(path: String? = null) {
        onSetup = false
        val prefs = Prefs(this)
        WorkerService.start(this)
        val w = web ?: WebView(this).also { web = it }
        w.setBackgroundColor(bg)
        w.settings.javaScriptEnabled = true
        w.settings.domStorageEnabled = true
        w.settings.mediaPlaybackRequiresUserGesture = false
        w.webViewClient = object : WebViewClient() {
            // Helios stays in the app; any other link opens in the browser
            override fun shouldOverrideUrlLoading(view: WebView, req: WebResourceRequest): Boolean {
                val inside = req.url.toString().startsWith(prefs.url)
                if (!inside) startActivity(Intent(Intent.ACTION_VIEW, req.url))
                return !inside
            }

            // Argus out of reach: show the copy of Helios this phone loaded last (it then shows its offline state, and
            // Transfers still opens this phone's files). Only when there is no copy either, say why nothing loaded.
            override fun onReceivedError(view: WebView, req: WebResourceRequest, err: WebResourceError) {
                if (!req.isForMainFrame) return
                if (!fromCache) {
                    fromCache = true
                    view.settings.cacheMode = WebSettings.LOAD_CACHE_ONLY
                    view.reload()
                } else problem(view, "Can't reach Argus at ${prefs.url}", err.description.toString())
            }

            override fun onPageFinished(view: WebView, url: String?) {
                // the page is up (from the network or the saved copy): its own calls to Argus go to the network again
                if (view.settings.cacheMode != WebSettings.LOAD_DEFAULT) view.settings.cacheMode = WebSettings.LOAD_DEFAULT
                fromCache = false
            }

            override fun onReceivedHttpError(view: WebView, req: WebResourceRequest, resp: WebResourceResponse) {
                if (req.isForMainFrame && resp.statusCode >= 400) {
                    val why = when (resp.statusCode) {
                        401, 403 -> "The worker token was refused (check it in Connection)."
                        404 -> "Argus answered but has no Helios page (the Helios build is missing on that machine)."
                        else -> "Argus answered with error ${resp.statusCode}."
                    }
                    problem(view, "Helios didn't load", why)
                }
            }
        }
        w.webChromeClient = object : WebChromeClient() {
            // Ari's microphone in Helios
            override fun onPermissionRequest(request: PermissionRequest) {
                if (request.origin.toString().startsWith(prefs.url) &&
                    request.resources.contains(PermissionRequest.RESOURCE_AUDIO_CAPTURE)) {
                    if (checkSelfPermission(Manifest.permission.RECORD_AUDIO) == PackageManager.PERMISSION_GRANTED) {
                        request.grant(arrayOf(PermissionRequest.RESOURCE_AUDIO_CAPTURE))
                    } else {
                        requestPermissions(arrayOf(Manifest.permission.RECORD_AUDIO), 2)
                        request.deny()
                    }
                } else {
                    request.deny()
                }
            }
        }
        // Helios's Map holds the phone sideways while it is open (a WebView ignores screen.orientation.lock). Only
        // pages from the Argus address are loaded in this WebView, so only they can call it.
        w.addJavascriptInterface(object {
            @JavascriptInterface
            fun landscape(on: Boolean) {
                runOnUiThread {
                    requestedOrientation = if (on) ActivityInfo.SCREEN_ORIENTATION_SENSOR_LANDSCAPE else ActivityInfo.SCREEN_ORIENTATION_UNSPECIFIED
                }
            }
        }, "ArgusNative")
        // Transfers in Helios: what this phone sent and received, and opening those files here (works offline)
        w.addJavascriptInterface(object {
            @JavascriptInterface fun mine(): String = PhoneMine.json(this@MainActivity)
            @JavascriptInterface fun open(kind: String, offerId: String, n: Int): String = PhoneMine.open(this@MainActivity, kind, offerId, n)
            // the clipboard sync switch of the Send screen
            @JavascriptInterface fun clipSync(): Boolean = Prefs(this@MainActivity).clipSync
            @JavascriptInterface fun setClipSync(on: Boolean) { Prefs(this@MainActivity).clipSync = on }
        }, "ArgusPhone")
        val target = path?.trim()?.takeIf { it.isNotEmpty() }?.let { if (it.startsWith("/")) prefs.url + it else it }
        when {
            target != null && target.startsWith(prefs.url) -> w.loadUrl(target)
            target != null && (target.startsWith("http://") || target.startsWith("https://")) ->
                startActivity(Intent(Intent.ACTION_VIEW, Uri.parse(target)))
            w.url == null -> w.loadUrl("${prefs.url}/helios/?app=1&token=${Uri.encode(prefs.token)}")
        }
        setContentView(framed(w))
    }

    // Android 15+ draws every app edge to edge: keep the page clear of the status bar, the navigation bar, a camera
    // cutout and the keyboard, so nothing at the top (Helios's "phone view" button) ends up under the status bar.
    private fun framed(content: View): FrameLayout {
        (content.parent as? ViewGroup)?.removeView(content)  // the WebView is kept between visits
        return FrameLayout(this).apply {
            setBackgroundColor(bg)
            addView(content, FrameLayout.LayoutParams(MATCH_PARENT, MATCH_PARENT))
            setOnApplyWindowInsetsListener { v, insets ->
                if (Build.VERSION.SDK_INT >= 30) {
                    val b = insets.getInsets(WindowInsets.Type.systemBars() or WindowInsets.Type.displayCutout() or
                        WindowInsets.Type.ime())
                    v.setPadding(b.left, b.top, b.right, b.bottom)
                } else {
                    @Suppress("DEPRECATION")
                    v.setPadding(insets.systemWindowInsetLeft, insets.systemWindowInsetTop,
                        insets.systemWindowInsetRight, insets.systemWindowInsetBottom)
                }
                insets
            }
        }
    }

    private fun problem(view: WebView, title: String, why: String) {
        fun esc(t: String) = t.replace("&", "&amp;").replace("<", "&lt;")
        val page = "<html><body style='background:#0b0f14;color:#e5e7eb;font-family:sans-serif;padding:28px'>" +
            "<h3>${esc(title)}</h3><p style='color:#9ca3af'>${esc(why)}</p>" +
            "<p style='color:#9ca3af'>Check that Tailscale is on, the address is right (the laptop is " +
            "<b>calypso</b> now, not the PC), and Argus is running. Long-press the Argus icon &gt; Connection to change it.</p>" +
            "<p><a href='${Prefs(this).url}/helios/?app=1&token=${Uri.encode(Prefs(this).token)}' style='color:#5eead4'>Try again</a></p></body></html>"
        view.loadDataWithBaseURL(null, page, "text/html", "utf-8", null)
    }

    @Deprecated("Activity.onBackPressed is fine here: no AndroidX")
    override fun onBackPressed() {
        val w = web
        if (w != null && w.parent != null && w.canGoBack()) w.goBack() else super.onBackPressed()
    }

    // ------------------------------------------------------------------ setup

    private fun setup() {
        onSetup = true
        val prefs = Prefs(this)
        val pad = dp(20)
        val col = LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
            setPadding(pad, dp(36), pad, pad)
            setBackgroundColor(bg)
        }
        col.addView(label("Argus", 26f, ink, bold = true))
        col.addView(label("Connect this phone to your Argus. Use its Tailscale address, e.g. http://sas-pc:8600 " +
            "(later the laptop), and the worker token from Argus's .env (ARGUS_WORKER_TOKEN).", 14f, dim))
        val url = field("Argus address", prefs.url, InputType.TYPE_TEXT_VARIATION_URI)
        val token = field("Worker token", prefs.token, InputType.TYPE_TEXT_VARIATION_PASSWORD)
        col.addView(url)
        col.addView(token)
        val status = label("", 13f, dim)
        col.addView(button("Connect", primary = true) {
            prefs.url = url.text.toString()
            prefs.token = token.text.toString()
            if (!prefs.ready) {
                status.text = "The address must start with http:// or https://"
                return@button
            }
            status.text = "Checking…"
            thread {
                val msg = try {
                    val r = Api(prefs.url, prefs.token).call("GET", "/workers")
                    when (r.status) {
                        200 -> null
                        401, 403 -> "Argus answered, but refused the token."
                        else -> "Argus answered HTTP ${r.status}."
                    }
                } catch (e: Exception) {
                    "Can't reach ${prefs.url} (is Tailscale on?)"
                }
                runOnUiThread {
                    if (msg == null) {
                        WorkerService.stop(this)
                        web?.let { it.loadUrl("about:blank"); it.clearHistory() }
                        web = null
                        helios()
                    } else {
                        status.text = msg
                    }
                }
            }
        })
        col.addView(status)
        col.addView(label("Notifications and staying connected", 17f, ink, bold = true, top = dp(28)))
        col.addView(label("Argus collects your notifications itself, so they arrive with this app closed. Android " +
            "must let it keep running in the background.", 13f, dim))
        val notifOk = Build.VERSION.SDK_INT < 33 ||
            checkSelfPermission(Manifest.permission.POST_NOTIFICATIONS) == PackageManager.PERMISSION_GRANTED
        col.addView(button(check(notifOk) + "Show notifications") {
            if (Build.VERSION.SDK_INT >= 33) requestPermissions(arrayOf(Manifest.permission.POST_NOTIFICATIONS), 1)
        })
        val pm = getSystemService(PowerManager::class.java)
        col.addView(button(check(pm.isIgnoringBatteryOptimizations(packageName)) + "Run in the background (no battery limit)") {
            startActivity(Intent(Settings.ACTION_REQUEST_IGNORE_BATTERY_OPTIMIZATIONS, Uri.parse("package:$packageName")))
        })
        col.addView(button("Send me a test notification") {
            thread {
                val ok = try { Api(prefs.url, prefs.token).post("/outbox/test", JSONObject()).status in 200..299 } catch (e: Exception) { false }
                runOnUiThread { status.text = if (ok) "Sent: it should appear within a few seconds." else "Couldn't reach Argus." }
            }
        })
        col.addView(label("Clipboard and links", 17f, ink, bold = true, top = dp(28)))
        col.addView(label("Copies on the PC land on this phone's clipboard; to send one back, use the Send clipboard " +
            "tile in quick settings or share the text to Argus. Links arrive as a notification.", 13f, dim))
        col.addView(button((if (prefs.clipSync) "✓  " else "○  ") + "Sync clipboard and links with the PC") {
            prefs.clipSync = !prefs.clipSync
            setup()
        })
        col.addView(label("Phone control", 17f, ink, bold = true, top = dp(28)))
        col.addView(label("So Ari can do things on this phone. Each opens Android's own setting. The first one lets " +
            "her press Back and Home, lock the screen, read the screen, tap and type, only when you ask her to " +
            "(she asks you first before tapping or typing). If Android greys it out: App info > ⋮ > Allow " +
            "restricted settings, then try again.", 13f, dim))
        col.addView(button(check(ControlService.enabled(this)) + "Phone control (Accessibility > Argus)") {
            startActivity(Intent(Settings.ACTION_ACCESSIBILITY_SETTINGS))
        })
        val nm = getSystemService(NotificationManager::class.java)
        col.addView(button(check(nm.isNotificationPolicyAccessGranted) + "Do Not Disturb control") {
            startActivity(Intent(Settings.ACTION_NOTIFICATION_POLICY_ACCESS_SETTINGS))
        })
        val overlay = Intent(Settings.ACTION_MANAGE_OVERLAY_PERMISSION, Uri.parse("package:$packageName"))
        col.addView(button(check(Settings.canDrawOverlays(this)) + "Display over other apps (the You're home card, opening apps)") {
            startActivity(overlay)
        })
        col.addView(button("Show the You're home card") {  // plays it through; wakes nothing
            if (Settings.canDrawOverlays(this)) ArriveCard.demo(this) else startActivity(overlay)
        })
        col.addView(button(check(checkSelfPermission(Manifest.permission.RECORD_AUDIO) ==
            PackageManager.PERMISSION_GRANTED) + "Microphone (talk to Ari in Helios)") {
            requestPermissions(arrayOf(Manifest.permission.RECORD_AUDIO), 2)
        })
        col.addView(button((if (prefs.worker) "✓  " else "○  ") + "Let Argus use this phone (phone tools)") {
            prefs.worker = !prefs.worker
            WorkerService.stop(this)
            WorkerService.start(this)  // notifications keep coming either way
            setup()
        })
        setContentView(framed(ScrollView(this).apply { setBackgroundColor(bg); addView(col) }))
    }

    override fun onResume() {
        super.onResume()
        if (onSetup) setup()  // back from one of Android's settings: show what is allowed now
        getSystemService(ClipboardManager::class.java).addPrimaryClipChangedListener(clipListener)  // only while in front
    }

    override fun onPause() {
        getSystemService(ClipboardManager::class.java).removePrimaryClipChangedListener(clipListener)
        super.onPause()
    }

    // a copy made inside the app (the WebView or the native screens) goes to the PC; what a clip wrote here is not sent back
    private var lastSent = ""
    private val clipListener = ClipboardManager.OnPrimaryClipChangedListener {
        if (!ClipHub.enabled(this)) return@OnPrimaryClipChangedListener
        val text = runCatching {
            getSystemService(ClipboardManager::class.java).primaryClip?.takeIf { it.itemCount > 0 }?.getItemAt(0)?.coerceToText(this)?.toString()
        }.getOrNull()
        if (text.isNullOrEmpty() || !ClipRules.sizeOk(text) || ClipHub.ledger.isEcho(text) || text == lastSent) return@OnPrimaryClipChangedListener
        lastSent = text
        val app = applicationContext
        thread { SendHub.sendClip(app, "copy", text) }
    }

    private fun check(ok: Boolean) = if (ok) "✓  " else "○  "

    private fun dp(v: Int) = (v * resources.displayMetrics.density).toInt()

    private fun label(s: String, size: Float, color: Int, bold: Boolean = false, top: Int = 0) = TextView(this).apply {
        text = s
        textSize = size
        setTextColor(color)
        typeface = if (bold) Typeface.create("sans-serif-medium", Typeface.NORMAL) else Typeface.DEFAULT
        setPadding(0, top, 0, dp(10))
    }

    private fun field(hint: String, value: String, type: Int) = EditText(this).apply {
        this.hint = hint
        setText(value)
        inputType = InputType.TYPE_CLASS_TEXT or type
        setTextColor(ink)
        setHintTextColor(dim)
        isSingleLine = true
        background = GradientDrawable().apply {
            cornerRadius = dp(10).toFloat()
            setColor(Color.parseColor("#0C0F14"))
            setStroke(dp(1), Color.parseColor("#262E3A"))
        }
        setPadding(dp(14), dp(12), dp(14), dp(12))
        layoutParams = LinearLayout.LayoutParams(MATCH_PARENT, WRAP_CONTENT).apply { bottomMargin = dp(10) }
    }

    private fun button(s: String, primary: Boolean = false, onClick: () -> Unit) = Button(this).apply {
        text = s
        isAllCaps = false
        gravity = Gravity.CENTER_VERTICAL or Gravity.START
        setTextColor(if (primary) Color.parseColor("#FFBD4A") else ink)
        background = GradientDrawable().apply {
            cornerRadius = dp(10).toFloat()
            setColor(Color.parseColor(if (primary) "#1A150D" else "#0C0F14"))
            setStroke(dp(1), if (primary) Color.argb(110, 245, 165, 36) else Color.parseColor("#262E3A"))
        }
        setPadding(dp(16), 0, dp(16), 0)
        minHeight = dp(48)
        stateListAnimator = null
        layoutParams = LinearLayout.LayoutParams(MATCH_PARENT, WRAP_CONTENT).apply { bottomMargin = dp(8) }
        setOnClickListener { onClick() }
    }
}
