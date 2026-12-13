//! The sensors. Each fills its part of the report; one that fails leaves its part empty and adds its reason to
//! `errors`, so a report always comes.

pub mod firewall;
pub mod interfaces;
pub mod lan;
pub mod sockets;

use std::time::{SystemTime, UNIX_EPOCH};

use crate::report::{Device, Firewall, Report, VERSION};

/// Put a sensor's result in the report, or its error in `errors`.
fn take<T: Default>(errors: &mut Vec<String>, got: Result<T, String>) -> T {
    got.unwrap_or_else(|e| {
        errors.push(e);
        T::default()
    })
}

pub fn assemble(
    machine: String,
    interfaces: Result<Vec<crate::report::Interface>, String>,
    sockets: Result<(Vec<crate::report::Listener>, Vec<crate::report::Connection>), String>,
    firewall: Result<Firewall, String>,
    devices: Result<Vec<Device>, String>,
) -> Report {
    let mut errors = Vec::new();
    let interfaces = take(&mut errors, interfaces);
    let (listening, connections) = take(&mut errors, sockets);
    let firewall = take(&mut errors, firewall);
    let devices = take(&mut errors, devices);
    Report {
        v: VERSION.into(),
        machine,
        os: std::env::consts::OS.into(),
        at: SystemTime::now().duration_since(UNIX_EPOCH).map(|d| d.as_secs_f64()).unwrap_or(0.0),
        sentry: env!("CARGO_PKG_VERSION").into(),
        interfaces,
        listening,
        connections,
        firewall,
        devices,
        errors,
    }
}

pub fn machine_name() -> String {
    std::env::var("ARGUS_SENTRY_MACHINE")
        .ok()
        .filter(|s| !s.trim().is_empty())
        .or_else(|| sysinfo::System::host_name().ok())
        .unwrap_or_else(|| "unknown".into())
}

pub fn report() -> Report {
    assemble(machine_name(), interfaces::collect(), sockets::collect(), firewall::collect(), lan::collect())
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn failing_sensor_lands_in_errors() {
        let r = assemble(
            "pc".into(),
            Ok(vec![]),
            Ok((vec![], vec![])),
            Err("firewall: netsh: access denied".into()),
            Ok(vec![]),
        );
        assert_eq!(r.errors, vec!["firewall: netsh: access denied".to_string()]);
        assert_eq!(r.firewall, Firewall::default());
        assert_eq!(r.v, VERSION);
    }
}
