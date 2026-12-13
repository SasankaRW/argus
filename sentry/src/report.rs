//! The report argus-sentry gives Argus: `sentry.report.v1`. Argus refuses any other version.

use serde::{Deserialize, Serialize};

pub const VERSION: &str = "sentry.report.v1";

#[derive(Debug, Clone, Serialize, Deserialize, PartialEq)]
pub struct Interface {
    pub name: String,
    pub addrs: Vec<String>,
    /// lan, tailnet, virtual, loopback, link-local or other
    pub kind: String,
}

#[derive(Debug, Clone, Serialize, Deserialize, PartialEq)]
pub struct Listener {
    pub proto: String,
    pub addr: String,
    pub port: u16,
    pub pid: Option<u32>,
    pub program: String,
    pub path: String,
    pub user: String,
}

#[derive(Debug, Clone, Serialize, Deserialize, PartialEq)]
pub struct Connection {
    pub proto: String,
    pub local: String,
    pub remote: String,
    pub pid: Option<u32>,
    pub program: String,
    pub state: String,
}

#[derive(Debug, Clone, Serialize, Deserialize, PartialEq, Default)]
pub struct Firewall {
    pub enabled: Option<bool>,
    /// Windows: domain / private / public; Linux: "ufw" or "nftables"
    pub profiles: std::collections::BTreeMap<String, bool>,
    pub source: String,
}

/// A device on the home network or tailnet, from the `lan` sensor.
#[derive(Debug, Clone, Serialize, Deserialize, PartialEq)]
pub struct Device {
    pub ip: String,
    pub mac: String,
    /// the tailnet host name when known; empty otherwise
    pub name: String,
    /// where it was found: arp or tailscale
    pub via: String,
    /// common ports that answered a TCP connect (empty until the first scan finishes)
    pub open_ports: Vec<u16>,
}

#[derive(Debug, Clone, Serialize, Deserialize, PartialEq)]
pub struct Report {
    pub v: String,
    pub machine: String,
    pub os: String,
    pub at: f64,
    pub sentry: String,
    pub interfaces: Vec<Interface>,
    pub listening: Vec<Listener>,
    pub connections: Vec<Connection>,
    pub firewall: Firewall,
    /// devices on the home network (empty when the `lan` sensor is off)
    #[serde(default)]
    pub devices: Vec<Device>,
    pub errors: Vec<String>,
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn report_serialises_v1() {
        let r = Report {
            v: VERSION.into(),
            machine: "pc".into(),
            os: "windows".into(),
            at: 1.5,
            sentry: "0.1.0".into(),
            interfaces: vec![Interface { name: "Wi-Fi".into(), addrs: vec!["192.168.8.192".into()], kind: "lan".into() }],
            listening: vec![Listener {
                proto: "tcp".into(), addr: "0.0.0.0".into(), port: 3389, pid: Some(5612), program: "svchost".into(),
                path: String::new(), user: "SYSTEM".into(),
            }],
            connections: vec![],
            firewall: Firewall::default(),
            devices: vec![Device {
                ip: "192.168.8.1".into(), mac: "aa:bb:cc:dd:ee:01".into(), name: String::new(), via: "arp".into(),
                open_ports: vec![80, 443],
            }],
            errors: vec![],
        };
        let text = serde_json::to_string(&r).unwrap();
        assert!(text.contains("\"v\":\"sentry.report.v1\""));
        let back: Report = serde_json::from_str(&text).unwrap();
        assert_eq!(back, r);
    }
}
