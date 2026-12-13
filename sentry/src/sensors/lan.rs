//! The home network: which devices are there, and which common ports each one answers on.
//!
//! On by default on Linux (Calypso), off on Windows unless `ARGUS_SENTRY_LAN=1`. `ARGUS_SENTRY_LAN=0` turns it off
//! anywhere.
//!
//! How it works, and the limits it keeps:
//!  * Devices come from the neighbour table (`/proc/net/arp` on Linux, `arp -a` on Windows) and from
//!    `tailscale status --json` (your own tailnet peers). It never sweeps a range: only addresses the machine has
//!    already talked to are looked at.
//!  * Every address is checked against a scope guard right before each connection ([`Scope::allows`]): inside this
//!    machine's own private home subnet(s) (the interfaces classed `lan`, so not Docker, WSL or VPN networks) or a
//!    peer that `tailscale status` lists (100.64.0.0/10 is also what some ISPs use, so the range alone is not
//!    enough), and never this machine itself, loopback, link-local, multicast or broadcast.
//!    Anything else is skipped, whatever the neighbour table or tailscale says.
//!  * The port check is a plain TCP connect to a fixed list of about 30 ports, with a short timeout and at most
//!    four connections a second. It runs every 6 hours and when asked ({"op":"scan"}). The report carries the last
//!    result, so asking for a report never starts a scan.
//!
//! TODO(upnp): reading the router's port forwards over UPnP/IGD needs SSDP discovery, a SOAP client and an XML
//! reader. There is no small dependency-light way to do that here, so it is not in this version; "reachable from
//! the internet" is therefore never claimed (exposure stops at "home network", as the design says it must without
//! a known forward).
//! TODO(names): mDNS/SSDP device names are not read yet; devices show their address, MAC and tailnet name.

use std::collections::BTreeSet;
use std::net::{IpAddr, Ipv4Addr, SocketAddr, TcpStream};
use std::process::Command;
use std::sync::{Condvar, Mutex};
use std::time::{Duration, Instant};

use crate::report::Device;
use crate::sensors::interfaces::classify;

/// The ports checked on every device (kept in step with the port rules in core/argus/security/rules.yaml).
pub const PORTS: [u16; 30] = [
    21, 22, 23, 25, 53, 80, 81, 110, 139, 143, 443, 445, 554, 631, 1883, 3306, 3389, 5000, 5432, 5900,
    6379, 8000, 8008, 8080, 8081, 8123, 8443, 8883, 9000, 9100,
];
pub const MAX_PER_SECOND: u32 = 4;
pub const CONNECT_TIMEOUT: Duration = Duration::from_millis(400);
pub const SCAN_EVERY: Duration = Duration::from_secs(6 * 60 * 60);
pub const MIN_BETWEEN_ASKS: Duration = Duration::from_secs(15 * 60);
/// Home subnets wider than a /16 are not trusted as "the home network" (a /8 would let the guard through far too much).
const WIDEST_HOME_PREFIX: u8 = 16;

pub fn enabled() -> bool {
    enabled_from(std::env::var("ARGUS_SENTRY_LAN").ok().as_deref(), cfg!(target_os = "linux"))
}

pub fn enabled_from(setting: Option<&str>, default_on: bool) -> bool {
    match setting.map(|s| s.trim().to_lowercase()).as_deref() {
        Some("1") | Some("on") | Some("true") | Some("yes") => true,
        Some("0") | Some("off") | Some("false") | Some("no") => false,
        _ => default_on,
    }
}

// ------------------------------------------------------------------ the scope guard

#[derive(Debug, Clone, Copy, PartialEq)]
pub struct Subnet {
    net: u32,
    mask: u32,
}

impl Subnet {
    pub fn new(ip: Ipv4Addr, prefix: u8) -> Option<Subnet> {
        if !(WIDEST_HOME_PREFIX..=30).contains(&prefix) {
            return None;
        }
        let mask = u32::MAX << (32 - prefix);
        Some(Subnet { net: u32::from(ip) & mask, mask })
    }

    fn contains(&self, ip: Ipv4Addr) -> bool {
        let n = u32::from(ip);
        n & self.mask == self.net && n != self.net && n != (self.net | !self.mask) // not the network or broadcast address
    }
}

/// What the scan may touch.
#[derive(Debug, Clone, Default)]
pub struct Scope {
    subnets: Vec<Subnet>,
    own: BTreeSet<Ipv4Addr>,
    /// Tailscale peers (from `tailscale status`); the only 100.64.0.0/10 addresses the scan may touch
    peers: BTreeSet<Ipv4Addr>,
}

pub fn in_tailnet(ip: Ipv4Addr) -> bool {
    let o = ip.octets();
    o[0] == 100 && (64..=127).contains(&o[1])
}

impl Scope {
    /// From `(interface name, address, prefix length)`: only interfaces that classify as `lan` (RFC1918, not a Docker,
    /// WSL or VM network) give a home subnet.
    pub fn from_interfaces(list: &[(String, Ipv4Addr, u8)]) -> Scope {
        let mut scope = Scope::default();
        for (name, ip, prefix) in list {
            scope.own.insert(*ip);
            if classify(&IpAddr::V4(*ip), name) == "lan"
                && let Some(s) = Subnet::new(*ip, *prefix)
                    && !scope.subnets.contains(&s) {
                        scope.subnets.push(s);
                    }
        }
        scope
    }

    pub fn with_peers(mut self, peers: impl IntoIterator<Item = Ipv4Addr>) -> Scope {
        self.peers.extend(peers.into_iter().filter(|p| in_tailnet(*p)));
        self
    }

    pub fn current() -> Scope {
        let list: Vec<(String, Ipv4Addr, u8)> = if_addrs::get_if_addrs()
            .unwrap_or_default()
            .into_iter()
            .filter_map(|i| match i.addr {
                if_addrs::IfAddr::V4(v4) => Some((i.name, v4.ip, v4.prefixlen)),
                _ => None,
            })
            .collect();
        Scope::from_interfaces(&list)
    }

    /// May this address be probed? Only a private home subnet of this machine, or a listed Tailscale peer.
    pub fn allows(&self, ip: IpAddr) -> bool {
        let IpAddr::V4(v4) = ip else { return false };
        if v4.is_unspecified()
            || v4.is_loopback()
            || v4.is_link_local()
            || v4.is_multicast()
            || v4.is_broadcast()
            || self.own.contains(&v4)
        {
            return false;
        }
        self.peers.contains(&v4) || (v4.is_private() && self.subnets.iter().any(|s| s.contains(v4)))
    }
}

// ------------------------------------------------------------------ finding devices

/// `/proc/net/arp`: skips incomplete entries (flags 0x0) and all-zero MACs. Returns (ip, mac, interface).
#[cfg_attr(not(target_os = "linux"), allow(dead_code))]
pub fn parse_proc_arp(text: &str) -> Vec<(Ipv4Addr, String, String)> {
    text.lines()
        .skip(1)
        .filter_map(|l| {
            let f: Vec<&str> = l.split_whitespace().collect();
            if f.len() < 6 || f[2] == "0x0" || f[3] == "00:00:00:00:00:00" {
                return None;
            }
            Some((f[0].parse().ok()?, f[3].to_lowercase(), f[5].to_string()))
        })
        .collect()
}

/// Windows `arp -a`: "  192.168.8.1     aa-bb-cc-dd-ee-ff     dynamic". Static entries (multicast and broadcast)
/// are dropped. Returns (ip, mac).
#[cfg_attr(target_os = "linux", allow(dead_code))]
pub fn parse_arp_a(text: &str) -> Vec<(Ipv4Addr, String)> {
    text.lines()
        .filter_map(|l| {
            let f: Vec<&str> = l.split_whitespace().collect();
            if f.len() < 3 || !f[2].eq_ignore_ascii_case("dynamic") {
                return None;
            }
            Some((f[0].parse().ok()?, f[1].replace('-', ":").to_lowercase()))
        })
        .collect()
}

/// `tailscale status --json`: the peers' first IPv4 address and their name.
pub fn parse_tailscale_status(text: &str) -> Vec<(Ipv4Addr, String)> {
    let Ok(v) = serde_json::from_str::<serde_json::Value>(text) else { return vec![] };
    let Some(peers) = v.get("Peer").and_then(|p| p.as_object()) else { return vec![] };
    let mut out: Vec<(Ipv4Addr, String)> = peers
        .values()
        .filter_map(|p| {
            let ip = p.get("TailscaleIPs")?.as_array()?.iter().find_map(|i| i.as_str()?.parse::<Ipv4Addr>().ok())?;
            let name = p.get("HostName").and_then(|n| n.as_str()).unwrap_or("").to_string();
            Some((ip, name))
        })
        .collect();
    out.sort();
    out
}

fn run(cmd: &str, args: &[&str]) -> Option<String> {
    let out = Command::new(cmd).args(args).output().ok()?;
    out.status.success().then(|| String::from_utf8_lossy(&out.stdout).to_string())
}

#[cfg(target_os = "linux")]
fn neighbours() -> Vec<Device> {
    let text = std::fs::read_to_string("/proc/net/arp").unwrap_or_default();
    parse_proc_arp(&text).into_iter().map(|(ip, mac, _dev)| device(ip, &mac, "", "arp")).collect()
}

#[cfg(not(target_os = "linux"))]
fn neighbours() -> Vec<Device> {
    let text = run("arp", &["-a"]).unwrap_or_default();
    parse_arp_a(&text).into_iter().map(|(ip, mac)| device(ip, &mac, "", "arp")).collect()
}

fn device(ip: Ipv4Addr, mac: &str, name: &str, via: &str) -> Device {
    Device { ip: ip.to_string(), mac: mac.to_string(), name: name.to_string(), via: via.to_string(), open_ports: vec![] }
}

/// The scope for a scan, and the devices to look at: the neighbour table plus tailnet peers, only what the scope
/// allows, one row per address.
pub fn scope_and_devices() -> (Scope, Vec<Device>) {
    let peers = run("tailscale", &["status", "--json"]).map(|t| parse_tailscale_status(&t)).unwrap_or_default();
    let scope = Scope::current().with_peers(peers.iter().map(|(ip, _)| *ip));
    let mut all = neighbours();
    all.extend(peers.into_iter().map(|(ip, n)| device(ip, "", &n, "tailscale")));
    let devices = filter_in_scope(all, &scope);
    (scope, devices)
}

pub fn filter_in_scope(devices: Vec<Device>, scope: &Scope) -> Vec<Device> {
    let mut seen = BTreeSet::new();
    let mut out: Vec<Device> = devices
        .into_iter()
        .filter(|d| d.ip.parse::<IpAddr>().map(|ip| scope.allows(ip)).unwrap_or(false))
        .filter(|d| seen.insert(d.ip.clone()))
        .collect();
    out.sort_by_key(|d| d.ip.parse::<Ipv4Addr>().map(u32::from).unwrap_or(0));
    out
}

// ------------------------------------------------------------------ the gentle port check

/// Spaces connections out to at most `per_second`.
pub struct Pacer {
    gap: Duration,
    last: Option<Instant>,
}

impl Pacer {
    pub fn new(per_second: u32) -> Pacer {
        Pacer { gap: Duration::from_millis(1000 / per_second.max(1) as u64), last: None }
    }

    /// How long to wait before the next connection, given the time now.
    pub fn wait_needed(&self, now: Instant) -> Duration {
        self.last.map(|l| self.gap.saturating_sub(now.saturating_duration_since(l))).unwrap_or_default()
    }

    pub fn pace(&mut self) {
        let wait = self.wait_needed(Instant::now());
        if !wait.is_zero() {
            std::thread::sleep(wait);
        }
        self.last = Some(Instant::now());
    }
}

/// Check each device's ports with `connect`. The scope guard is asked again before every connection, so an address
/// outside it is never touched even if it got into `devices`.
pub fn check_ports(
    devices: Vec<Device>,
    scope: &Scope,
    ports: &[u16],
    connect: &mut dyn FnMut(SocketAddr) -> bool,
    pacer: &mut dyn FnMut(),
) -> Vec<Device> {
    devices
        .into_iter()
        .map(|mut d| {
            if let Ok(ip) = d.ip.parse::<IpAddr>() {
                for &port in ports {
                    if !scope.allows(ip) {
                        break;
                    }
                    pacer();
                    if connect(SocketAddr::new(ip, port)) {
                        d.open_ports.push(port);
                    }
                }
            }
            d
        })
        .collect()
}

pub fn scan_now() -> Vec<Device> {
    let (scope, devices) = scope_and_devices();
    let mut pacer = Pacer::new(MAX_PER_SECOND);
    check_ports(
        devices,
        &scope,
        &PORTS,
        &mut |addr| TcpStream::connect_timeout(&addr, CONNECT_TIMEOUT).is_ok(),
        &mut || pacer.pace(),
    )
}

// ------------------------------------------------------------------ the background scanner

struct State {
    devices: Vec<Device>,
    scanned_at: Option<f64>,
    wanted: bool,
    last_asked: Option<Instant>,
}

static STATE: Mutex<State> = Mutex::new(State { devices: Vec::new(), scanned_at: None, wanted: false, last_asked: None });
static WAKE: Condvar = Condvar::new();

/// Ask for a scan now (the local channel's {"op":"scan"}). Returns false when the sensor is switched off.
pub fn request_scan() -> bool {
    if !enabled() {
        return false;
    }
    if let Ok(mut s) = STATE.lock() {
        let now = Instant::now();
        if !scan_allowed(s.last_asked, now) {
            return false;
        }
        s.last_asked = Some(now);
        s.wanted = true;
        WAKE.notify_all();
    }
    true
}

/// The local channel is not trusted to behave: an on-demand scan is accepted at most once per MIN_BETWEEN_ASKS.
pub fn scan_allowed(last_asked: Option<Instant>, now: Instant) -> bool {
    last_asked.is_none_or(|l| now.saturating_duration_since(l) >= MIN_BETWEEN_ASKS)
}

/// Start the scanner thread: one scan soon after start, then every 6 hours or when asked. No-op when off.
pub fn start_background() {
    if !enabled() {
        return;
    }
    std::thread::spawn(|| {
        let _ = STATE.lock().map(|mut s| s.wanted = true);
        loop {
            let devices = scan_now();
            let at = std::time::SystemTime::now()
                .duration_since(std::time::UNIX_EPOCH)
                .map(|d| d.as_secs_f64())
                .unwrap_or(0.0);
            if let Ok(mut s) = STATE.lock() {
                s.devices = devices;
                s.scanned_at = Some(at);
                s.wanted = false;
                let _ = WAKE.wait_timeout_while(s, SCAN_EVERY, |s| !s.wanted);
            }
        }
    });
}

/// For the report: the last scan's devices; before the first scan finishes, the neighbour table without ports.
/// Empty when the sensor is off.
pub fn collect() -> Result<Vec<Device>, String> {
    if !enabled() {
        return Ok(vec![]);
    }
    if let Ok(s) = STATE.lock()
        && s.scanned_at.is_some() {
            return Ok(s.devices.clone());
        }
    Ok(scope_and_devices().1)
}

#[cfg(test)]
mod tests {
    use super::*;

    fn scope() -> Scope {
        Scope::from_interfaces(&[
            ("eth0".into(), "192.168.8.178".parse().unwrap(), 24),
            ("docker0".into(), "172.17.0.1".parse().unwrap(), 16),
            ("tailscale0".into(), "100.98.211.7".parse().unwrap(), 32),
            ("lo".into(), "127.0.0.1".parse().unwrap(), 8),
            ("br-1a2b".into(), "172.18.0.1".parse().unwrap(), 16),
        ])
        .with_peers(["100.68.77.95".parse().unwrap(), "100.127.255.1".parse().unwrap(), "8.8.8.8".parse().unwrap()])
    }

    fn ok(s: &Scope, ip: &str) -> bool {
        s.allows(ip.parse().unwrap())
    }

    #[test]
    fn scope_allows_only_home_subnet_and_tailnet() {
        let s = scope();
        assert!(ok(&s, "192.168.8.1"));
        assert!(ok(&s, "192.168.8.192"));
        assert!(ok(&s, "100.68.77.95")); // a tailnet peer
        assert!(ok(&s, "100.127.255.1"));
    }

    #[test]
    fn scope_refuses_everything_else() {
        let s = scope();
        assert!(!ok(&s, "8.8.8.8"));
        assert!(!ok(&s, "1.1.1.1"));
        assert!(!ok(&s, "192.168.9.5")); // another private subnet, not ours
        assert!(!ok(&s, "10.0.0.5"));
        assert!(!ok(&s, "172.17.0.2")); // Docker
        assert!(!ok(&s, "172.18.0.5")); // Docker bridge
        assert!(!ok(&s, "100.64.0.9")); // in the tailnet range but not a listed peer (could be an ISP address)
        assert!(!ok(&s, "100.63.255.255")); // just below the tailnet range
        assert!(!ok(&s, "100.128.0.1")); // just above it
        assert!(!ok(&s, "192.168.8.178")); // this machine
        assert!(!ok(&s, "192.168.8.0")); // network address
        assert!(!ok(&s, "192.168.8.255")); // broadcast
        assert!(!ok(&s, "127.0.0.1"));
        assert!(!ok(&s, "169.254.1.1"));
        assert!(!ok(&s, "224.0.0.251"));
        assert!(!ok(&s, "255.255.255.255"));
        assert!(!ok(&s, "0.0.0.0"));
        assert!(!ok(&s, "fe80::1"));
        assert!(!ok(&s, "fd7a:115c:a1e0::1")); // IPv6 is not scanned at all
    }

    #[test]
    fn scope_without_a_home_interface_allows_only_the_tailnet() {
        let s = Scope::from_interfaces(&[("docker0".into(), "172.17.0.1".parse().unwrap(), 16)]);
        assert!(!ok(&s, "172.17.0.2"));
        assert!(!ok(&s, "192.168.1.1"));
        assert!(!ok(&s, "100.64.0.1")); // no peers listed: nothing in the tailnet range
        let s = s.with_peers(["100.64.0.1".parse().unwrap()]);
        assert!(ok(&s, "100.64.0.1"));
    }

    #[test]
    fn a_huge_subnet_is_not_a_home_subnet() {
        let s = Scope::from_interfaces(&[("eth0".into(), "10.1.2.3".parse().unwrap(), 8)]);
        assert!(!ok(&s, "10.9.9.9"));
        let s = Scope::from_interfaces(&[("eth0".into(), "10.1.2.3".parse().unwrap(), 16)]);
        assert!(ok(&s, "10.1.9.9") && !ok(&s, "10.2.0.1"));
    }

    #[test]
    fn out_of_scope_addresses_are_never_connected_to() {
        let s = scope();
        let mk = |ip: &str| device(ip.parse().unwrap(), "", "", "test");
        let devices = vec![mk("192.168.8.1"), mk("8.8.8.8"), mk("172.17.0.2"), mk("100.68.77.95")];
        let mut touched = vec![];
        let out = check_ports(
            devices,
            &s,
            &[22, 80],
            &mut |a| {
                touched.push(a);
                a.port() == 22
            },
            &mut || {},
        );
        let ips: BTreeSet<String> = touched.iter().map(|a| a.ip().to_string()).collect();
        assert_eq!(ips, BTreeSet::from(["192.168.8.1".to_string(), "100.68.77.95".to_string()]));
        assert_eq!(touched.len(), 4);
        assert_eq!(out[0].open_ports, vec![22]);
        assert!(out[1].open_ports.is_empty() && out[2].open_ports.is_empty());
    }

    #[test]
    fn discovery_drops_out_of_scope_and_duplicates() {
        let s = scope();
        let mk = |ip: &str, via: &str| device(ip.parse().unwrap(), "", "", via);
        let out = filter_in_scope(
            vec![mk("192.168.8.9", "arp"), mk("192.168.8.1", "arp"), mk("8.8.4.4", "tailscale"), mk("192.168.8.1", "arp")],
            &s,
        );
        let ips: Vec<&str> = out.iter().map(|d| d.ip.as_str()).collect();
        assert_eq!(ips, vec!["192.168.8.1", "192.168.8.9"]);
    }

    #[test]
    fn the_port_list_is_about_thirty_and_has_the_named_ones() {
        let set: BTreeSet<u16> = PORTS.iter().copied().collect();
        assert_eq!(set.len(), PORTS.len(), "no duplicates");
        for p in [21, 22, 23, 53, 80, 139, 443, 445, 554, 1883, 3389, 5000, 5900, 8080, 8443] {
            assert!(set.contains(&p), "{p}");
        }
    }

    #[test]
    fn pacer_keeps_to_four_a_second() {
        let mut p = Pacer::new(MAX_PER_SECOND);
        let t0 = Instant::now();
        assert!(p.wait_needed(t0).is_zero());
        p.last = Some(t0);
        assert_eq!(p.wait_needed(t0), Duration::from_millis(250));
        assert_eq!(p.wait_needed(t0 + Duration::from_millis(100)), Duration::from_millis(150));
        assert!(p.wait_needed(t0 + Duration::from_millis(300)).is_zero());
    }

    #[test]
    fn on_demand_scans_are_limited() {
        let t0 = Instant::now();
        assert!(scan_allowed(None, t0));
        assert!(!scan_allowed(Some(t0), t0 + Duration::from_secs(60)));
        assert!(scan_allowed(Some(t0), t0 + MIN_BETWEEN_ASKS));
    }

    #[test]
    fn parses_proc_net_arp() {
        let text = "IP address       HW type     Flags       HW address            Mask     Device\n\
                    192.168.8.1      0x1         0x2         AA:BB:CC:DD:EE:01     *        wlp0s20f3\n\
                    192.168.8.50     0x1         0x0         00:00:00:00:00:00     *        wlp0s20f3\n\
                    172.17.0.2       0x1         0x2         02:42:ac:11:00:02     *        docker0\n";
        let got = parse_proc_arp(text);
        assert_eq!(got.len(), 2);
        assert_eq!(got[0], ("192.168.8.1".parse().unwrap(), "aa:bb:cc:dd:ee:01".to_string(), "wlp0s20f3".to_string()));
        assert_eq!(got[1].2, "docker0"); // dropped later by the scope guard, not here
    }

    #[test]
    fn parses_windows_arp_a() {
        let text = "Interface: 192.168.8.192 --- 0x7\n  Internet Address      Physical Address      Type\n  \
                    192.168.8.1           aa-bb-cc-dd-ee-01     dynamic\n  \
                    224.0.0.22            01-00-5e-00-00-16     static\n  \
                    255.255.255.255       ff-ff-ff-ff-ff-ff     static\n";
        assert_eq!(parse_arp_a(text), vec![("192.168.8.1".parse().unwrap(), "aa:bb:cc:dd:ee:01".to_string())]);
    }

    #[test]
    fn parses_tailscale_status() {
        let text = r#"{"Self":{"TailscaleIPs":["100.1.1.1"]},"Peer":{"k1":{"HostName":"phone","TailscaleIPs":["100.68.77.95","fd7a:115c:a1e0::1"]},"k2":{"HostName":"v6only","TailscaleIPs":["fd7a:115c:a1e0::2"]}}}"#;
        assert_eq!(parse_tailscale_status(text), vec![("100.68.77.95".parse().unwrap(), "phone".to_string())]);
        assert!(parse_tailscale_status("not json").is_empty());
    }

    #[test]
    fn enabled_defaults_by_platform_and_can_be_set() {
        assert!(enabled_from(None, true));
        assert!(!enabled_from(None, false));
        assert!(enabled_from(Some("1"), false));
        assert!(!enabled_from(Some("0"), true));
        assert!(!enabled_from(Some("off"), true));
        assert!(enabled_from(Some("garbage"), true));
    }
}
