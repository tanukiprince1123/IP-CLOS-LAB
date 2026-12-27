"""Read-only health checks for the approved Containerlab topology."""

import argparse
import json
import os
import re
import subprocess
import time
from datetime import datetime, timezone
from ipaddress import IPv4Address, IPv4Network
from pathlib import Path
from typing import Any, Callable

import yaml

LAB = "resilient-fabric-lab"
LEAVES = ("leaf1", "leaf2")
SPINES = ("spine1", "spine2")
ROUTERS = SPINES + LEAVES
HOSTS = tuple(f"host-{tenant}{side}" for tenant in "ab" for side in (1, 2))
DOCKER = ("docker", "--host", "unix:///var/run/docker.sock")
IDS = tuple(f"HC{i:02}" for i in range(1, 13))
CODES = {"PASS": 0, "WARN": 1, "FAIL": 1, "ERROR": 2}
MAC = re.compile(r"(?:[0-9a-f]{2}:){5}[0-9a-f]{2}")


class Acquisition(ValueError):
    """The current state could not be acquired or decoded."""


class Dependency(ValueError):
    """A node must be available before this observation can run."""

    def __init__(self, role: str, status: str, check: str = "HC01"):
        self.role = role
        self.status = status
        self.check = check


def need(condition: bool, message: str) -> None:
    if not condition:
        raise Acquisition(message)


def mapping(value: Any, keys: set[str]) -> None:
    need(isinstance(value, dict) and set(value) == keys, f"required keys: {keys}")


def load_expected(path: Path) -> dict:
    """Read and validate expected topology, without permitting commands."""
    obj = yaml.safe_load(path.read_text(encoding="utf-8"))
    mapping(obj, {"schema_version", "lab_name", "routers", "links",
                  "fabric_mtu", "tenants"})
    need(type(obj["schema_version"]) is int and obj["schema_version"] == 1
         and obj["lab_name"] == LAB, "unsupported schema or lab")
    mapping(obj["routers"], set(ROUTERS))
    addresses = []
    for entry in obj["routers"].values():
        mapping(entry, {"loopback", "asn"})
        need(type(entry["loopback"]) is str, "loopback must be a string")
        IPv4Address(entry["loopback"])
        addresses.append(entry["loopback"])
        need(type(entry["asn"]) is int and 1 <= entry["asn"] <= 4294967295,
             "invalid ASN")
    need(type(obj["fabric_mtu"]) is int and 1550 <= obj["fabric_mtu"] <= 65535,
         "invalid fabric MTU")
    edges = []
    need(isinstance(obj["links"], list), "links must be a list")
    for pair in obj["links"]:
        need(isinstance(pair, list) and len(pair) == 2, "invalid link")
        for endpoint in pair:
            need(isinstance(endpoint, list) and len(endpoint) == 3,
                 "invalid endpoint")
            role, dev, ip = endpoint
            need(role in ROUTERS and dev in ("eth1", "eth2"), "unknown endpoint")
            need(type(ip) is str, "fabric IP must be a string")
            IPv4Address(ip)
            addresses.append(ip)
        (spine, sd, sip), (leaf, ld, lip) = pair
        need(spine in SPINES and leaf in LEAVES
             and sd == "eth" + leaf[-1] and ld == "eth" + spine[-1]
             and IPv4Address(lip) in IPv4Network(f"{sip}/31", strict=False),
             "invalid fabric pairing")
        edges.append((spine, leaf))
    need(sorted(edges) == sorted((spine, leaf) for spine in SPINES for leaf in LEAVES),
         "duplicate or missing fabric links")
    mapping(obj["tenants"], {"A", "B"})
    for name, expected in zip(("A", "B"), ((10010, 10, "br10", "eth3"),
                                            (10020, 20, "br20", "eth4"))):
        tenant = obj["tenants"][name]
        mapping(tenant, {"vni", "rd_suffix", "rt", "bridge", "access", "hosts"})
        vni, suffix, bridge, access = expected
        need((tenant["vni"], tenant["rd_suffix"], tenant["bridge"],
              tenant["access"], tenant["rt"])
             == (vni, suffix, bridge, access, f"65000:{vni}")
             and type(tenant["vni"]) is int and type(tenant["rd_suffix"]) is int,
             "invalid tenant binding")
        mapping(tenant["hosts"], {f"host-{name.lower()}{i}" for i in (1, 2)})
        for addr in tenant["hosts"].values():
            need(type(addr) is str and IPv4Address(addr)
                 in IPv4Network(f"192.168.{suffix}.0/24"),
                 "invalid service address")
            addresses.append(addr)
    need(len(set(addresses)) == len(addresses), "duplicate IP")
    return obj


def decode(raw: str, kind: type) -> Any:
    """Decode a command result, retaining the distinction between empty and bad."""
    value = json.loads(raw)
    need(type(value) is kind, f"expected JSON {kind.__name__}")
    return value


class Collector:
    """Bounded reads against the local Docker socket and identified nodes."""

    def __init__(self, deadline: float):
        self.deadline = deadline
        self.ids: dict[str, str] = {}

    def run(self, command: tuple[str, ...], limit: float,
            allowed: tuple[int, ...] = (0,),
            pass_fds: tuple[int, ...] = ()) -> subprocess.CompletedProcess:
        remaining = min(limit, self.deadline - time.monotonic())
        if remaining <= 0:
            raise Acquisition("overall deadline exceeded")
        try:
            result = subprocess.run(command, shell=False, capture_output=True,
                                    text=True, timeout=remaining, check=False,
                                    pass_fds=pass_fds)
        except subprocess.TimeoutExpired as exc:
            raise Acquisition(f"{command[-1]}: timeout") from exc
        need(result.returncode in allowed,
             f"{command[-1]}: exit {result.returncode}: {result.stderr.strip()[:240]}")
        return result

    def inspect(self, role: str) -> dict:
        name = f"clab-{LAB}-{role}"
        result = self.run((*DOCKER, "inspect", "--type", "container", name),
                          5, (0, 1))
        if result.returncode and re.search(
                rf"No such (?:object|container): {re.escape(name)}\s*$",
                result.stderr):
            return {"status": "missing"}
        need(result.returncode == 0, f"{role}: inspect failed: {result.stderr[:240]}")
        row, = decode(result.stdout, list)
        labels = row["Config"]["Labels"]
        need(re.fullmatch(r"[0-9a-f]{64}", row["Id"]) is not None,
             "invalid container ID")
        if not (row["Name"] == f"/{name}" and labels.get("containerlab") == LAB
                and labels.get("clab-node-name") == role
                and f"P03_NODE={role}" in row["Config"]["Env"]):
            return {"status": "wrong_identity"}
        state = row["State"]
        need(type(state["Running"]) is bool and isinstance(state["Status"], str),
             "invalid Docker state")
        if state["Running"] and state["Status"] == "running":
            self.ids[role] = row["Id"]
            return {"status": "running", "pid": state.get("Pid"),
                    "sandbox": row.get("NetworkSettings", {}).get("SandboxKey")}
        return {"status": "stopped", "docker_status": state["Status"]}

    def command(self, role: str, args: tuple[str, ...], limit: int = 5,
                allowed: tuple[int, ...] = (0,)) -> subprocess.CompletedProcess:
        return self.run((*DOCKER, "exec", self.ids[role], *args), limit, allowed)

    def linux(self, role: str, *args: str) -> list:
        return decode(self.command(role, args).stdout, list)

    def frr(self, role: str, query: str) -> dict:
        return decode(self.command(role, ("vtysh", "-c", query), 10).stdout, dict)

    def link(self, role: str, dev: str) -> dict:
        rows = self.linux(role, "ip", "-j", "-d", "link", "show")
        matches = [row for row in rows if row["ifname"] == dev]
        need(len(matches) <= 1, f"{role}/{dev}: duplicate interface")
        return matches[0] if matches else {}

    def ping(self, role: str, source: str, target: str, mtu: bool) -> bool:
        """Probe connectivity, using host iputils for the DF test."""
        args = ("-n", "-I", source, "-c", "1", "-W", "1")
        if not mtu:
            result = self.command(role, ("ping", *args, target), 5, (0, 1))
            return ping_result(result)

        started = time.monotonic()
        need(role in HOSTS, "DF probe requires a service host")
        previous_id = self.ids[role]
        state = self.inspect(role)
        pid, sandbox = state.get("pid"), state.get("sandbox")
        need(state["status"] == "running" and self.ids[role] == previous_id
             and type(pid) is int and pid > 0
             and isinstance(sandbox, str)
             and re.fullmatch(r"/(?:var/)?run/docker/netns/[0-9a-f]+", sandbox)
             is not None, f"{role}: identity or network namespace changed")
        ns_fd = os.open(f"/proc/{pid}/ns/net", os.O_RDONLY)
        try:
            need(os.path.samestat(os.fstat(ns_fd), os.stat(sandbox))
                 and not os.path.samestat(os.fstat(ns_fd), os.stat("/proc/self/ns/net")),
                 f"{role}: unexpected network namespace")
            # The descriptor pins the verified namespace through process startup.
            command = ("/usr/bin/nsenter", f"--net=/proc/self/fd/{ns_fd}", "--",
                       "/usr/bin/ping", "-4", *args, "-M", "do", "-s", "1472", target)
            result = self.run(command, 5 - (time.monotonic() - started), (0, 1),
                              pass_fds=(ns_fd,))
        finally:
            os.close(ns_fd)
        return ping_result(result)


def ping_result(result: subprocess.CompletedProcess) -> bool:
    """Distinguish a failed probe from failure to execute the Ping command."""
    match = re.search(r"(\d+) packets transmitted, (\d+) (?:packets )?received",
                      result.stdout)
    if result.returncode == 0 and match and tuple(map(int, match.groups())) == (1, 1):
        return True
    if result.returncode == 1 and match and tuple(map(int, match.groups())) == (1, 0):
        return False
    raise Acquisition(f"Ping exit {result.returncode}: "
                      f"{(result.stderr.strip() or result.stdout.strip())[:240]}")


def expand_hops(route: dict, objects: list) -> set[tuple[str, str]]:
    """Resolve kernel nexthop IDs, checking inline and referenced routes agree."""
    index = {obj["id"]: obj for obj in objects}
    need(len(index) == len(objects), "duplicate nexthop ID")

    def resolve(entry: dict, seen: frozenset[int]) -> set[tuple[str, str]]:
        if "group" in entry:
            return set().union(*(resolve({"nhid": row["id"]}, seen)
                                 for row in entry["group"]))
        if "nhid" in entry:
            key = entry["nhid"]
            need(key not in seen and key in index, "unresolved or cyclic nexthop")
            return resolve(index[key], seen | {key})
        if entry.get("blackhole") or {"dead", "linkdown"} & set(entry.get("flags", [])):
            return {("<unusable>", entry.get("dev", ""))}
        return {(str(IPv4Address(entry["gateway"])), entry["dev"])}

    inline = route.get("nexthops")
    if "nhid" not in route and inline is not None:
        return set().union(*(resolve(row, frozenset()) for row in inline))
    actual = resolve(route, frozenset())
    if inline is not None:
        need(actual == set().union(*(resolve(row, frozenset()) for row in inline)),
             "inline and nexthop object disagree")
    return actual


def fib(collector: Collector, role: str, prefix: str) -> set[tuple[str, str]]:
    args = ("ip", "-j", "-4", "route", "show", "table", "main", "exact", prefix)
    for _ in range(2):
        before = collector.linux(role, *args)
        objects = collector.linux(role, "ip", "-j", "nexthop", "show")
        if (before == collector.linux(role, *args)
                and objects == collector.linux(role, "ip", "-j", "nexthop", "show")):
            if not before:
                return set()
            if len(before) != 1 or before[0]["protocol"] != "bgp":
                return {("<unexpected route>", "")}
            return expand_hops(before[0], objects)
    raise Acquisition("FIB/nexthop changed during collection")


def result(key: str, expected: Any, actual: Any,
           status: str | None, reason: str, dependencies: list[str] | None = None) -> dict:
    return {"id": key, "status": status, "expected": expected, "actual": actual,
            "reason": reason, "dependencies": dependencies or []}


def tcp_endpoints(raw: str) -> list[tuple[str, str]]:
    """Return local and remote BGP socket addresses, preserving duplicates."""
    endpoints = []
    for line in raw.splitlines():
        local, peer = line.split()[-2:]
        if not (local.endswith(":179") or peer.endswith(":179")):
            continue
        endpoints.append(tuple(
            str(IPv4Address(value.rsplit(":", 1)[0]
                            .removeprefix("[::ffff:").rstrip("]")))
            for value in (local, peer)
        ))
    return sorted(endpoints)


def parse_vni_routes(obj: dict, route_type: int) -> dict[str, list[dict]]:
    """Normalize per-VNI FRR routes and distinguish empty output from malformed."""
    count = obj.get("numPrefix")
    if "routes" in obj:
        obj = obj["routes"]
    need(type(obj) is dict, "invalid EVPN route table")
    routes = {}
    for prefix, entry in obj.items():
        if prefix.startswith(f"[{route_type}]:"):
            need(entry["prefix"] == prefix and isinstance(entry["paths"], list),
                 "invalid EVPN prefix or paths")
            paths = [path for group in entry["paths"] for path in group]
            need(all(type(path["valid"]) is bool and path["routeType"] == route_type
                     for path in paths), "invalid EVPN path")
            routes[prefix] = [path for path in paths if path["valid"]]
    count = obj.get("numPrefix", count)
    need((type(count) is int and count == len(routes)) or
         (count is None and bool(routes)), "missing or inconsistent EVPN count")
    return routes


def rd_routes(obj: dict) -> dict[str, set[str]]:
    """Read RD-scoped NLRIs from the global EVPN table."""
    table = obj.get("routeDistinguishers", obj.get("routes", obj))
    need(isinstance(table, dict), "invalid RD table")
    rows = {}
    for rd, value in table.items():
        if re.fullmatch(r"\d+\.\d+\.\d+\.\d+:\d+", rd):
            need(isinstance(value, dict), f"invalid RD {rd}")
            prefixes = value.get("routes", value)
            need(isinstance(prefixes, dict), f"invalid RD routes {rd}")
            rows[rd] = {key for key in prefixes if re.match(r"^\[[23]\]:", key)}
    need(bool(rows) or any(type(table.get(k)) is int and table[k] == 0
                           for k in ("numPrefix", "totalPrefix", "numRoutes")),
         "unrecognized global EVPN table")
    return rows


class Validator:
    """Track observations and apply independent checks even after a failure."""

    def __init__(self, expected: dict, collector: Collector):
        self.expected = expected
        self.collector = collector
        self.nodes: dict[str, str] = {}
        self.links: dict[int, bool] = {}
        self.macs: dict[str, str] = {}
        self.items: dict[str, list[dict]] = {key: [] for key in IDS}

    def add(self, key: str, subject: str, expected: Any,
            observe: Callable[[], Any],
            judge: Callable[[Any], str] | None = None) -> None:
        """Evaluate one observation and retain a reason for every outcome."""
        started = time.monotonic()
        actual = None
        dependencies = None
        try:
            actual = observe()
            status = judge(actual) if judge else ("PASS" if actual == expected else "FAIL")
            reason = {"PASS": "期待値に一致", "WARN": "冗長性低下",
                      "FAIL": "期待値に不一致", "ERROR": "状態を取得できない"}[status]
        except Dependency as exc:
            status = None
            reason = f"{exc.role}: {exc.status} のため未評価"
            dependencies = [exc.check]
        except (ValueError, KeyError, TypeError, IndexError, OSError, AttributeError) as exc:
            status, reason = "ERROR", f"{type(exc).__name__}: {exc}"
        self.items[key].append({"subject": subject, "status": status,
                                "expected": expected, "actual": actual,
                                "reason": reason, "dependencies": dependencies or [],
                                "duration_ms": round((time.monotonic() - started) * 1000, 3)})

    def require_role(self, role: str) -> None:
        if self.nodes[role] != "running":
            raise Dependency(role, self.nodes[role])

    def inspect(self, role: str) -> str:
        self.nodes[role] = "unknown"
        self.nodes[role] = self.collector.inspect(role)["status"]
        return self.nodes[role]

    def edge(self, index: int, pair: list) -> str:
        absent = [role for role, _, _ in pair if self.nodes[role] != "running"]
        if absent:
            if absent == ["spine1"] and self.nodes["spine1"] == "stopped":
                self.links[index] = False
            self.require_role(absent[0])
        entries = {}
        for role, dev, ip in pair:
            link = self.collector.link(role, dev)
            if not link:
                return "invalid"
            addresses = self.collector.linux(
                role, "ip", "-j", "-4", "addr", "show", "dev", dev)
            addr, = addresses
            if (link["mtu"] != self.expected["fabric_mtu"]
                    or link["linkinfo"]["info_kind"] != "veth"
                    or {(a["local"], a["prefixlen"]) for a in addr["addr_info"]}
                    != {(ip, 31)}):
                return "invalid"
            entries[role] = link
        first, second = (entries[role] for role, _, _ in pair)
        # A veth can disappear from its peer namespace when the spine stops.
        if (first["ifindex"] != second["link_index"]
                or second["ifindex"] != first["link_index"]):
            return "invalid"
        active = all({"UP", "LOWER_UP"} <= set(link["flags"])
                     for link in (first, second))
        self.links[index] = active
        return "up" if active else "down"

    def peer_edges(self, role: str) -> list[tuple[int, list, list]]:
        return [(i, own, other)
                for i, pair in enumerate(self.expected["links"])
                for own, other in (pair, pair[::-1]) if own[0] == role]

    def bgp(self, role: str, af: str, field: str) -> dict:
        self.require_role(role)
        command = self.collector.frr(role, f"show bgp {af} summary json")
        data = command.get(field, command)
        peers = data["peers"]
        need(type(peers) is dict, "invalid peer table")
        states = {}
        for peer, row in peers.items():
            need(type(row["state"]) is str and type(row["remoteAs"]) is int,
                 f"{peer}: invalid peer fields")
            if row["state"] == "Established":
                need(type(row["pfxRcd"]) is int, f"{peer}: invalid prefix count")
            states[peer] = [row["state"], row["remoteAs"], row.get("pfxRcd")]
        tcp = (tcp_endpoints(self.collector.command(
            role, ("ss", "-Htn", "state", "established")).stdout)
            if field == "ipv4Unicast" else None)
        return {"peers": states, "tcp_endpoints": tcp}

    def check_bgp(self, role: str, fields: dict, check_tcp: bool) -> str:
        edges = self.peer_edges(role)
        wanted = {peer[2]: self.expected["routers"][peer[0]]["asn"]
                  for _, _, peer in edges}
        peers = fields["peers"]
        if set(peers) - set(wanted):
            return "FAIL"
        required = {peer[2] for index, _, peer in edges
                    if self.links.get(index) is not False}
        established = {ip for ip, (state, _, _) in peers.items() if state == "Established"}
        expected_empty = {
            peer[2] for _, _, peer in edges
            if not check_tcp and role in LEAVES and any(
                self.links.get(i) is False and target[0] == self.remote(role)
                for i, _, target in self.peer_edges(peer[0]))
        }
        if (established != required or any(
                asn != wanted[ip] or (state == "Established"
                                      and (count < 0 or (count == 0) != (ip in expected_empty)))
                for ip, (state, asn, count) in peers.items())):
            return "FAIL"
        if check_tcp:
            tcp = sorted((own[2], peer[2]) for _, own, peer in edges if peer[2] in required)
            if fields["tcp_endpoints"] != tcp:
                return "FAIL"
        return "WARN" if required != set(wanted) else "PASS"

    def probe(self, role: str, source: str, target: str, dest: str,
              service: bool = False, mtu: bool = False) -> bool:
        self.require_role(role)
        if not service and dest == "spine1" and self.nodes[dest] == "stopped":
            self.require_role(dest)
        if service:
            link = self.collector.link(role, "eth1")
            if not link or not {"UP", "LOWER_UP"} <= set(link["flags"]):
                return False
            route = self.collector.command(
                role, ("ip", "-j", "-4", "route", "get", target, "from", source),
                5, (0, 2))
            if route.returncode == 2 and "Network is unreachable" in route.stderr:
                return False
            need(route.returncode == 0, f"route lookup: {route.stderr[:240]}")
            row, = decode(route.stdout, list)
            if row["dev"] != "eth1" or row.get("gateway"):
                return False
        else:
            # Require a fabric lookup; do not let a default management route pass.
            prefix = target + "/32"
            rows = self.collector.linux(role, "ip", "-j", "-4", "route", "show",
                                        "table", "main", "exact", prefix)
            if not rows and any(peer[0] == dest and self.links.get(i) is False
                                for i, _, peer in self.peer_edges(role)):
                raise Dependency(dest, "Fabric隣接リンク停止", "HC02")
            if not rows or any(row["protocol"] != "bgp" for row in rows):
                return False
        return self.collector.ping(role, source, target, mtu)

    def ecmp(self, role: str, target: str) -> list[list[str]]:
        self.require_role(role)
        return [list(hop) for hop in sorted(fib(self.collector, role, target + "/32"))]

    def mac(self, host: str) -> str:
        self.require_role(host)
        if host not in self.macs:
            link = self.collector.link(host, "eth1")
            need(bool(link), f"{host}: service interface missing")
            address = link["address"].lower()
            need(MAC.fullmatch(address) is not None, "invalid service MAC")
            self.macs[host] = address
        return self.macs[host]

    def remote(self, role: str) -> str:
        return LEAVES[1 - LEAVES.index(role)]

    def evpn(self, role: str, tenant: dict, table: dict) -> dict:
        self.require_role(role)
        vni = tenant["vni"]
        queries = {
            2: f"show bgp vni {vni} type 2 mac json",
            3: f"show bgp l2vpn evpn route vni {vni} type 3 json",
        }
        expected = {}
        for host in tenant["hosts"]:
            leaf = "leaf" + host[-1]
            ip = self.expected["routers"][leaf]["loopback"]
            rd = f"{ip}:{tenant['rd_suffix']}"
            expected[f"[2]:[0]:[48]:[{self.mac(host)}]"] = (ip, rd)
            expected[f"[3]:[0]:[32]:[{ip}]"] = (ip, rd)

        actual = {}
        for route_type, command in queries.items():
            rows = parse_vni_routes(self.collector.frr(role, command), route_type)
            for prefix, paths in rows.items():
                ip, rd = expected.get(prefix, ("", ""))
                actual[prefix] = {
                    "next_hops": sorted({hop["ip"] for path in paths
                                         for hop in path["nexthops"]}),
                    "rt_matches": bool(paths) and all(
                        {word[3:] for word in path["extendedCommunity"]["string"].split()
                         if word.startswith("RT:")} == {tenant["rt"]} for path in paths),
                    "rd_matches": {key for key, prefixes in table.items()
                                   if prefix in prefixes and
                                   (route_type == 2 or key.endswith(f":{tenant['rd_suffix']}"))}
                    == {rd},
                }
        wanted = {prefix: {"next_hops": [ip], "rt_matches": True, "rd_matches": True}
                  for prefix, (ip, _) in expected.items()}
        return {"matches": actual == wanted, "routes": actual}

    def fdb(self, role: str, tenant: dict) -> dict:
        self.require_role(role)
        dev = f"vxlan{tenant['vni']}"
        links = self.collector.linux(role, "ip", "-j", "-d", "link", "show")
        bridge = next((row for row in links if row["ifname"] == tenant["bridge"]), {})
        access = next((row for row in links if row["ifname"] == tenant["access"]), {})
        vxlan = next((row for row in links if row["ifname"] == dev), {})
        local = self.expected["routers"][role]["loopback"]
        remote = self.expected["routers"][self.remote(role)]["loopback"]
        local_host, = (host for host in tenant["hosts"] if host[-1] == role[-1])
        self.require_role(local_host)
        host_link = self.collector.link(local_host, "eth1")
        config = vxlan.get("linkinfo", {}).get("info_data", {})
        ports = {row["ifname"] for row in links if row.get("master") == tenant["bridge"]}
        layout = (bridge.get("linkinfo", {}).get("info_kind") == "bridge"
                  and vxlan.get("linkinfo", {}).get("info_kind") == "vxlan"
                  and access.get("master") == tenant["bridge"]
                  and ports == {tenant["access"], dev}
                  and config.get("id") == tenant["vni"] and config.get("local") == local
                  and config.get("learning") is False and config.get("port") == 4789
                  and not config.get("remote") and not config.get("group")
                  and all(row.get("mtu") == 1500 for row in (bridge, vxlan, access, host_link))
                  and bool(host_link) and host_link["ifindex"] == access.get("link_index")
                  and host_link["link_index"] == access.get("ifindex"))
        if not bridge or not vxlan:
            return {"layout": False, "macs": False, "her": False, "cross_tenant": None}
        bridge_rows = self.collector.linux(
            role, "bridge", "-j", "fdb", "show", "br", tenant["bridge"])
        tunnel_rows = self.collector.linux(role, "bridge", "-j", "fdb", "show", "dev", dev)
        all_macs = {row["mac"].lower() for row in bridge_rows + tunnel_rows}
        wanted = {self.mac(host): host for host in tenant["hosts"]}
        local_mac, = (mac for mac, host in wanted.items() if host[-1] == role[-1])
        remote_mac, = (mac for mac, host in wanted.items() if host[-1] != role[-1])
        remote_macs = {(row["mac"].lower(), row["dst"])
                       for row in tunnel_rows if "dst" in row and
                       row["mac"] != "00:00:00:00:00:00"}
        learned = {row["mac"].lower() for row in bridge_rows
                   if row.get("ifname") == tenant["access"]
                   and row.get("state") != "permanent"}
        external = {row["mac"].lower() for row in bridge_rows
                    if row.get("ifname") == dev and row.get("master") == tenant["bridge"]
                    and "extern_learn" in row.get("flags", [])}
        flood = {row["dst"] for row in tunnel_rows
                 if row["mac"] == "00:00:00:00:00:00" and "self" in row.get("flags", [])}
        other_hosts = set(HOSTS) - set(tenant["hosts"])
        return {"layout": layout,
                "macs": learned == {local_mac} and external == {remote_mac}
                and remote_macs == {(remote_mac, remote)}
                and any(row["mac"].lower() == remote_mac and row.get("dst") == remote
                        and {"self", "extern_learn"} <= set(row.get("flags", []))
                        for row in tunnel_rows),
                "her": flood == {remote},
                "cross_tenant": bool(all_macs & {self.mac(host) for host in other_hosts}),
                "local_macs": sorted(learned), "external_macs": sorted(external),
                "tunnel_macs": sorted(remote_macs), "flood_vteps": sorted(flood)}

    def isolation(self, role: str, tenant: dict, state: dict) -> bool:
        self.require_role(role)
        cfg = self.collector.command(role, ("vtysh", "-c", "show running-config"), 10)
        sections = re.split(r"(?m)^\s*vni\s+(\d+)\s*$", cfg.stdout)
        matches = [block for vni, block in zip(sections[1::2], sections[2::2])
                   if vni == str(tenant["vni"])]
        if len(matches) != 1:
            return False
        block = matches[0].split("exit-vni", 1)[0]
        targets = set(re.findall(r"(?m)^\s*route-target (import|export) (\S+)\s*$", block))
        return (state["layout"] and state["cross_tenant"] is False
                and targets == {(direction, tenant["rt"]) for direction in ("import", "export")})

    def run(self) -> list[dict]:
        routers = self.expected["routers"]
        for role in (*ROUTERS, *HOSTS):
            self.add("HC01", role, "running", lambda: self.inspect(role),
                     lambda state: "PASS" if state == "running" else
                     "WARN" if role == "spine1" and state == "stopped" else "FAIL")
        for index, pair in enumerate(self.expected["links"]):
            self.add("HC02", f"F{index + 1:02}", "up", lambda: self.edge(index, pair),
                     lambda state: "PASS" if state == "up" else
                     "WARN" if state == "down" and index == 0 else "FAIL")
        for role in ROUTERS:
            neighbors = {peer[2]: routers[peer[0]]["asn"]
                         for _, _, peer in self.peer_edges(role)}
            for key, af, field in (("HC03", "ipv4 unicast", "ipv4Unicast"),
                                   ("HC06", "l2vpn evpn", "l2VpnEvpn")):
                self.add(key, role, {"established": neighbors},
                         lambda: self.bgp(role, af, field),
                         lambda state: self.check_bgp(role, state, key == "HC03"))
            for dest in ROUTERS:
                if dest != role and not (dest in SPINES and role in SPINES):
                    self.add("HC04", f"{role}->{dest}", True,
                             lambda: self.probe(role, routers[role]["loopback"],
                                                routers[dest]["loopback"], dest))
        for role in LEAVES:
            edges = self.peer_edges(role)
            nominal = sorted([peer[2], own[1]] for _, own, peer in edges)
            remaining = sorted(
                [peer[2], own[1]] for _, own, peer in edges
                if all(self.links.get(i) is not False
                       for i, _, _ in self.peer_edges(peer[0]))
            )
            self.add("HC05", role, nominal,
                     lambda: self.ecmp(role, routers[self.remote(role)]["loopback"]),
                     lambda actual: "PASS" if actual == nominal == remaining else
                     "WARN" if actual and actual == remaining else "FAIL")
        # Warm the service MAC learning with the same probes used for HC09/10.
        for name, tenant in self.expected["tenants"].items():
            hosts = sorted(tenant["hosts"])
            for role, dest in (hosts, hosts[::-1]):
                for key, mtu in (("HC09" if name == "A" else "HC10", False),
                                 ("HC12", True)):
                    self.add(key, f"{role}->{dest}", True,
                             lambda: self.probe(role, tenant["hosts"][role],
                                                tenant["hosts"][dest], dest,
                                                service=True, mtu=mtu))
        for role in LEAVES:
            table = None
            try:
                self.require_role(role)
                table = rd_routes(self.collector.frr(role, "show bgp l2vpn evpn route json"))
            except (ValueError, KeyError, TypeError, OSError) as exc:
                table = exc
            for tenant in self.expected["tenants"].values():
                subject = f"{role}/VNI{tenant['vni']}"

                def overlay() -> dict:
                    if isinstance(table, Exception):
                        raise table
                    return self.evpn(role, tenant, table)

                self.add("HC07", subject, {"RT": tenant["rt"], "types": [2, 3]},
                         overlay, lambda value: "PASS" if value["matches"] else "FAIL")
                self.add("HC08", subject, {"layout": True, "macs": True, "her": True},
                         lambda: self.fdb(role, tenant),
                         lambda value: "PASS" if all(value[k] for k in
                                                     ("layout", "macs", "her")) else "FAIL")
                captured = self.items["HC08"][-1]

                def isolation() -> bool:
                    if captured["status"] is None:
                        self.require_role(role)
                        for host in HOSTS:
                            self.require_role(host)
                        raise Acquisition("HC08 unavailable")
                    if captured["status"] == "ERROR":
                        raise Acquisition("HC08 acquisition failed")
                    return self.isolation(role, tenant, captured["actual"])

                self.add("HC11", subject, True, isolation)
        return [aggregate(key, self.items[key]) for key in IDS]


def aggregate(key: str, observations: list[dict]) -> dict:
    statuses = {row["status"] for row in observations}
    status = next((s for s in ("ERROR", "FAIL", "WARN") if s in statuses), None)
    if status is None and statuses == {"PASS"}:
        status = "PASS"
    dependencies = sorted({dep for row in observations for dep in row["dependencies"]})
    return {**result(key, [row["expected"] for row in observations], observations,
                     status, "各観測の判定と理由を参照", dependencies),
            "target": [row["subject"] for row in observations],
            "duration_ms": round(sum(row["duration_ms"] for row in observations), 3)}


def summarize(items: list[dict]) -> str:
    """Return the highest severity and prevent a PASS with skipped checks."""
    statuses = {item["status"] for item in items}
    if "ERROR" in statuses:
        return "ERROR"
    if "FAIL" in statuses:
        return "FAIL"
    if "WARN" in statuses or None in statuses or not items:
        return "WARN"
    return "PASS"


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--expected", type=Path,
                        default=Path(__file__).resolve().parents[1] / "expected-state.yml")
    parser.add_argument("--json-out", type=Path)
    args = parser.parse_args()
    started = time.monotonic()
    timestamp = datetime.now(timezone.utc).isoformat()
    try:
        expected = load_expected(args.expected)
        items = Validator(expected, Collector(started + 120)).run()
    except (ValueError, KeyError, TypeError, OSError, yaml.YAMLError) as exc:
        items = [result("SETUP", "valid expected-state.yml", None, "ERROR", str(exc))]
        items.extend(result(key, None, None, None, "期待値の初期化に失敗", ["SETUP"])
                     for key in IDS)
    if time.monotonic() >= started + 120:
        items.append(result("DEADLINE", 120, None, "ERROR", "全体の取得期限に到達"))
    overall = summarize(items)
    report = {"schema_version": 1, "timestamp": timestamp, "lab_name": LAB,
              "overall": overall, "exit_code": CODES[overall],
              "duration_ms": round((time.monotonic() - started) * 1000, 3),
              "checks": items}
    if args.json_out:
        try:
            with args.json_out.open("x", encoding="utf-8") as output:
                json.dump(report, output, ensure_ascii=False, indent=2)
                output.write("\n")
        except OSError as exc:
            overall = "ERROR"
            print(f"JSON出力 ERROR: {exc}")
    for item in items:
        print(f"{item['id']} {item['status'] or '未評価'} {item['reason']}")
        for observation in item["actual"] or []:
            if observation["status"] != "PASS":
                print(f"  {observation['subject']}: "
                      f"{observation['status'] or '未評価'} {observation['reason']}")
    print(f"{LAB}: {overall} (exit {CODES[overall]})")
    return CODES[overall]


if __name__ == "__main__":
    raise SystemExit(main())
