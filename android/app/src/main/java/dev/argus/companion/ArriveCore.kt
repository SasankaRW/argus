package dev.argus.companion

/**
 * The decisions behind "the phone joined a Wi-Fi network", pure so they are tested on the JVM. The app tells Argus
 * only its own address on that network (never the network's name, so no location permission); Argus decides whether
 * that is home and whether to ask "Wake the PC?".
 */
object ArriveCore {
    const val DEBOUNCE_MS = 20_000L

    /** Tell Argus about this network? Not when the same network was already reported within the debounce (Wi-Fi
     *  flaps and roams, and Android calls back more than once). */
    fun shouldReport(lastId: String?, lastAtMs: Long, id: String, nowMs: Long, debounceMs: Long = DEBOUNCE_MS): Boolean =
        !(lastId == id && nowMs - lastAtMs in 0 until debounceMs)

    /** The phone's own IPv4 address and prefix on the network, from the link's (address, prefix) pairs; null when it
     *  has none (IPv6 only, or the address isn't there yet). */
    fun pickIpv4(addresses: List<Pair<String, Int>>): Pair<String, Int>? =
        addresses.firstOrNull { (host, prefix) -> isIpv4(host) && prefix in 8..30 }

    private fun isIpv4(s: String): Boolean {
        val parts = s.split('.')
        return parts.size == 4 && parts.all { p -> p.toIntOrNull()?.let { it in 0..255 } == true }
    }
}
