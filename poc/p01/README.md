# P01 実行基盤PoC

対象は Q04–06、Q31–33、R04。WSL2上でvethとBridgeを構築し、静的FDBで単一VNIのVXLANデータプレーンを検証する。対象は双方向疎通、ARP、カプセル化、MTU、初期化の再実行と安全停止、撤収まで。BGP・EVPN制御プレーンと実際のIPv4 L3中継は未検証。IPv4 forwardingは設定の書き込み・読戻し・復元を確認した。

旧P01環境での実機結果は開発側に保管している。この文書の改訂後はクリーンデプロイを再実施していない。

## 構成

```text
p01-endpoint            Docker vtep1       Docker vtep2           p01-endpoint
192.168.10.11/24 ─ veth ─ br-p01            br-p01 ─ veth ─ 192.168.10.12/24
                          vx-p01 ═ VXLAN ═ vx-p01
                   eth1 10.0.0.0/31 ───── eth1 10.0.0.1/31
```

管理IFは各ノードの eth0。BridgeにはサービスIPを設定せず、端点にはサービス用デフォルトゲートウェイを設定しない。データvethはMTU 1600、Bridge、VXLAN、試験端点のvethは1500。VNI 10010をUDP 4789で運ぶ。全ゼロMACの自己FDBでARPなどを対向へ複製し、対向端点のMACはBridgeとVXLANのFDB双方に設定する。端点側のBridgeポートは送信元MACを学習する。

## 起動前

[共通環境構築手順](../../docs/environment-setup.md)に従い、固定版Docker、Containerlab、FRRイメージおよび観測ツールを準備する。以下はリポジトリルートから同じBashで実行する。PoCへの操作は対象名と構成を確認してから進め、途中でエラーが出た場合はそこで停止する。

```bash
topology="$PWD/poc/p01/topology.clab.yml"
image=$(awk '/^[[:space:]]+image:/ {print $2}' "$topology")
clab=/usr/local/bin/containerlab
a=clab-resilient-fabric-p01-vtep1
b=clab-resilient-fabric-p01-vtep2

sudo docker version
sudo "$clab" version
sudo docker image inspect "$image" --format '{{.Os}}/{{.Architecture}} {{json .RepoDigests}}'
sudo docker run --rm --network none --entrypoint /bin/sh "$image" -ec '
  for tool in ip bridge ping vtysh; do command -v "$tool"; done
  ip -Version
'
```

Ubuntuの `ip -4 route show table all`、`ip -6 route show table all`、Windowsの `Get-NetRoute`、Dockerの `docker network ls` と `docker network inspect` で、VPN接続時も含めて管理網の候補と照合する。専用ネットワーク名 `resilient-fabric-p01-mgmt`、IPv4 `172.20.20.0/24`、IPv6 `fd00:acf8:1::/64` を照合し、同名リソースや範囲の重複を解決してから進む。取得した経路表は公開用の証跡に転記しない。続いて対象名の既存ノードと管理ネットワークが無いことを確認する。

```bash
sudo docker ps -a --filter "name=$a" --filter "name=$b"
sudo docker network ls --filter name=resilient-fabric-p01-mgmt
# 上の一覧に同名リソースがなく、CIDR重複もなく、既存ラボディレクトリがない場合だけ続行
sudo "$clab" deploy -t "$topology"
sudo "$clab" inspect -t "$topology"
for node in "$a" "$b"; do
  timeout 30 bash -c '
    until sudo docker exec "$1" vtysh -d zebra -c "show version"; do sleep 1; done
  ' _ "$node"
  sudo docker exec "$node" vtysh -d zebra -c 'show interface eth1'
  sudo docker exec "$node" ip -d link show dev eth1
done
```

初回は全ゼロMACの `bridge fdb replace` が `RTNETLINK answers: Not supported` で停止した。VXLANデバイスの全ゼロMACには、対向VTEPの恒久エントリが不足するときだけ `append` する方式に修正し、再試験で合格した。ユニキャストには `replace` を使用する。同工程での観測結果。

初期化は両端の `eth1` が見えてから行う。内部名前空間を作成できない場合は原因を記録し、撤収して4コンテナ方式の検討に戻る。

```bash
sudo docker exec "$a" sh /p01/setup-network.sh vtep1
sudo docker exec "$b" sh /p01/setup-network.sh vtep2
sudo docker exec "$a" ping -I eth1 -c 3 -W 2 10.0.0.1
sudo docker exec "$b" ping -I eth1 -c 3 -W 2 10.0.0.0

for node in "$a" "$b"; do
  sudo docker exec "$node" ip -d link show
  sudo docker exec "$node" bridge link show
  sudo docker exec "$node" bridge fdb show dev vx-p01
  sudo docker exec "$node" ip netns exec p01-endpoint ip -4 route show
  sudo docker exec "$node" sh -ec '
    original=$(sysctl -n net.ipv4.ip_forward)
    trap "sysctl -w net.ipv4.ip_forward=$original" EXIT
    sysctl -w net.ipv4.ip_forward=1
    test "$(sysctl -n net.ipv4.ip_forward)" = 1
    sysctl -w "net.ipv4.ip_forward=$original"
    test "$(sysctl -n net.ipv4.ip_forward)" = "$original"
    trap - EXIT
  '
done
```

## VXLAN・MTU

別端末で以下を実行し、待受開始後に端点Pingを行う。フィルターは対象の外側IPv4アドレス対のみ。UDPポートでフィルターすると、UDPヘッダーを持たない後続フラグメントを取り逃す。観測時間は試験に合わせて30秒以内とする。

```bash
pid=$(sudo docker inspect --format '{{.State.Pid}}' clab-resilient-fabric-p01-vtep1)
test "$pid" -gt 0 &&
  sudo timeout --signal=INT 30 nsenter -t "$pid" -n tcpdump -ni eth1 -nn -e -vvv -s 0 \
  'ip and host 10.0.0.0 and host 10.0.0.1'
```

```bash
sudo docker exec "$a" ip netns exec p01-endpoint ping -I host-p01 -c 3 -W 2 192.168.10.12
sudo docker exec "$b" ip netns exec p01-endpoint ping -I host-p01 -c 3 -W 2 192.168.10.11
pid_a=$(sudo docker inspect --format '{{.State.Pid}}' "$a")
pid_b=$(sudo docker inspect --format '{{.State.Pid}}' "$b")
sudo nsenter --net="/proc/$pid_a/root/run/netns/p01-endpoint" \
  /usr/bin/ping -I host-p01 -M do -s 1472 -c 3 -W 2 192.168.10.12
sudo nsenter --net="/proc/$pid_b/root/run/netns/p01-endpoint" \
  /usr/bin/ping -I host-p01 -M do -s 1472 -c 3 -W 2 192.168.10.11
```

DF付きPingはUbuntuホストのiputilsを試験端点の名前空間で実行する。観測行には外側IPv4アドレス、UDP 4789、VNI 10010、内側EthernetのMAC、内側IPv4アドレス、長さ、Fragment Offset、MFフラグを残す。タグなしEthernetとIPv4オプションなしの条件で、内側IP 1500バイトに50バイトが加わり、外側IPは1550バイト。両方向でフラグメントオフセット0かつMFなしを確認する。Ethernetヘッダー込みのキャプチャ長とIP全長は別に扱う。

## 中途失敗の診断

部分設定が残る場合がある。再投入前に対象ノード内の `ip netns list`、`ip -d link show`、`ip -4 addr show`、`bridge link show`、`bridge fdb show dev vx-p01` を読み取り、失敗箇所と既存の型・所属・VNIを照合する。修正版の試行では `docker exec -i <対象ノード> sh -s -- <ノード役割> < poc/p01/setup-network.sh` で手元のスクリプトを渡した。整合しない場合は対象を確認して撤収する。自動復旧とロールバックは実装範囲外。

## 再実行と異常系

再実行は設定済みの両端で行い、同じ設定を適用した前後の差分と疎通を確認する。クリーンデプロイは撤収・再起動を含む別試験である。以下の各ブロックはエラー時に停止する。

```bash
(
  set -euo pipefail
  script="$PWD/poc/p01/setup-network.sh"
  snapshot() {
    sudo docker exec "$1" sh -ec '
      for dev in eth1 br-p01 vx-p01 access-p01; do ip -o link show dev "$dev"; done
      ip -d -o link show dev vx-p01 | sed -n "s/.*vxlan id \([0-9]*\).*/VNI=\1/p"
      ip -4 -o addr show dev eth1
      ip -n p01-endpoint -o link show dev host-p01
      ip -n p01-endpoint -4 -o addr show dev host-p01
      bridge link show
      bridge fdb show dev vx-p01 | grep -E " (static|permanent)$" | sort
      ip netns list
    '
  }
  for role in vtep1 vtep2; do
    node="clab-resilient-fabric-p01-$role"
    before=$(snapshot "$node")
    sudo docker exec -i "$node" sh -s -- "$role" < "$script"
    after=$(snapshot "$node")
    diff -u <(printf '%s\n' "$before") <(printf '%s\n' "$after")
  done
  sudo docker exec "$a" ip netns exec p01-endpoint ping -I host-p01 -c 2 -W 2 192.168.10.12
  sudo docker exec "$b" ip netns exec p01-endpoint ping -I host-p01 -c 2 -W 2 192.168.10.11
)
```

異常系はvtep1内の隔離名前空間だけで実施する。各ケースで終了コード1、期待する診断、設定スナップショットの一致を確認する。

```bash
(
  set -euo pipefail
  script="$PWD/poc/p01/setup-network.sh"
  fixture=p01-negative
  sudo docker exec "$a" ip netns add "$fixture"
  trap 'sudo docker exec "$a" ip netns del "$fixture"' EXIT

  trial() { sudo docker exec "$a" ip netns exec "$fixture" "$@"; }
  trial_snapshot() {
    trial sh -ec 'ip -d -o link show; ip -4 -o addr show; bridge fdb show | sort; ip netns list'
  }
  check_rejection() {
    local diagnostic=$1 before after output rc=0
    before=$(trial_snapshot)
    output=$(sudo docker exec -i "$a" ip netns exec "$fixture" sh -s -- vtep1 < "$script" 2>&1) || rc=$?
    after=$(trial_snapshot)
    printf 'rc=%s %s\n' "$rc" "$output"
    diff -u <(printf '%s\n' "$before") <(printf '%s\n' "$after")
    [[ "$rc" -eq 1 && "$output" == *"$diagnostic"* ]]
  }

  trial ip link add eth1 type veth peer name p01-peer
  trial ip addr add 10.0.0.0/31 dev eth1

  trial ip link add vx-p01 type bridge
  check_rejection 'expected interface type vxlan'
  trial ip link del vx-p01

  trial ip link add vx-p01 type vxlan id 10011 local 10.0.0.0 dev eth1 dstport 4789 nolearning
  check_rejection 'expected VNI 10010'
  trial ip link del vx-p01

  trial ip link add wrong-p01 type bridge
  trial ip link add vx-p01 type vxlan id 10010 local 10.0.0.0 dev eth1 dstport 4789 nolearning
  trial ip link set vx-p01 master wrong-p01
  check_rejection 'expected bridge membership br-p01'
)
sudo docker exec "$a" ip netns list
```

名前空間の一覧に `p01-negative` が残っていないことを確認する。

## 撤収

PoC専用管理網の接続先が指定の2台と一致すること、各コンテナの `P01_NODE`、生成ディレクトリを確認してから撤収する。部分起動の場合は一覧を確認して残った対象を特定する。

```bash
(
  set -euo pipefail
  lab=resilient-fabric-p01
  net="$lab-mgmt"
  lab_dir="$PWD/poc/p01/clab-$lab"
  ssh_conf="/etc/ssh/ssh_config.d/clab-$lab.conf"
  test -d "$lab_dir"

  network_id=$(sudo docker network inspect --format '{{.Id}}' "$net")
  bridge_if=$(sudo docker network inspect --format '{{index .Options "com.docker.network.bridge.name"}}' "$net")
  if [[ -z "$bridge_if" || "$bridge_if" == '<no value>' ]]; then
    bridge_if="br-${network_id:0:12}"
  fi
  attached=$(sudo docker network inspect --format '{{range .Containers}}{{println .Name}}{{end}}' "$net" |
    sed '/^$/d' | sort)
  [[ "$attached" == "$(printf '%s\n' "$a" "$b" | sort)" ]]

  for role in vtep1 vtep2; do
    node="clab-$lab-$role"
    [[ "$(sudo docker exec "$node" printenv P01_NODE)" == "$role" ]]
  done
  for node in "$a" "$b"; do
    namespaces=$(sudo docker exec "$node" ip netns list)
    if grep -Eq '^p01-endpoint([[:space:]]|$)' <<< "$namespaces"; then
      sudo docker exec "$node" ip netns del p01-endpoint
      namespaces=$(sudo docker exec "$node" ip netns list)
      ! grep -Eq '^p01-endpoint([[:space:]]|$)' <<< "$namespaces" || exit 1
    fi
  done

  sudo "$clab" destroy -t "$topology" --cleanup
  containers=$(sudo docker ps -a --format '{{.Names}}')
  networks=$(sudo docker network ls --format '{{.Name}}')
  host_namespaces=$(sudo ip netns list)
  if grep -Fxq -e "$a" -e "$b" <<< "$containers" ||
     grep -Fxq "$net" <<< "$networks" ||
     grep -Fq "$lab" <<< "$host_namespaces" ||
     ip link show dev "$bridge_if" >/dev/null 2>&1 ||
     grep -Fq "$lab" /etc/hosts ||
     [[ -e "$ssh_conf" || -L "$ssh_conf" || -e "$lab_dir" || -L "$lab_dir" ]]; then
    echo '停止: PoCの残存リソースあり' >&2
    exit 1
  fi
  echo 'PASS: PoCの残存リソースなし'
)
```

## P02への引き継ぎ

両ノードのzebraは応答した。`vtysh.conf` 欠落と `frr.conf` 処理警告は、P02の正式設定投入時に再確認する。P01の静的FDBはデータプレーン試験用で、EVPNによる遠隔FDB学習はP03で確認する。
