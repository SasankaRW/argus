//! Network interfaces and what kind of network each address is on.

use std::collections::BTreeMap;
use std::net::IpAddr;

use crate::report::Interface;

/// lan (private ranges), tailnet (Tailscale), virtual (Docker, WSL, Hyper-V), loopback, link-local or other.
pub fn classify(ip: &IpAddr, name: &str) -> &'static str {
    let lname = name.to_lowercase();
    match ip {
        IpAddr::V4(v4) => {
            let o = v4.octets();
            if v4.is_loopback() {
                "loopback"
            } else if o[0] == 100 && (64..=127).contains(&o[1]) {
                "tailnet"
            } else if virtual_name(&lname) {
                "virtual"
            } else if v4.is_link_local() {
                "link-local"
            } else if v4.is_private() {
                "lan"
            } else {
                "other"
            }
        }
        IpAddr::V6(v6) => {
            let s = v6.segments();
            if v6.is_loopback() {
                "loopback"
            } else if s[0] == 0xfd7a && s[1] == 0x115c && s[2] == 0xa1e0 {
                "tailnet"
            } else if (s[0] & 0xffc0) == 0xfe80 {
                "link-local"
            } else if (s[0] & 0xfe00) == 0xfc00 {
                "lan"
            } else {
                "other"
            }
        }
    }
}

fn virtual_name(lname: &str) -> bool {
    ["docker", "br-", "veth", "virbr", "vmnet", "vboxnet"].iter().any(|p| lname.starts_with(p))
        || ["wsl", "hyper-v", "vethernet", "default switch"].iter().any(|p| lname.contains(p))
}

pub fn collect() -> Result<Vec<Interface>, String> {
    let addrs = if_addrs::get_if_addrs().map_err(|e| format!("interfaces: {e}"))?;
    let mut by: BTreeMap<String, (Vec<String>, &'static str)> = BTreeMap::new();
    for a in addrs {
        let ip = a.ip();
        let kind = classify(&ip, &a.name);
        let e = by.entry(a.name.clone()).or_insert((vec![], kind));
        e.0.push(ip.to_string());
        if e.1 == "link-local" || e.1 == "other" {
            e.1 = kind; // the most telling address wins over a link-local one
        }
    }
    Ok(by.into_iter().map(|(name, (addrs, kind))| Interface { name, addrs, kind: kind.to_string() }).collect())
}

#[cfg(test)]
mod tests {
    use super::*;

    fn k(ip: &str, name: &str) -> &'static str {
        classify(&ip.parse().unwrap(), name)
    }

    #[test]
    fn classify_interface() {
        assert_eq!(k("192.168.8.192", "Wi-Fi"), "lan");
        assert_eq!(k("10.0.0.5", "eth0"), "lan");
        assert_eq!(k("100.68.77.95", "Tailscale"), "tailnet");
        assert_eq!(k("fd7a:115c:a1e0::7e3a:4d60", "Tailscale"), "tailnet");
        assert_eq!(k("172.17.0.1", "docker0"), "virtual");
        assert_eq!(k("172.18.0.1", "br-1a2b"), "virtual");
        assert_eq!(k("172.29.80.1", "vEthernet (WSL (Hyper-V firewall))"), "virtual");
        assert_eq!(k("127.0.0.1", "lo"), "loopback");
        assert_eq!(k("::1", "lo"), "loopback");
        assert_eq!(k("fe80::1", "eth0"), "link-local");
        assert_eq!(k("8.8.8.8", "wan"), "other");
    }
}
