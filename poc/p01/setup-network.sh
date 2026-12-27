#!/bin/sh
set -eu

fail() {
    printf 'P01: %s\n' "$*" >&2
    exit 1
}

case "${1-}" in
    vtep1)
        local_ip=10.0.0.0
        remote_ip=10.0.0.1
        host_ip=192.168.10.11
        host_mac=02:00:00:00:01:11
        remote_mac=02:00:00:00:01:12
        ;;
    vtep2)
        local_ip=10.0.0.1
        remote_ip=10.0.0.0
        host_ip=192.168.10.12
        host_mac=02:00:00:00:01:12
        remote_mac=02:00:00:00:01:11
        ;;
    *) fail 'usage: setup-network.sh vtep1|vtep2' ;;
esac
[ "$#" -eq 1 ] || fail 'exactly one node is required'
[ -f /.dockerenv ] && [ "${P01_NODE-}" = "$1" ] ||
    fail 'run only inside the matching P01 Docker node'
bridge_if=br-p01
vxlan_if=vx-p01
access_if=access-p01
host_if=host-p01
host_ns=p01-endpoint
fabric_if=eth1
vni=10010

link_exists() {
    ip -o link show dev "$1" >/dev/null 2>&1
}

check_type() {
    output=$(ip -d -o link show dev "$1" type "$2")
    [ -n "$output" ] || fail "$1: expected interface type $2"
}

check_master() {
    output=$(ip -o link show dev "$1")
    case " $output " in
        *" master $2 "*) ;;
        *) fail "$1: expected bridge membership $2" ;;
    esac
}

# Validate both ends before modifying any existing interface.
command -v bridge >/dev/null || fail 'bridge command is unavailable'
command -v ping >/dev/null || fail 'ping command is unavailable'
links=$(ip -o link show) || fail 'cannot query links through netlink'
[ -n "$links" ] || fail 'no interfaces reported'
link_exists "$fabric_if" || fail "$fabric_if is absent"
check_type "$fabric_if" veth
if ip -o link show dev "$fabric_if" | grep -q ' master '; then
    fail "$fabric_if: unexpected bridge membership"
fi
fabric_addresses=$(ip -4 -o addr show dev "$fabric_if" | awk '{print $4}')
case "$fabric_addresses" in
    ""|"$local_ip/31") ;;
    *) fail "$fabric_if: unexpected IPv4 configuration" ;;
esac

if link_exists "$bridge_if"; then
    check_type "$bridge_if" bridge
    if ip -o link show dev "$bridge_if" | grep -q ' master '; then
        fail "$bridge_if: unexpected bridge membership"
    fi
    ports=$(ip -o link show master "$bridge_if")
    unexpected_ports=$(printf '%s\n' "$ports" | awk -v vx="$vxlan_if" -v access="$access_if" '
        NF { split($2, name, /[@:]/); if (name[1] != vx && name[1] != access) print name[1] }
    ')
    [ -z "$unexpected_ports" ] || fail "$bridge_if: unexpected bridge port"
fi

if link_exists "$vxlan_if"; then
    check_type "$vxlan_if" vxlan
    details=$(ip -d -o link show dev "$vxlan_if")
    case " $details " in
        *" vxlan id $vni "*) ;;
        *) fail "$vxlan_if: expected VNI $vni" ;;
    esac
    for setting in "local $local_ip" "dev $fabric_if" 'dstport 4789' nolearning; do
        case " $details " in
            *" $setting "*) ;;
            *) fail "$vxlan_if: missing expected setting $setting" ;;
        esac
    done
    check_master "$vxlan_if" "$bridge_if"
fi

namespaces=$(ip netns list) || fail 'cannot enumerate named namespaces'
namespace_exists=no
if printf '%s\n' "$namespaces" | awk '{print $1}' | grep -Fxq "$host_ns"; then
    namespace_exists=yes
fi

if link_exists "$access_if"; then
    check_type "$access_if" veth
    check_master "$access_if" "$bridge_if"
    [ "$namespace_exists" = yes ] || fail "$access_if: trial endpoint namespace is absent"
    access_link=$(ip -o link show dev "$access_if")
    host_link=$(ip -n "$host_ns" -d -o link show dev "$host_if" type veth) ||
        fail "$host_ns: cannot inspect endpoint"
    access_index=${access_link%%:*}
    host_index=${host_link%%:*}
    case "$access_link/$host_link" in
        *"$access_if@if$host_index:"*/*"$host_if@if$access_index:"*) ;;
        *) fail "$access_if: unexpected endpoint veth peer" ;;
    esac
    case " $host_link " in
        *" link/ether $host_mac "*) ;;
        *) fail "$host_if: unexpected endpoint MAC" ;;
    esac
    endpoint_addresses=$(ip -n "$host_ns" -4 -o addr show dev "$host_if" | awk '{print $4}')
    [ "$endpoint_addresses" = "$host_ip/24" ] || fail "$host_if: unexpected IPv4 configuration"
elif [ "$namespace_exists" = yes ] || link_exists "$host_if"; then
    fail 'trial endpoint resources already exist without the expected access veth'
fi

# Create the named namespace before touching any pre-existing interface.
if [ "$namespace_exists" = no ]; then
    ip netns add "$host_ns"
fi
ip link set dev "$fabric_if" mtu 1600 up
ip addr replace "$local_ip/31" dev "$fabric_if"

if ! link_exists "$bridge_if"; then
    ip link add "$bridge_if" type bridge
fi
if ! link_exists "$vxlan_if"; then
    ip link add "$vxlan_if" type vxlan id "$vni" local "$local_ip" \
        dev "$fabric_if" dstport 4789 nolearning
    ip link set dev "$vxlan_if" master "$bridge_if"
fi
if ! link_exists "$access_if"; then
    ip link add "$access_if" type veth peer name "$host_if" netns "$host_ns"
    ip link set dev "$access_if" master "$bridge_if"
    ip -n "$host_ns" link set dev "$host_if" address "$host_mac"
fi

ip link set dev "$bridge_if" mtu 1500 up
ip link set dev "$vxlan_if" mtu 1500 up
ip link set dev "$access_if" mtu 1500 up
bridge link set dev "$vxlan_if" learning off
bridge link set dev "$access_if" learning on
ip -n "$host_ns" link set dev lo up
ip -n "$host_ns" link set dev "$host_if" mtu 1500 up
ip -n "$host_ns" addr replace "$host_ip/24" dev "$host_if"

# The bridge and VXLAN device have separate forwarding tables.
vxlan_fdb=$(bridge fdb show dev "$vxlan_if") || fail "$vxlan_if: cannot read FDB"
if ! printf '%s\n' "$vxlan_fdb" | awk -v remote="$remote_ip" '
    $1 == "00:00:00:00:00:00" && $2 == "dst" && $3 == remote &&
        / self / && / permanent$/ { found = 1 }
    END { exit !found }
'; then
    bridge fdb append 00:00:00:00:00:00 dev "$vxlan_if" dst "$remote_ip" self permanent ||
        fail "$vxlan_if: cannot append flood FDB destination $remote_ip"
fi
bridge fdb replace "$remote_mac" dev "$vxlan_if" dst "$remote_ip" self permanent ||
    fail "$vxlan_if: cannot program unicast VXLAN FDB for $remote_mac"
bridge fdb replace "$remote_mac" dev "$vxlan_if" master static ||
    fail "$vxlan_if: cannot program bridge FDB for $remote_mac"
printf 'P01: %s configured, VNI %s\n' "$1" "$vni"
