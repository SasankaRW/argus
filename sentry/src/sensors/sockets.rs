//! Listening ports and live connections, each with the program that owns it.

use std::collections::HashMap;

use netstat2::{get_sockets_info, AddressFamilyFlags, ProtocolFlags, ProtocolSocketInfo, TcpState};
use sysinfo::{ProcessRefreshKind, ProcessesToUpdate, System, UpdateKind, Users};

use crate::report::{Connection, Listener};

struct Owner {
    program: String,
    path: String,
    user: String,
}

fn owners() -> HashMap<u32, Owner> {
    let Ok(mut sys) = System::new() else {
        return HashMap::new(); // no process list: the ports are still reported, without their programs
    };
    sys.refresh_processes_specifics(
        ProcessesToUpdate::All,
        true,
        ProcessRefreshKind::nothing().with_exe(UpdateKind::OnlyIfNotSet).with_user(UpdateKind::OnlyIfNotSet),
    );
    let users = Users::new_with_refreshed_list().ok(); // no user list: programs without their user
    sys.processes()
        .iter()
        .map(|(pid, p)| {
            let user = p
                .user_id()
                .and_then(|u| users.as_ref().and_then(|us| us.get_user_by_id(u)))
                .map(|u| u.name().to_string())
                .unwrap_or_default();
            let program = p.name().to_string_lossy().trim_end_matches(".exe").to_string();
            let path = p.exe().map(|e| e.display().to_string()).unwrap_or_default();
            (pid.as_u32(), Owner { program, path, user })
        })
        .collect()
}

pub fn collect() -> Result<(Vec<Listener>, Vec<Connection>), String> {
    let sockets = get_sockets_info(
        AddressFamilyFlags::IPV4 | AddressFamilyFlags::IPV6,
        ProtocolFlags::TCP | ProtocolFlags::UDP,
    )
    .map_err(|e| format!("sockets: {e}"))?;
    let who = owners();
    let mut listening = Vec::new();
    let mut connections = Vec::new();
    for s in sockets {
        let pid = s.associated_pids.first().copied();
        let (program, path, user) = pid
            .and_then(|p| who.get(&p))
            .map(|o| (o.program.clone(), o.path.clone(), o.user.clone()))
            .unwrap_or_default();
        match s.protocol_socket_info {
            ProtocolSocketInfo::Tcp(t) => {
                if t.state == TcpState::Listen {
                    listening.push(Listener {
                        proto: "tcp".into(), addr: t.local_addr.to_string(), port: t.local_port, pid, program, path,
                        user,
                    });
                } else if t.state == TcpState::Established {
                    connections.push(Connection {
                        proto: "tcp".into(),
                        local: format!("{}:{}", t.local_addr, t.local_port),
                        remote: format!("{}:{}", t.remote_addr, t.remote_port),
                        pid, program, state: "established".into(),
                    });
                }
            }
            ProtocolSocketInfo::Udp(u) => listening.push(Listener {
                proto: "udp".into(), addr: u.local_addr.to_string(), port: u.local_port, pid, program, path, user,
            }),
        }
    }
    listening.sort_by(|a, b| (a.port, &a.proto, &a.addr).cmp(&(b.port, &b.proto, &b.addr)));
    listening.dedup_by(|a, b| a.port == b.port && a.proto == b.proto && a.addr == b.addr && a.pid == b.pid);
    Ok((listening, connections))
}
