//! The host firewall: Windows Defender Firewall profiles, or ufw / nftables on Linux.

use std::process::Command;

use crate::report::Firewall;

/// `netsh advfirewall show allprofiles state`: "Domain Profile Settings:" ... "State   ON".
pub fn parse_netsh_profiles(text: &str) -> Firewall {
    let mut fw = Firewall { source: "netsh".into(), ..Default::default() };
    let mut current: Option<String> = None;
    for line in text.lines() {
        let l = line.trim();
        let low = l.to_lowercase();
        if low.ends_with("profile settings:") {
            current = low.split_whitespace().next().map(|s| s.to_string());
        } else if low.starts_with("state") {
            if let Some(p) = current.take() {
                fw.profiles.insert(p, low.split_whitespace().last() == Some("on"));
            }
        }
    }
    if !fw.profiles.is_empty() {
        fw.enabled = Some(fw.profiles.values().all(|on| *on));
    }
    fw
}

/// `ufw status verbose`: "Status: active" / "Status: inactive".
pub fn parse_ufw_status(text: &str) -> Option<bool> {
    text.lines().find_map(|l| {
        let l = l.trim().to_lowercase();
        l.strip_prefix("status:").map(|s| s.trim() == "active")
    })
}

fn run(cmd: &str, args: &[&str]) -> Result<String, String> {
    let out = Command::new(cmd).args(args).output().map_err(|e| format!("{cmd}: {e}"))?;
    if !out.status.success() {
        return Err(format!("{cmd}: {}", String::from_utf8_lossy(&out.stderr).trim()));
    }
    Ok(String::from_utf8_lossy(&out.stdout).to_string())
}

pub fn collect() -> Result<Firewall, String> {
    if cfg!(windows) {
        let fw = parse_netsh_profiles(&run("netsh", &["advfirewall", "show", "allprofiles", "state"])?);
        if fw.profiles.is_empty() {
            return Err("firewall: netsh gave no profiles".into());
        }
        return Ok(fw);
    }
    let mut fw = Firewall::default();
    match run("ufw", &["status", "verbose"]) {
        Ok(text) => {
            fw.source = "ufw".into();
            fw.enabled = parse_ufw_status(&text);
            if let Some(on) = fw.enabled {
                fw.profiles.insert("ufw".into(), on);
            }
        }
        Err(ufw_err) => {
            let rules = run("nft", &["list", "ruleset"]).map_err(|e| format!("firewall: {ufw_err}; {e}"))?;
            fw.source = "nftables".into();
            let has_rules = rules.lines().any(|l| l.trim_start().starts_with("chain"));
            fw.enabled = Some(has_rules);
            fw.profiles.insert("nftables".into(), has_rules);
        }
    }
    Ok(fw)
}

#[cfg(test)]
mod tests {
    use super::*;

    const NETSH: &str = "\r\nDomain Profile Settings: \r\n----------------------------------------------------------------------\r\nState                                 ON\r\n\r\nPrivate Profile Settings: \r\n----------------------------------------------------------------------\r\nState                                 ON\r\n\r\nPublic Profile Settings: \r\n----------------------------------------------------------------------\r\nState                                 OFF\r\nOk.\r\n";

    #[test]
    fn parse_netsh_profiles_reads_each_profile() {
        let fw = parse_netsh_profiles(NETSH);
        assert_eq!(fw.profiles.get("domain"), Some(&true));
        assert_eq!(fw.profiles.get("private"), Some(&true));
        assert_eq!(fw.profiles.get("public"), Some(&false));
        assert_eq!(fw.enabled, Some(false));
    }

    #[test]
    fn parse_ufw_status_reads_active_and_inactive() {
        assert_eq!(parse_ufw_status("Status: inactive\n"), Some(false));
        assert_eq!(parse_ufw_status("Status: active\nLogging: on (low)\n"), Some(true));
        assert_eq!(parse_ufw_status("ERROR: You need to be root\n"), None);
    }
}
