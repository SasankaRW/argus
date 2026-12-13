//! The local channel: a named pipe on Windows (\\.\pipe\argus-sentry), a Unix socket on Linux
//! (/run/argus-sentry/sentry.sock, group argus, 0660). No network port, ever. One request per line, one answer
//! line: {"op":"report"} gets the report; anything else gets {"error": "..."}. "scan" asks the lan sensor for an
//! early port check. There are no write operations in this version.

use std::io::{BufRead, BufReader, Write};

use interprocess::local_socket::{prelude::*, ListenerOptions, Stream};

#[cfg_attr(unix, allow(dead_code))]
pub const PIPE: &str = "argus-sentry";
#[cfg_attr(windows, allow(dead_code))]
pub const SOCKET: &str = "/run/argus-sentry/sentry.sock";
/// Who may open the pipe: SYSTEM and administrators fully, signed-in users (the Argus worker's task runs as an
/// S4U logon, which is not "interactive") read and write. Without this a pipe made by SYSTEM is read-only to them.
#[cfg_attr(unix, allow(dead_code))]
pub const PIPE_SDDL: &str = "D:P(A;;GA;;;SY)(A;;GA;;;BA)(A;;GRGW;;;AU)";

pub fn answer(line: &str) -> String {
    let req: serde_json::Value = match serde_json::from_str(line.trim()) {
        Ok(v) => v,
        Err(_) => return r#"{"error":"not JSON"}"#.into(),
    };
    match req.get("op").and_then(|o| o.as_str()) {
        Some("report") => serde_json::to_string(&crate::sensors::report())
            .unwrap_or_else(|e| format!(r#"{{"error":"{e}"}}"#)),
        // Starts a port check of the home network now (the lan sensor, when it is on). It changes nothing on the
        // machine; the answer only says whether one was queued.
        Some("scan") => format!(r#"{{"queued":{}}}"#, crate::sensors::lan::request_scan()),
        Some("ping") => format!(r#"{{"ok":true,"sentry":"{}"}}"#, env!("CARGO_PKG_VERSION")),
        _ => r#"{"error":"unknown op (report, scan, ping)"}"#.into(),
    }
}

fn handle(conn: Stream) {
    let mut reader = BufReader::new(conn);
    let mut line = String::new();
    while reader.read_line(&mut line).map(|n| n > 0).unwrap_or(false) {
        if line.len() > 4096 {
            break; // requests are tiny; anything larger is not ours
        }
        let out = answer(&line);
        if writeln!(reader.get_mut(), "{out}").is_err() {
            break;
        }
        line.clear();
    }
}

#[cfg(windows)]
fn listener() -> std::io::Result<interprocess::local_socket::Listener> {
    use interprocess::local_socket::GenericNamespaced;
    use interprocess::os::windows::local_socket::ListenerOptionsExt;
    use interprocess::os::windows::security_descriptor::SecurityDescriptor;

    let sddl = widestring::U16CString::from_str(PIPE_SDDL)
        .map_err(|e| std::io::Error::new(std::io::ErrorKind::InvalidInput, e.to_string()))?;
    let sd = SecurityDescriptor::deserialize(&sddl)?;
    ListenerOptions::new().name(PIPE.to_ns_name::<GenericNamespaced>()?).security_descriptor(sd).create_sync()
}

#[cfg(unix)]
fn listener() -> std::io::Result<interprocess::local_socket::Listener> {
    use interprocess::local_socket::GenericFilePath;
    use std::os::unix::fs::PermissionsExt;

    let _ = std::fs::remove_file(SOCKET);
    let l = ListenerOptions::new().name(SOCKET.to_fs_name::<GenericFilePath>()?).create_sync()?;
    std::fs::set_permissions(SOCKET, std::fs::Permissions::from_mode(0o660))?;
    Ok(l)
}

pub fn serve() -> std::io::Result<()> {
    let listener = listener()?;
    for conn in listener.incoming() {
        match conn {
            Ok(c) => {
                std::thread::spawn(move || handle(c));
            }
            Err(e) => eprintln!("argus-sentry: a connection failed: {e}"),
        }
    }
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn answers_ping_and_refuses_the_rest() {
        assert!(answer(r#"{"op":"ping"}"#).contains("\"ok\":true"));
        assert!(answer(r#"{"op":"block","port":3389}"#).contains("unknown op"));
        assert!(answer(r#"{"op":"scan"}"#).contains("queued"));
        assert!(answer("garbage").contains("not JSON"));
    }

    #[cfg(windows)]
    #[test]
    fn the_pipe_permissions_parse() {
        let sddl = widestring::U16CString::from_str(PIPE_SDDL).unwrap();
        assert!(interprocess::os::windows::security_descriptor::SecurityDescriptor::deserialize(&sddl).is_ok());
    }
}
