"""Offline Validator regression tests grouped by the 22 DD05 cases."""

import importlib.util
import json
import socket
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

import pytest


ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location("validate", ROOT / "scripts/validate.py")
v = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(v)
EXPECTED = ROOT / "expected-state.yml"
SAMPLE = Path(__file__).with_name("fixtures") / "p06-baseline.json"
LEAF = "leaf1"
TARGET = "10.255.0.12/32"


@pytest.fixture(autouse=True)
def guard_subprocess(monkeypatch):
    """Fail a test if a production command bypasses the test double."""
    def forbidden(*args, **kwargs):
        pytest.fail(f"Unmocked subprocess: {args!r}")

    monkeypatch.setattr(subprocess, "Popen", forbidden)
    monkeypatch.setattr(subprocess, "run", forbidden)
    monkeypatch.setattr(socket.socket, "connect", forbidden)
    monkeypatch.setattr(socket.socket, "connect_ex", forbidden)


class Replay:
    """Read minimal P06 fields and synthesize the other collector responses."""

    def __init__(self, expected):
        self.expected = expected
        data = json.loads(SAMPLE.read_text())
        self.routers = data["routers"]
        self.macs = data["macs"]
        self.links = {role: {} for role in (*v.ROUTERS, *v.HOSTS)}
        self.addresses = {}
        self.stopped = set()
        self.errors = set()
        self.unreachable = set()
        self.fdb_rows = {}
        self.make_links()

    def make_links(self):
        for index, pair in enumerate(self.expected["links"], 10):
            for side, (role, dev, ip) in enumerate(pair):
                self.links[role][dev] = {
                    "ifname": dev, "flags": ["UP", "LOWER_UP"],
                    "ifindex": index * 2 + side, "link_index": index * 2 + 1 - side,
                    "mtu": 1600, "linkinfo": {"info_kind": "veth"},
                }
                self.addresses[role, dev] = [{"addr_info": [{"local": ip, "prefixlen": 31}]}]
        for tenant in self.expected["tenants"].values():
            for host in tenant["hosts"]:
                self.make_access(tenant, host)

    def make_access(self, tenant, host):
        role = f"leaf{host[-1]}"
        dev, bridge = tenant["access"], tenant["bridge"]
        vni = tenant["vni"]
        tunnel = f"vxlan{vni}"
        index = vni * 2 + int(host[-1]) * 2
        self.links[host]["eth1"] = {
            "ifname": "eth1", "flags": ["UP", "LOWER_UP"], "mtu": 1500,
            "ifindex": index, "link_index": index + 1, "address": self.macs[host],
        }
        self.links[role].update({
            bridge: {"ifname": bridge, "mtu": 1500, "linkinfo": {"info_kind": "bridge"}},
            dev: {"ifname": dev, "mtu": 1500, "master": bridge,
                  "ifindex": index + 1, "link_index": index},
            tunnel: {"ifname": tunnel, "mtu": 1500, "master": bridge,
                     "linkinfo": {"info_kind": "vxlan", "info_data": {
                         "id": vni, "local": self.expected["routers"][role]["loopback"],
                         "learning": False, "port": 4789}}},
        })
        tunnel_rows = self.routers[role][f"{vni}-fdb"]
        self.fdb_rows[role, tunnel] = tunnel_rows
        self.fdb_rows[role, bridge] = [
            {"mac": self.macs[host], "ifname": dev},
            *[dict(row, ifname=tunnel) for row in tunnel_rows],
        ]

    def fault(self):
        """Synthesize F01 loss while retaining the P06-approved spare paths."""
        pair = self.expected["links"][0]
        for local, remote in (pair, pair[::-1]):
            role, dev, _ = local
            peer = remote[2]
            self.links[role][dev]["flags"] = []
            for family in ("ipv4", "evpn"):
                self.routers[role][family]["peers"][peer]["state"] = "Active"
            tcp = self.routers[role]["tcp"]
            self.routers[role]["tcp"] = "\n".join(
                line for line in tcp.splitlines() if f"{peer}:" not in line
            )
        self.routers["leaf2"]["evpn"]["peers"]["10.0.0.2"]["pfxRcd"] = 0
        for role, gateway in (("leaf1", "10.0.0.4"), ("leaf2", "10.0.0.6")):
            self.routers[role]["fib"] = [{"protocol": "bgp", "gateway": gateway, "dev": "eth2"}]
        self.unreachable.update({("leaf1", "10.255.0.1/32"), ("spine1", "10.255.0.11/32")})

    def inspect(self, role):
        if role in self.errors:
            raise v.Acquisition(f"{role}: timeout")
        return {"status": "stopped" if role in self.stopped else "running"}

    def link(self, role, dev):
        return self.links[role].get(dev, {})

    def frr(self, role, query):
        known = {
            "show bgp ipv4 unicast summary json": "ipv4",
            "show bgp l2vpn evpn summary json": "evpn",
            "show bgp l2vpn evpn route json": "rd",
        }
        for vni in (10010, 10020):
            known[f"show bgp vni {vni} type 2 mac json"] = f"{vni}-type2"
            known[f"show bgp l2vpn evpn route vni {vni} type 3 json"] = f"{vni}-type3"
        return self.routers[role][known[query]]

    def command(self, role, args, *limits):
        if args == ("ss", "-Htn", "state", "established"):
            return SimpleNamespace(stdout=self.routers[role]["tcp"])
        if args == ("vtysh", "-c", "show running-config"):
            return SimpleNamespace(stdout=(ROOT / "configs" / role / "frr.conf").read_text())
        assert args[:5] == ("ip", "-j", "-4", "route", "get")
        return subprocess.CompletedProcess(args, 0, '[{"dev":"eth1"}]', "")

    def linux(self, role, *args):
        if args == ("ip", "-j", "-d", "link", "show"):
            return list(self.links[role].values())
        if args[:3] == ("bridge", "-j", "fdb"):
            return self.fdb_rows[role, args[-1]]
        if args == ("ip", "-j", "nexthop", "show"):
            return self.routers[role]["nh"]
        if args[:4] == ("ip", "-j", "-4", "addr"):
            return self.addresses[role, args[-1]]
        assert args[:4] == ("ip", "-j", "-4", "route")
        target = args[-1]
        if (role, target) in self.unreachable:
            return []
        if (role, target) in {("leaf1", TARGET), ("leaf2", "10.255.0.11/32")}:
            return self.routers[role]["fib"]
        return [{"protocol": "bgp"}]

    def ping(self, role, source, target, mtu):
        return role != "host-a2" or (role, target) not in self.unreachable


@pytest.fixture
def replay():
    return Replay(v.load_expected(EXPECTED))


def evaluate(replay):
    return {row["id"]: row for row in v.Validator(replay.expected, replay).run()}


def statuses(report):
    return {key: row["status"] for key, row in report.items()}


def ip_hops(*pairs):
    return [{"gateway": ip, "dev": dev, "protocol": "bgp"} for ip, dev in pairs]


def test_01_bgp_established(replay):
    report = evaluate(replay)
    assert report["HC03"]["status"] == report["HC06"]["status"] == "PASS"
    assert sum(len(row["actual"]["tcp_endpoints"]) for row in report["HC03"]["actual"]) == 8
    assert all(len(row["actual"]["peers"]) == 2 for row in report["HC06"]["actual"])


def test_02_bgp_partial(replay):
    replay.fault()
    report = evaluate(replay)
    assert {report[i]["status"] for i in ("HC02", "HC03", "HC06")} == {"WARN"}
    assert report["HC04"]["status"] is None
    assert report["HC04"]["dependencies"] == ["HC02"]
    assert sum(len(row["actual"]["tcp_endpoints"]) for row in report["HC03"]["actual"]) == 6
    # Loss of a session while its fabric link is still up is a failure.
    replay.links["spine1"]["eth1"]["flags"] = ["UP", "LOWER_UP"]
    replay.links["leaf1"]["eth1"]["flags"] = ["UP", "LOWER_UP"]
    assert evaluate(replay)["HC03"]["status"] == "FAIL"


def test_03_bgp_malformed(replay):
    replay.routers[LEAF]["ipv4"] = {"peers": []}
    report = evaluate(replay)
    assert report["HC03"]["status"] == "ERROR"
    assert report["HC06"]["status"] == "PASS"


def test_04_ecmp_complete(replay):
    assert v.fib(replay, LEAF, TARGET) == {("10.0.0.0", "eth1"), ("10.0.0.4", "eth2")}
    assert evaluate(replay)["HC05"]["status"] == "PASS"


def test_05_ecmp_residual(replay):
    replay.fault()
    report = evaluate(replay)
    assert [row["actual"] for row in report["HC05"]["actual"]] == [
        [["10.0.0.4", "eth2"]], [["10.0.0.6", "eth2"]]]
    assert report["HC05"]["status"] == "WARN"
    assert report["HC09"]["status"] == report["HC10"]["status"] == "PASS"
    assert v.summarize(list(report.values())) == "WARN"
    replay.unreachable.add(("host-a2", "192.168.10.11"))
    assert v.summarize(list(evaluate(replay).values())) == "FAIL"


def test_06_ecmp_empty(replay):
    replay.routers[LEAF]["fib"] = []
    assert v.fib(replay, LEAF, TARGET) == set()
    assert evaluate(replay)["HC05"]["status"] == "FAIL"


@pytest.mark.parametrize("variant", ["wrong_gateway", "wrong_interface", "cycle", "dangling"])
def test_07_ecmp_invalid(replay, variant):
    if variant in ("wrong_gateway", "wrong_interface"):
        first = ("10.0.0.3", "eth1") if variant == "wrong_gateway" else ("10.0.0.0", "eth2")
        replay.routers[LEAF]["fib"] = [
            {"protocol": "bgp", "nexthops": ip_hops(first, ("10.0.0.4", "eth2"))}]
        assert len(v.fib(replay, LEAF, TARGET)) == 2
        assert evaluate(replay)["HC05"]["status"] == "FAIL"
    else:
        replay.routers[LEAF]["fib"] = [{"protocol": "bgp", "nhid": 1}]
        replay.routers[LEAF]["nh"] = [{"id": 1, "group": [{"id": 1 if variant == "cycle" else 2}]}]
        with pytest.raises(v.Acquisition, match="cyclic"):
            v.fib(replay, LEAF, TARGET)
        assert evaluate(replay)["HC05"]["status"] == "ERROR"


def test_08_evpn_routes(replay):
    report = evaluate(replay)
    assert report["HC07"]["status"] == "PASS"
    for row in report["HC07"]["actual"]:
        routes = row["actual"]["routes"]
        assert len([p for p in routes if p.startswith("[2]:")]) == 2
        assert len([p for p in routes if p.startswith("[3]:")]) == 2
        assert all(route["rt_matches"] and route["rd_matches"] for route in routes.values())


def test_09_evpn_missing(replay):
    replay.routers[LEAF]["10010-type2"] = {"numPrefix": 0}
    assert v.parse_vni_routes({"numPrefix": 0}, 2) == {}
    assert evaluate(replay)["HC07"]["status"] == "FAIL"


@pytest.mark.parametrize("invalid", ["rt", "vtep", "rd", "structure"])
def test_10_evpn_invalid(replay, invalid):
    routes = replay.routers[LEAF]["10010-type2"]
    prefix = next(key for key in routes if key.startswith("[2]:"))
    path = routes[prefix]["paths"][0][0]
    if invalid == "rt":
        path["extendedCommunity"]["string"] = "RT:65000:10020"
    elif invalid == "vtep":
        path["nexthops"] = [{"ip": "10.255.0.1"}]
    elif invalid == "rd":
        for row in replay.routers[LEAF]["rd"].values():
            row.pop(prefix, None)
    else:
        replay.routers[LEAF]["10010-type2"] = {}
        with pytest.raises(v.Acquisition):
            v.parse_vni_routes({}, 2)
    assert evaluate(replay)["HC07"]["status"] == ("ERROR" if invalid == "structure" else "FAIL")


def test_11_vxlan_normal(replay):
    report = evaluate(replay)
    assert report["HC08"]["status"] == report["HC11"]["status"] == "PASS"
    result = report["HC08"]["actual"][0]["actual"]
    assert result["flood_vteps"] == ["10.255.0.12"]
    assert result["local_macs"] == [replay.macs["host-a1"]]
    assert result["tunnel_macs"] == [(replay.macs["host-a2"], "10.255.0.12")]


@pytest.mark.parametrize("problem", ["bridge", "mac_set", "tenant_leak", "her"])
def test_12_vxlan_invalid(replay, problem):
    if problem == "bridge":
        replay.links[LEAF]["eth3"]["master"] = "br20"
    elif problem == "mac_set":
        replay.fdb_rows[LEAF, "br10"][0]["mac"] = "02:ff:00:00:00:01"
    elif problem == "tenant_leak":
        replay.fdb_rows[LEAF, "br10"].append({"mac": replay.macs["host-b2"], "ifname": "eth3"})
    else:
        rows = replay.fdb_rows[LEAF, "vxlan10010"]
        rows[:] = [row for row in rows if row["mac"] != "00:00:00:00:00:00"]
    report = evaluate(replay)
    assert report["HC08"]["status"] == "FAIL"
    if problem in ("bridge", "tenant_leak"):
        assert report["HC11"]["status"] == "FAIL"


def mock_namespace(monkeypatch, collector, matches):
    identity = SimpleNamespace(st_ino=17, st_dev=1)
    host_ns = SimpleNamespace(st_ino=19, st_dev=1)
    collector.ids["host-a1"] = "confirmed-id"
    monkeypatch.setattr(collector, "inspect", lambda role: {
        "status": "running", "pid": 123, "sandbox": "/run/docker/netns/abc"})
    monkeypatch.setattr(v.os, "open", Mock(return_value=42))
    monkeypatch.setattr(v.os, "close", Mock())
    monkeypatch.setattr(v.os, "fstat", lambda fd: identity)
    monkeypatch.setattr(v.os, "stat", lambda path: (
        identity if matches and path == "/run/docker/netns/abc" else host_ns))


def test_13_probe_success(monkeypatch, replay):
    collector = v.Collector(60)
    with monkeypatch.context() as patch:
        patch.setattr(v.time, "monotonic", lambda: 10)
        mock_namespace(patch, collector, True)
        run = Mock(return_value=subprocess.CompletedProcess([], 0, "1 packets transmitted, 1 received", ""))
        patch.setattr(subprocess, "run", run)
        assert collector.ping("host-a1", "192.168.10.11", "192.168.10.12", True)
        args, kwargs = run.call_args
        assert args[0] == (
            "/usr/bin/nsenter", "--net=/proc/self/fd/42", "--", "/usr/bin/ping",
            "-4", "-n", "-I", "192.168.10.11", "-c", "1", "-W", "1",
            "-M", "do", "-s", "1472", "192.168.10.12")
        assert kwargs["shell"] is False and kwargs["pass_fds"] == (42,)
        assert kwargs["timeout"] == 5
        v.os.open.assert_called_once_with("/proc/123/ns/net", v.os.O_RDONLY)
        v.os.close.assert_called_once_with(42)

    normal = Mock(return_value=subprocess.CompletedProcess([], 0, "1 packets transmitted, 1 packets received", ""))
    monkeypatch.setattr(collector, "command", normal)
    assert collector.ping("host-a1", "192.168.10.11", "192.168.10.12", False)
    assert normal.call_args.args[1] == (
        "ping", "-n", "-I", "192.168.10.11", "-c", "1", "-W", "1", "192.168.10.12")
    assert evaluate(replay)["HC12"]["status"] == "PASS"


@pytest.mark.parametrize("problem", ["no_reply", "busybox", "namespace"])
def test_14_probe_failure(monkeypatch, replay, problem):
    if problem == "namespace":
        collector = v.Collector(60)
        with monkeypatch.context() as patch:
            patch.setattr(v.time, "monotonic", lambda: 10)
            mock_namespace(patch, collector, False)
            with pytest.raises(v.Acquisition, match="namespace"):
                collector.ping("host-a1", "192.168.10.11", "192.168.10.12", True)
            v.os.close.assert_called_once_with(42)
        return

    def ping(role, source, target, mtu):
        if not mtu or role != "host-a1":
            return True
        stdout = "1 packets transmitted, 0 received" if problem == "no_reply" else ""
        stderr = "ping: unrecognized option: M" if problem == "busybox" else ""
        return v.ping_result(subprocess.CompletedProcess([], 1, stdout, stderr))

    monkeypatch.setattr(replay, "ping", ping)
    report = evaluate(replay)
    assert report["HC09"]["status"] == "PASS"
    assert report["HC12"]["status"] == ("FAIL" if problem == "no_reply" else "ERROR")


@pytest.mark.parametrize("state", ["running", "stopped", "wrong_identity", "missing", "denied"])
def test_15_valid_input_and_json(monkeypatch, replay, state):
    assert v.load_expected(EXPECTED) == replay.expected
    assert v.decode('{"peers": {}}', dict) == {"peers": {}}
    assert v.decode("[]", list) == []
    container = {
        "Name": f"/clab-{v.LAB}-{LEAF}",
        "Id": "a" * 64,
        "Config": {"Labels": {"containerlab": v.LAB, "clab-node-name": LEAF},
                   "Env": [f"P03_NODE={LEAF}"]},
        "State": {"Running": state != "stopped",
                  "Status": "exited" if state == "stopped" else "running", "Pid": 42},
        "NetworkSettings": {"SandboxKey": "/run/docker/netns/abc"},
    }
    if state == "wrong_identity":
        container["Config"]["Labels"]["containerlab"] = "unrelated"
    error = {
        "missing": f"Error: No such object: clab-{v.LAB}-{LEAF}",
        "denied": "permission denied",
    }.get(state, "")
    run = Mock(return_value=subprocess.CompletedProcess(
        [], int(bool(error)), json.dumps([container]) if not error else "", error))
    monkeypatch.setattr(subprocess, "run", run)
    monkeypatch.setattr(v.time, "monotonic", lambda: 0)
    collector = v.Collector(20)
    if state == "denied":
        with pytest.raises(v.Acquisition, match="permission denied"):
            collector.inspect(LEAF)
    else:
        assert collector.inspect(LEAF)["status"] == state
        assert (LEAF in collector.ids) is (state == "running")
    assert run.call_args.args[0] == (*v.DOCKER, "inspect", "--type", "container", f"clab-{v.LAB}-{LEAF}")


@pytest.mark.parametrize("raw", ["{", "[]", '{"peers":null}'])
def test_16_invalid_input_and_json(tmp_path, replay, raw):
    bad = tmp_path / "bad.yml"
    bad.write_text("schema_version: 1\ncommand: 'ip link set dev eth1 down'\n")
    with pytest.raises(v.Acquisition):
        v.load_expected(bad)
    bad.write_text(EXPECTED.read_text().replace("spine1, eth1", "wrong, eth1"))
    with pytest.raises(v.Acquisition, match="endpoint"):
        v.load_expected(bad)
    if raw == '{"peers":null}':
        replay.routers[LEAF]["ipv4"] = v.decode(raw, dict)
        assert evaluate(replay)["HC03"]["status"] == "ERROR"
    else:
        with pytest.raises((ValueError, v.Acquisition)):
            v.decode(raw, dict)


def test_17_timeout_and_deadline(monkeypatch):
    monkeypatch.setattr(v.time, "monotonic", lambda: 10)
    run = Mock(side_effect=subprocess.TimeoutExpired("read", 1))
    monkeypatch.setattr(subprocess, "run", run)
    collector = v.Collector(11)
    with pytest.raises(v.Acquisition, match="timeout"):
        collector.inspect(LEAF)
    assert run.call_count == 1
    assert run.call_args.kwargs["timeout"] == 1
    assert run.call_args.kwargs["shell"] is False
    run.reset_mock()
    with pytest.raises(v.Acquisition, match="deadline"):
        v.Collector(10).inspect(LEAF)
    run.assert_not_called()


@pytest.mark.parametrize("problem", ["command", "decode", "changing", "stabilizes", "deadline"])
def test_18_acquisition_and_fib_resampling(monkeypatch, problem):
    stable = ip_hops(("10.0.0.4", "eth2"))
    old = ip_hops(("10.0.0.0", "eth1"))
    # Changing the NH objects with a stable route also requires a consistent new sample.
    objects1 = [{"id": 1, "gateway": "10.0.0.4", "dev": "eth2"}]
    objects2 = [{"id": 1, "gateway": "10.0.0.0", "dev": "eth1"}]
    route = [{"protocol": "bgp", "nhid": 1}]

    def completed(value):
        return subprocess.CompletedProcess([], 0, json.dumps(value), "")

    if problem == "command":
        side_effect = [subprocess.CompletedProcess([], 1, "", "read failed")]
        budget, count, reason = 20, 1, "read failed"
    elif problem == "decode":
        side_effect = [subprocess.CompletedProcess([], 0, "{", "")]
        budget, count, reason = 20, 1, "Expecting"
    elif problem == "changing":
        side_effect = [completed(x) for x in ([route, objects1, route, objects2] * 2)]
        budget, count, reason = 20, 8, "changed"
    else:
        side_effect = [completed(x) for x in (old, [], stable, stable, [], stable, [])]
        budget, count, reason = (20, 7, "") if problem == "stabilizes" else (3, 3, "deadline")

    ticks = iter(range(20))
    monkeypatch.setattr(v.time, "monotonic", lambda: next(ticks))
    run = Mock(side_effect=side_effect)
    monkeypatch.setattr(subprocess, "run", run)
    collector = v.Collector(budget)
    collector.ids[LEAF] = "mock-id"
    if problem == "stabilizes":
        assert v.fib(collector, LEAF, TARGET) == {("10.0.0.4", "eth2")}
    else:
        with pytest.raises(ValueError, match=reason):
            v.fib(collector, LEAF, TARGET)
    assert run.call_count == count
    assert all(call.args[0][:5] == (*v.DOCKER, "exec", "mock-id")
               for call in run.call_args_list)
    if problem == "deadline":
        assert [call.kwargs["timeout"] for call in run.call_args_list] == [3, 2, 1]


def test_19_dependency_and_independent_failure(replay):
    replay.stopped.add("spine1")
    replay.errors.add("host-a1")
    report = evaluate(replay)
    assert report["HC01"]["status"] == "ERROR"
    affected = [row for row in report["HC02"]["actual"] if row["status"] is None]
    assert len(affected) == 2
    assert all(row["reason"] and row["dependencies"] == ["HC01"] for row in affected)
    assert report["HC10"]["status"] == "PASS"
    assert v.summarize(list(report.values())) == "ERROR"


def cli(monkeypatch, tmp_path, replay, code, cwd, capsys):
    target = tmp_path / "health.json"
    monkeypatch.chdir(cwd)
    monkeypatch.setattr(v, "Collector", lambda deadline: replay)
    monkeypatch.setattr(sys, "argv", [str(ROOT / "scripts/validate.py"), "--json-out", str(target)])
    assert v.main() == code
    report = json.loads(target.read_text())
    assert {"schema_version", "timestamp", "lab_name", "overall", "exit_code",
            "duration_ms", "checks"} <= report.keys()
    assert report["schema_version"] == 1 and report["exit_code"] == code
    assert (report["lab_name"], len(report["checks"])) == ("resilient-fabric-lab", 12)
    assert f"(exit {code})" in capsys.readouterr().out
    return report


def test_20_cli_pass(monkeypatch, tmp_path, replay, capsys):
    report = cli(monkeypatch, tmp_path, replay, 0, tmp_path, capsys)
    assert report["overall"] == "PASS"
    assert set(statuses({c["id"]: c for c in report["checks"]}).values()) == {"PASS"}


@pytest.mark.parametrize("fault", ["redundancy", "service"])
def test_21_cli_warn_or_fail(monkeypatch, tmp_path, replay, capsys, fault):
    if fault == "redundancy":
        replay.fault()
    else:
        replay.unreachable.add(("host-a2", "192.168.10.11"))
    report = cli(monkeypatch, tmp_path, replay, 1, ROOT, capsys)
    assert report["overall"] == ("WARN" if fault == "redundancy" else "FAIL")
    assert v.summarize([{"status": "PASS"}, {"status": None}]) == "WARN"
    assert v.summarize([{"status": "WARN"}, {"status": "FAIL"}]) == "FAIL"


def test_22_cli_error(monkeypatch, tmp_path, replay, capsys):
    replay.errors.add("host-a1")
    replay.fault()
    replay.unreachable.add(("host-a2", "192.168.10.11"))
    report = cli(monkeypatch, tmp_path, replay, 2, ROOT, capsys)
    assert report["overall"] == "ERROR"
    assert {"ERROR", "FAIL", "WARN", "PASS"} <= {
        check["status"] for check in report["checks"]}
    assert v.summarize([{"status": "ERROR"}, {"status": "FAIL"}]) == "ERROR"
