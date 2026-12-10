//! argus-sentry: sees ports, connections, interfaces and the firewall on this machine, and tells the local Argus
//! worker over a local channel. It opens no network port.
//!
//!   argus-sentry report   one report as JSON (tests, and the worker's fallback)
//!   argus-sentry serve    answer the local channel (run as a service: SYSTEM on Windows, root on Linux)

mod channel;
mod report;
mod sensors;

fn main() {
    match std::env::args().nth(1).as_deref() {
        Some("report") => match serde_json::to_string_pretty(&sensors::report()) {
            Ok(s) => println!("{s}"),
            Err(e) => {
                eprintln!("argus-sentry: {e}");
                std::process::exit(1);
            }
        },
        Some("serve") => {
            sensors::lan::start_background();
            if let Err(e) = channel::serve() {
                eprintln!("argus-sentry: can't open the local channel: {e}");
                std::process::exit(1);
            }
        }
        Some("--version") => println!("argus-sentry {}", env!("CARGO_PKG_VERSION")),
        _ => {
            eprintln!("usage: argus-sentry report | serve | --version");
            std::process::exit(2);
        }
    }
}
