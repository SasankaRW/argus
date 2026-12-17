package dev.argus.companion

import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Test

class AppLogTest {
    @Test fun shortTextIsKept() {
        assertEquals("a\nb\n", AppLog.trimmed("a\nb\n", 100))
    }

    @Test fun longTextKeepsTheNewestWholeLines() {
        val text = (1..100).joinToString("") { "line $it\n" }
        val out = AppLog.trimmed(text, 200)
        assertTrue(out.length <= 100)
        assertTrue(out.endsWith("line 100\n"))
        assertTrue(out.startsWith("line "))  // starts at a line, not in the middle of one
    }
}
