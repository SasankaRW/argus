package dev.argus.companion

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

class ArriveCoreTest {
    @Test fun firstTimeIsReported() {
        assertTrue(ArriveCore.shouldReport(null, 0, "net1", 1_000))
    }

    @Test fun theSameNetworkAgainWithinTheDebounceIsIgnored() {
        assertFalse(ArriveCore.shouldReport("net1", 1_000, "net1", 15_000))
    }

    @Test fun theSameNetworkAfterTheDebounceIsReported() {
        assertTrue(ArriveCore.shouldReport("net1", 1_000, "net1", 21_000))
    }

    @Test fun anotherNetworkIsReportedAtOnce() {
        assertTrue(ArriveCore.shouldReport("net1", 1_000, "net2", 2_000))
    }

    @Test fun takesTheIpv4AddressAndSkipsIpv6() {
        val got = ArriveCore.pickIpv4(listOf("fe80::1" to 64, "192.168.8.57" to 24))
        assertEquals("192.168.8.57" to 24, got)
    }

    @Test fun noIpv4MeansNothingToReport() {
        assertNull(ArriveCore.pickIpv4(listOf("fe80::1" to 64)))
        assertNull(ArriveCore.pickIpv4(emptyList()))
    }
}
