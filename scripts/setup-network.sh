#!/bin/sh
set -eu

fail() {
    printf 'P03: %s\n' "$*" >&2
    exit 1
}

[ -f /.dockerenv ] || fail 'run inside a P03 Docker node'
role=spine
case "${P03_NODE-}" in
    spine1) loopback=10.255.0.1/32; eth1=10.0.0.0/31; eth2=10.0.0.2/31 ;;
    spine2) loopback=10.255.0.2/32; eth1=10.0.0.4/31; eth2=10.0.0.6/31 ;;
    leaf1) role=leaf; loopback=10.255.0.11/32; eth1=10.0.0.1/31; eth2=10.0.0.5/31 ;;
    leaf2) role=leaf; loopback=10.255.0.12/32; eth1=10.0.0.3/31; eth2=10.0.0.7/31 ;;
    host-a1) role=host; expected_host_ip=192.168.10.11/24; peer=192.168.10.12 ;;
    host-a2) role=host; expected_host_ip=192.168.10.12/24; peer=192.168.10.11 ;;
    host-b1) role=host; expected_host_ip=192.168.20.11/24; peer=192.168.20.12 ;;
    host-b2) role=host; expected_host_ip=192.168.20.12/24; peer=192.168.20.11 ;;
    *) fail 'unknown P03 node' ;;
esac
[ "$#" -eq 1 ] || fail 'usage: setup-network.sh boot|check|apply|release'
ready=/run/p03-frr-ready

read_host_config() {
    [ -r /p03/host.conf ] || fail 'missing Host configuration'
    eth1=
    while IFS= read -r entry || [ -n "$entry" ]; do
        case "$entry" in
            SERVICE_IPV4=*)
                [ -z "$eth1" ] || fail 'duplicate SERVICE_IPV4'
                eth1=${entry#SERVICE_IPV4=}
                [ "$eth1" = "$expected_host_ip" ] ||
                    fail 'SERVICE_IPV4 must match the approved node IPv4/24'
                ;;
            *) fail 'unsupported Host configuration entry' ;;
        esac
    done </p03/host.conf
    [ -n "$eth1" ] || fail 'missing SERVICE_IPV4'
}

if [ "$role" = host ]; then read_host_config; fi

addresses() {
    output=$(ip -4 -o addr show dev "$1") || fail "$1: cannot read IPv4 addresses"
    printf '%s\n' "$output" | awk '$3 == "inet" { print $4 }'
}

check_veth() {
    count=0
    while ! ip link show dev "$1" >/dev/null 2>&1; do
        [ "$count" -lt 30 ] || fail "$1: timed out waiting for veth"
        sleep 1
        count=$((count + 1))
    done
    link=$(ip -d -o link show dev "$1" type veth) || fail "$1: cannot inspect link"
    [ -n "$link" ] || fail "$1: expected veth"
    case " $link " in
        *" master "*)
            [ -n "${3-}" ] || fail "$1: unexpected master"
            has_setting "$link" "master $3" || fail "$1: unexpected master"
            ;;
    esac
    address=$(addresses "$1")
    case "$address" in
        ''|"$2") ;;
        *) fail "$1: unexpected IPv4 addresses" ;;
    esac
}

has_setting() {
    case " $1 " in
        *" $2 "*) return 0 ;;
        *) return 1 ;;
    esac
}

check_no_ip() {
    ip_addresses=$(ip -o addr show dev "$1") || fail "$1: cannot read addresses"
    [ -z "$ip_addresses" ] || fail "$1: unexpected L3 address"
}

for_each_overlay() {
    "$1" br10 vxlan10010 10010 eth3
    "$1" br20 vxlan10020 10020 eth4
}

check_overlay() {
    check_veth "$4" '' "$1"
    if has_setting "$link" "master $1"; then
        has_setting "$link" 'mtu 1500' || fail "$4: unexpected attached MTU"
    else
        case " $link " in
            *' mtu 1500 '*|*' mtu 9500 '*) ;;
            *) fail "$4: unexpected initial MTU" ;;
        esac
    fi
    if ip link show dev "$1" >/dev/null 2>&1; then
        details=$(ip -d -o link show dev "$1" type bridge)
        [ -n "$details" ] && has_setting "$details" 'vlan_filtering 0' ||
            fail "$1: expected a VLAN-unaware bridge"
        case " $details " in
            *" master "*) fail "$1: unexpected master" ;;
        esac
        has_setting "$details" 'mtu 1500' || fail "$1: unexpected MTU"
        check_no_ip "$1"
        ports=$(ip -o link show master "$1")
        unexpected=$(printf '%s\n' "$ports" | awk -v access="$4" -v vxlan="$2" '
            NF { split($2, name, /[@:]/); if (name[1] != access && name[1] != vxlan) print name[1] }
        ')
        [ -z "$unexpected" ] || fail "$1: unexpected port"
    fi
    if ip link show dev "$2" >/dev/null 2>&1; then
        details=$(ip -d -o link show dev "$2" type vxlan)
        for setting in "vxlan id $3" "local ${loopback%/*}" 'dstport 4789' nolearning "master $1" 'mtu 1500'; do
            has_setting "$details" "$setting" || fail "$2: expected $setting"
        done
        # ip -o separates the generic and kind-specific sections with backslashes.
        vxlan_details=$(printf '%s\n' "$details" |
            tr '\\' '\n' | awk '$1 == "vxlan" { print }')
        [ -n "$vxlan_details" ] || fail "$2: missing VXLAN details"
        case " $vxlan_details " in
            *" remote "*|*" group "*|*" dev "*) fail "$2: unexpected remote, group or device" ;;
        esac
        check_no_ip "$2"
    fi
}

check_network() {
    check_veth eth1 "$eth1"
    if [ "$role" = host ]; then
        if [ "$address" = "$eth1" ]; then
            has_setting "$link" 'mtu 1500' || fail 'eth1: unexpected configured MTU'
        else
            case " $link " in
                *' mtu 1500 '*|*' mtu 9500 '*) ;;
                *) fail 'eth1: unexpected initial MTU' ;;
            esac
        fi
        current=$(ip -4 route show default dev eth1)
        [ -z "$current" ] || fail 'eth1: unexpected service default gateway'
        return 0
    fi
    check_veth eth2 "$eth2"
    if [ "$role" = leaf ]; then for_each_overlay check_overlay; fi
    lo_addresses=$(addresses lo)
    for address in $lo_addresses; do
        case "$address" in
            127.0.0.1/8|"$loopback") ;;
            *) fail 'lo: unexpected IPv4 addresses' ;;
        esac
    done
    sysctl -n net.ipv4.ip_forward >/dev/null
    for scope in all default lo eth0 eth1 eth2; do
        sysctl -n "net.ipv4.conf.$scope.rp_filter" >/dev/null
    done
}

apply_interface() {
    link=$(ip -o link show dev "$1")
    case "$link" in
        *" mtu $3 "*) ;;
        *) ip link set dev "$1" mtu "$3" ;;
    esac
    flags=${link#*<}
    flags=${flags%%>*}
    case ",$flags," in
        *,UP,*) ;;
        *) ip link set dev "$1" up ;;
    esac
    if [ -n "$2" ] && [ "$(addresses "$1")" != "$2" ]; then
        ip addr add "$2" dev "$1"
    fi
}

apply_overlay() {
    if ! ip link show dev "$1" >/dev/null 2>&1; then
        ip link add "$1" mtu 1500 type bridge
        ip link set dev "$1" addrgenmode none
    fi
    if ! ip link show dev "$2" >/dev/null 2>&1; then
        ip link add "$2" mtu 1500 type vxlan id "$3" local "${loopback%/*}" dstport 4789 nolearning
        ip link set dev "$2" addrgenmode none
        ip link set dev "$2" master "$1"
    fi
    apply_interface "$4" '' 1500
    access=$(ip -o link show dev "$4")
    has_setting "$access" "master $1" || ip link set dev "$4" master "$1"

    for port in "$4" "$2"; do
        learning=on
        [ "$port" != "$2" ] || learning=off
        details=$(ip -d -o link show dev "$port")
        if ! has_setting "$details" "learning $learning" ||
           ! has_setting "$details" 'flood on' ||
           ! has_setting "$details" 'mcast_flood on' ||
           ! has_setting "$details" 'bcast_flood on' ||
           ! has_setting "$details" 'neigh_suppress off'; then
            bridge link set dev "$port" learning "$learning" flood on \
                mcast_flood on bcast_flood on neigh_suppress off
        fi
    done
    for dev in "$1" "$2"; do
        apply_interface "$dev" '' 1500
    done
}

verify_overlay() {
    check_overlay "$@"
    for dev in "$1" "$2" "$4"; do
        link=$(ip -d -o link show dev "$dev") || fail "$dev: cannot inspect L2 interface"
        has_setting "$link" 'mtu 1500' || fail "$dev: expected MTU 1500"
        if [ "$dev" != "$1" ]; then
            learning=on
            [ "$dev" != "$2" ] || learning=off
            for setting in "master $1" "learning $learning" 'flood on' \
                'mcast_flood on' 'bcast_flood on' 'neigh_suppress off'; do
                has_setting "$link" "$setting" || fail "$dev: expected $setting"
            done
        fi
    done
}

apply_host() {
    apply_interface eth1 "$eth1" 1500
    if [ "$(sysctl -n net.ipv4.ip_forward)" != 0 ]; then
        sysctl -w net.ipv4.ip_forward=0
    fi
    link=$(ip -o link show dev eth1)
    has_setting "$link" 'mtu 1500' || fail 'eth1: expected MTU 1500'
    route=$(ip -4 route get "$peer" from "${eth1%/*}")
    has_setting "$route" 'dev eth1' || fail 'peer is not reachable via service eth1'
    case " $route " in
        *" via "*) fail 'unexpected service gateway' ;;
    esac
    [ "$(sysctl -n net.ipv4.ip_forward)" = 0 ] || fail 'Host forwarding must be disabled'
    printf 'P03: %s service setup PASS\n' "$P03_NODE"
}

verify_network() {
    printf '%s\n' "$(addresses lo)" | grep -Fxq "$loopback" ||
        fail 'lo: Loopback /32 is missing'
    for dev in eth1 eth2; do
        link=$(ip -o link show dev "$dev")
        case "$link" in
            *' mtu 1600 '*) ;;
            *) fail "$dev: MTU 1600 is missing" ;;
        esac
        flags=${link#*<}
        flags=${flags%%>*}
        case ",$flags," in
            *,UP,*) ;;
            *) fail "$dev: interface is administratively down" ;;
        esac
    done
    [ "$(addresses eth1)" = "$eth1" ] && [ "$(addresses eth2)" = "$eth2" ] ||
        fail 'Fabric addresses are missing'
    [ "$(sysctl -n net.ipv4.ip_forward)" = 1 ] || fail 'IPv4 forwarding is disabled'
}

rp_filter_state() {
    for scope in all default lo eth0 eth1 eth2; do
        sysctl "net.ipv4.conf.$scope.rp_filter" || return 1
    done
}

case "$1" in
    boot)
        if [ "$role" = host ]; then
            exec sleep 2147483647
        fi
        [ ! -e "$ready" ] || rm -f -- "$ready"
        for file in /p03/node/daemons /p03/node/frr.conf /p03/vtysh.conf; do
            [ -r "$file" ] || fail "missing configuration $file"
        done
        [ -x /usr/lib/frr/docker-start ] || fail 'fixed image launcher is missing'
        cp /p03/node/daemons /p03/node/frr.conf /p03/vtysh.conf /etc/frr/
        chown frr:frr /etc/frr/daemons /etc/frr/frr.conf /etc/frr/vtysh.conf
        chmod 0644 /etc/frr/daemons /etc/frr/frr.conf /etc/frr/vtysh.conf
        vtysh -C -f /etc/frr/frr.conf
        printf 'P03: %s configuration parsed; waiting for fabric setup\n' "$P03_NODE"
        count=0
        while [ ! -f "$ready" ]; do
            [ "$count" -lt 300 ] || fail 'timed out waiting for FRR release'
            sleep 1
            count=$((count + 1))
        done
        verify_network
        if [ "$role" = leaf ]; then for_each_overlay verify_overlay; fi
        exec /usr/lib/frr/docker-start
        ;;
    check)
        check_network
        printf 'P03: %s network preflight PASS\n' "$P03_NODE"
        ;;
    apply)
        check_network
        if [ "$role" = host ]; then
            apply_host
            exit 0
        fi
        printf '%s\n' "$(addresses lo)" | grep -Fxq "$loopback" ||
            ip addr add "$loopback" dev lo
        apply_interface eth1 "$eth1" 1600
        apply_interface eth2 "$eth2" 1600
        forward=$(sysctl -n net.ipv4.ip_forward)
        if [ "$forward" != 1 ]; then
            rp_before=$(rp_filter_state)
            sysctl -w net.ipv4.ip_forward=1
            rp_after=$(rp_filter_state)
            printf '%s\n%s\n' "$rp_before" "$rp_after"
            [ "$rp_before" = "$rp_after" ] || fail 'rp_filter changed while enabling forwarding'
        fi
        verify_network
        if [ "$role" = leaf ]; then
            for_each_overlay apply_overlay
            for_each_overlay verify_overlay
        fi
        printf 'P03: %s network setup PASS, forwarding was %s\n' "$P03_NODE" "$forward"
        ;;
    release)
        [ "$role" != host ] || fail 'Host does not start FRR'
        check_network
        verify_network
        if [ "$role" = leaf ]; then for_each_overlay verify_overlay; fi
        [ -e "$ready" ] || touch "$ready"
        ;;
    *) fail 'usage: setup-network.sh boot|check|apply|release' ;;
esac
