# P08 総合統合試験・本人操作手順

**状態：実施前。** 本人とレビュー担当者が図・手順を確認した後に実行する。
操作対象はP08 Worktreeの `topology.clab.yml` が定義するラボだけ。
sudo、ラボ起動・撤収、一時IP・Neighbor、IF停止・復元は本人が操作する。
IT12・IT13はP05保留。IT14のF01停止を性能試行に計上しない。

## 実施順序

| 回 | 操作順 | 合格条件 |
|---|---|---|
| 1 | 事前照合 → 構築 → IT01〜11 → IT14の4ケース → 正常確認 → 撤収 → 残存確認 | IT01〜11とIT14が期待どおり、障害・一時設定を復元、残存なし |
| 2 | 事前照合 → 同じ文書の手順で再構築 → 構成・経路・疎通・Validator正常 → 撤収 → 残存確認 | 1回目の一時状態に依存せず、未記載の設定を加えず再現、残存なし |
| 共通 | 同じコミットのpytest・Ruff。既存CI結果と区別 | ローカルで全件合格。CIは該当するコミットとRunを記録 |
| IT15 | 2回の独立した構築と撤収の結果を照合 | 各回の構成と正常性が一致し、各回が完全に撤収できた場合だけPASS |

日付、開始・終了時刻、Base/HEAD、未コミット差分、環境各版、固定Digest、期待値、
実測、終了コード、PASS/FAIL/未実施と理由を記録する。構築後に説明書外の操作が必要なら
手順の再現性に影響するため別記録し、その回を事後に合格へ変更しない。
2回とも同一WSL内の再構築であり、第三者環境での独立再現は未検証。

## 起動前の照合

1. P08のパス、ブランチ、HEADを照合する。P05・P06・P07で同名ラボが稼働していないことを確認する。
2. [環境構築手順](environment-setup.md)の版・Digestを照合する。Windows・WSL・VPNの経路とDocker IPAMで管理IPv4/IPv6および両TenantのサービスCIDRを照合する。
3. ローカルDockerの全コンテナ名とネットワーク名、`ip netns list`、`ip -br link show type bridge`、`/etc/hosts`、`/etc/ssh/ssh_config.d/`、各Worktreeの生成ディレクトリを確認する。取得不能、対象の残存、衝突があれば停止し、所有者を特定する。
4. `command -v ip bridge ss tcpdump nsenter timeout` とホストの `/usr/bin/ping -V` を確認する。必要なら `ping -h` で `-M` 対応を確認する。環境差がある場合は先に記録して停止する。
5. 各回・各ケースのログは `umask 077` を設定し、Git作業ツリー外の新規ディレクトリに保存する。生ログ・PCAPは非公開で保全し、公開候補には試験IDと必要最小限の集計だけを写す。

本手順の各段階で対象または期待値が一致しなければ次に進まない。
IT14やIT10で止めた場合は、確認済みの逆操作で自身が追加した対象だけを復元する。

## 試験台帳

2026年12月27日のP08実測ではIT01〜11・14・15がPASS。IT12・13はP05保留で未完了。[秘匿済み実測要約](../evidence/p08-integration.md)を参照。過去の証跡は回帰比較の根拠として参照する。
時間は見積もりで、IT01〜11の観測時間はIT15の2回に含む。

| IT | 確認と期待値 | 過去の根拠 | 目安 |
|---|---|---|---:|
| 01 | deploy・inspectで8台と8リンク、Docker所属と固定Digest一致 | P04・P06 | 5分 |
| 02 | Fabric 4本の両端UP・キャリアあり、対向ifindexと /31・MTU 1600一致。アクセス4本も照合 | P02・P04・P06 | 3分 |
| 03 | IPv4 Unicastで4セッション・8端点、期待するLoopback受入・広告だけ | P02・P06 | 5分 |
| 04 | 送信元Loopback固定の10方向成功。Spine間は除外 | P03・P06 | 3分 |
| 05 | Linux FIBとNext Hop Objectを展開。leaf1は .0/eth1・.4/eth2、leaf2は .2/eth1・.6/eth2。gatewayは10.0.0.x | P02・P06 | 4分 |
| 06 | EVPN AF、Type 2/3、RD/RT、元VTEP Next HopをVNI別に照合 | P03・P04・P06 | 5分 |
| 07 | 各LeafでVNI 10010/10020、Bridge、遠隔FDB・HER一致 | P04・P06 | 5分 |
| 08 | Tenant A 双方向。サービスIF直結、送信元指定 | P04・P06 | 2分 |
| 09 | Tenant B 双方向。同上 | P04・P06 | 2分 |
| 10 | ARP 8、未知ユニキャスト4以上。正の対照、全4観測点、対象フレーム非到達、dropなし、一時状態復元 | P04 | 25〜35分 |
| 11 | DF付き1472バイトPing 4方向。内側1500、外側IPv4 1550、UDP 4789、VNI、offset 0・MF 0を観測 | P04・P06 | 4〜8分 |
| 12 | F01断・復元の有効試行各条件3回。S01-01だけ有効。P08のIT14から算入しない | P05一時保留 | 別枠 |
| 13 | spine1単独停止・復旧3回。全体再構築による代替判定なし。S02 0/3 | P05一時保留 | 別枠 |
| 14 | PASS/0、WARN/1、FAIL/1、ERROR/2を再確認。異常ケースごとに正常復帰 | P06 | 20〜30分 |
| 15 | 残存なしから構築・検証・撤収を2回 | P08で同一WSL環境の2回を確認 | 約110分＋異常系確認 |

[P08実測要約](../evidence/p08-integration.md) ·
[承認済み試験仕様](detailed-design.md#5-試験仕様)

## IT14の操作と復元

開始前にIT10の一時IP・Neighborが残っていないことを確認する。
次は同一Bashセッションで使用する採取関数。各ファイルの新規作成を確認し、終了コードを別ファイルに残す。

```bash
sudo -v
umask 077
out=$(mktemp -d /tmp/p08-it14.XXXXXXXX)
capture() {
  local phase=$1 rc=0
  test ! -e "$out/$phase.json"
  sudo -n /usr/bin/python3 -B scripts/validate.py --json-out "$out/$phase.json" \
    >"$out/$phase.log" 2>&1 || rc=$?
  printf '%s\n' "$rc" >"$out/$phase.rc"
  cat "$out/$phase.log"
}
capture normal
```

`normal` は全HC PASS、未評価なし、終了0。JSONの判定と `.rc` が一致することを確認する。

1. **F01縮退**。leaf1とspine1のコンテナをInspectし、完全ID、ラベル、稼働PID、`SandboxKey` と `/proc/<PID>/ns/net` の一致を照合する。両方のeth1がvethで対向ifindexが相互一致し、leaf1が10.0.0.1/31、spine1が10.0.0.0/31、両端MTU 1600かつUPであることを確認する。取得した完全IDを `leaf_id` に設定する。**停止前に下記の復元コマンドを手元に控える**。
   - 停止は `sudo docker --host unix:///var/run/docker.sock exec "$leaf_id" ip link set dev eth1 down`。
   - 収束後に `capture f01`。期待はWARN/1、両Tenantの疎通PASS、両Leafの残存Next Hopは .4/eth2 と .6/eth2。時刻は操作記録に使い、収束性能の計算へ流用しない。
   - 復元は `sudo docker --host unix:///var/run/docker.sock exec "$leaf_id" ip link set dev eth1 up`。両端UP・キャリアを確認し、BGP TCP 4本、ECMP各2本の回復後に `capture f01-restored`。全HC PASS・終了0まで次へ進まない。異常中断でも復元を先に行う。
2. **Tenant A機能異常**。同じ識別をhost-a1について行い、サービスeth1の192.168.10.11/24、leaf1 eth3/br10との相互ifindex、UPを照合する。完全IDを `host_id` に設定し、復元コマンドを先に控える。
   - `sudo docker --host unix:///var/run/docker.sock exec "$host_id" ip link set dev eth1 down` の後に `capture tenant-a`。HC09 FAIL・HC10 PASS、総合FAIL/1が期待値。
   - `sudo docker --host unix:///var/run/docker.sock exec "$host_id" ip link set dev eth1 up` で復元。サービスIF、両Tenant・EVPN/FDBを確認し `capture tenant-a-restored`。全HC PASS・終了0まで次へ進まない。
3. **取得異常**。空ディレクトリを1回の実行だけPATHに指定する。システムのPATHやDockerの状態は維持する。

```bash
mkdir "$out/empty-path"
fault_rc=0
sudo -n /usr/bin/env PATH="$out/empty-path" /usr/bin/python3 -B \
  scripts/validate.py --json-out "$out/acquisition.json" \
  >"$out/acquisition.log" 2>&1 || fault_rc=$?
printf '%s\n' "$fault_rc" >"$out/acquisition.rc"
capture acquisition-restored
```

取得異常の期待はHC01 ERROR、HC02〜12は理由と依存先付き未評価、総合ERROR/2。
通常PATHの再実行は全HC PASS・終了0。全ケースの結果とログを照合する。
120秒付近のタイムアウト精度は未検証として扱う。

## 対象限定の撤収

- `docker inspect` で対象8台のIDとネットワーク名前空間パスを保存し、`docker network inspect resilient-fabric-lab-mgmt` の接続先がこの8台と一致することを照合する。管理Bridgeはネットワーク設定の名前か `br-<ネットワークID先頭12桁>` を控える。
- 操作前にWorktreeとトポロジーファイルを再確認し、本人が `sudo /usr/local/bin/containerlab destroy -t "$(pwd -P)/topology.clab.yml" --cleanup` を実行する。
- Dockerコンテナ・管理網、記録した名前空間パス、Bridge、hostsとSSHの対象エントリ、生成ディレクトリの残存を確認する。対象外リソースの削除は行わない。残存時は記録して停止する。

## 旧READMEの実機観測手順

以下はP04で使用した観測手順を移したもの。P08での結果は別途記録する。
起動・固定環境照合は[Quick Start](../README.md#10-quick-start)と上記の手順を使う。
観測用シェルで、次を定義する。キャプチャは実施前に全観測点のPIDとIFを同定する。

```bash
sudo -v
lab=resilient-fabric-lab
d=(sudo -n docker --host unix:///var/run/docker.sock)
routers=(spine1 spine2 leaf1 leaf2)
n() { "${d[@]}" exec "clab-$lab-$1" "${@:2}"; }
```

### Underlay、OverlayとFDB（T02–T04、T08）

```bash
for role in "${routers[@]}"; do
  n "$role" vtysh -c 'show bgp ipv4 unicast summary'
  n "$role" vtysh -c 'show bgp l2vpn evpn summary'
  n "$role" vtysh -c 'show bgp l2vpn evpn route json'
done
for role in leaf1 leaf2; do
  n "$role" ip -j -4 route show table main
  n "$role" ip -j nexthop show
  for vni in 10010 10020; do
    n "$role" vtysh -c "show evpn vni $vni"
    n "$role" vtysh -c "show bgp l2vpn evpn route vni $vni type 3 json"
    n "$role" vtysh -c "show bgp vni $vni type 2 mac json"
    n "$role" bridge -j fdb show dev "vxlan$vni"
  done
  n "$role" bridge -j fdb show br br10
  n "$role" bridge -j fdb show br br20
done
```

各隣接の `show bgp ipv4 unicast neighbors <peer> routes json` と `advertised-routes json`、EVPN AFの同等出力も採取する。IPv4 TCP 4本、両端8観測、P02の許可集合とNext Hop Objectまで解決したECMP集合を確認。Loopback到達性は送信元Loopback指定のPingでLeaf間2方向とLeaf–Spine間8方向を確認する。過去のP04では固定版でType 3のVNI別RIBとType 2のVNI別MACテーブルを取得できた。コマンドエラーやJSON解析失敗は取得失敗として記録する。Host送信前にType 3/HERを採取し、Host MAC・Type 2・VNI取込・Bridge FDB・VXLAN FDBを照合する。初回学習のフレームが見えなければ未観測として記録する。T08では静的照合、正常経路の実測、異常経路拒否の実測を別欄に記録する。異常経路注入は承認範囲外。A/B交差RTは拒否対象で、未知の追加RTの厳密な集合照合は対象外。

### 両Tenant通信・MTU（T05–T06）

HostのPIDを取得し、WSL側既存コマンドを対象名前空間で使う。例はA1からA2。逆方向とBの両方向もIP・ノードを置き換えて実施する。

```bash
pid=$("${d[@]}" inspect -f '{{.State.Pid}}' "clab-$lab-host-a1")
test "$pid" -gt 0
sudo nsenter -t "$pid" -n ip -4 route get 192.168.10.12 from 192.168.10.11 oif eth1
sudo nsenter -t "$pid" -n /usr/bin/ping -n -I eth1 -c 2 -W 2 192.168.10.12
sudo nsenter -t "$pid" -n /usr/bin/ping -n -I eth1 -M do -s 1472 -c 2 -W 2 192.168.10.12
```

送信前に各HostのアクセスIFとLeafの両Fabric IFで `timeout --signal=INT 30s tcpdump -ni <IF> -e -vvv -s 0 -l <filter>` を対象名前空間で開始する。外側は `ip and host 10.255.0.11 and host 10.255.0.12`、アクセス側は対象ARP/ICMPを採取する。起動確認後に送信し、ARP要求・応答、既知MAC、VNI、UDP 4789、内側IPv4 1500、外側IPv4 1550、Ethernet 1564（FCS除外）、offset 0・MF 0を照合する。対象が片側で欠落する場合はインターフェース・観測窓を再確認する。

### 厳密な分離（T07）

A→BではB1/B2に `192.168.10.201/24`・`192.168.10.202/24`、B→AではA1/A2に `192.168.20.201/24`・`192.168.20.202/24` を、各方向群ごとに設定・復元する。送信元4台それぞれから同一Leaf・対向Leafを試し計8ケースとする。全HostのIPv4・経路・Neighbor・MACを採取し、対象IP/経路/Neighborの既存状態と衝突があれば停止する。正対照で動的Neighborを消す場合は相手IPの1件に限定し、静的エントリがあればその試行を止める。

| ID | 送信元 → 対象 | 一時宛先IP |
|---|---|---|
| ARP-01 / UNI-01 | a1 → b1 | 192.168.10.201 |
| ARP-02 / UNI-02 | a1 → b2 | 192.168.10.202 |
| ARP-03 | a2 → b2 | 192.168.10.202 |
| ARP-04 | a2 → b1 | 192.168.10.201 |
| ARP-05 / UNI-03 | b1 → a1 | 192.168.20.201 |
| ARP-06 / UNI-04 | b1 → a2 | 192.168.20.202 |
| ARP-07 | b2 → a2 | 192.168.20.202 |
| ARP-08 | b2 → a1 | 192.168.20.201 |

ARPとUNIは独立した観測窓で実施する。UNIでは送信元TenantのBridgeで宛先MACが未知であることを読み戻してから送信する。
各ケースの前に全4 Hostの `eth1` で対象PIDを照合し、`tcpdump -ni eth1 -e -vvv -s 0 -l 'arp or icmp'` を上限30秒で開始する。全点の起動メッセージを確認してから送信し、最終送信後5秒を確保する。対象ARPを送信元と同一Tenant対向Hostで捕捉し、両異Tenant Hostで0件であることを確認する。Ethernet src、ARP opcode・SHA・SPA・TPAと時刻で照合する。同じ観測窓でA内・B内の正対照を実施し、宛先Neighborを確認して必要時に対象動的エントリのみ消去し、実際のARP要求・応答とPing成功を採取する。未起動・早期終了・ドロップありの場合は判定を無効とする。

以下はA1→B1での一時設定と復元の例。独立した観測窓で実施する際は、事前の衝突・FDB・キャプチャ条件を各回で確認する。 `src_pid` と `dst_pid` は上記と同様に検証済みのコンテナから取得する。実行前に一時IPと対象Neighborの不在を確認する。先に復元処理を定義し、端末中断時に備えて対象PID・ノード名・IPを手元に記録する。

```bash
(
  set -euo pipefail
  temp=192.168.10.201
  src=192.168.10.11
  src_ns=(sudo nsenter -t "$src_pid" -n)
  dst_ns=(sudo nsenter -t "$dst_pid" -n)
  added_ip=0
  added_neighbor=0
  cleanup() {
    local result=0
    if (( added_neighbor )); then
      "${src_ns[@]}" ip -4 neigh del "$temp" dev eth1 || result=1
    fi
    "${src_ns[@]}" ip -4 neigh flush to "$temp/32" dev eth1 || result=1
    if (( added_ip )); then
      "${dst_ns[@]}" ip -4 addr del "$temp/24" dev eth1 || result=1
    fi
    return "$result"
  }
  trap 'rc=$?; trap - EXIT; cleanup || exit 2; exit "$rc"' EXIT
  trap 'exit 130' INT
  trap 'exit 143' TERM
  test -z "$("${src_ns[@]}" ip -4 neigh show to "$temp/32" dev eth1)"
  "${dst_ns[@]}" ip -4 addr add "$temp/24" dev eth1
  added_ip=1
  route=$("${src_ns[@]}" ip -4 route get "$temp" from "$src" oif eth1)
  printf '%s\n' "$route"
  [[ " $route " == *' dev eth1 '* && " $route " != *' via '* ]]
  if "${src_ns[@]}" /usr/bin/ping -n -I eth1 -c 1 -W 2 "$temp"; then
    echo '停止。異Tenant宛てPingに応答あり' >&2
    exit 1
  else
    test "$?" -eq 1
  fi

  # 独立したユニキャスト副試験の例。dst_macは対象Hostのeth1実測値。
  "${src_ns[@]}" ip -4 neigh flush to "$temp/32" dev eth1
  "${src_ns[@]}" ip -4 neigh add "$temp" lladdr "$dst_mac" nud permanent dev eth1
  added_neighbor=1
  if "${src_ns[@]}" /usr/bin/ping -n -I eth1 -c 1 -W 2 "$temp"; then
    echo '停止。異Tenant宛てユニキャストに応答あり' >&2
    exit 1
  else
    test "$?" -eq 1
  fi
)
```

ユニキャスト副試験はA→BとB→Aの同一Leaf・対向Leafの各1ケース以上。試験前に送信元Leafの各Bridge/VXLAN FDBを採取し、対象MACが送信元Bridgeで既知か未知かを記録する。静的Neighborはフレームの宛先MACを固定する。送信元eth1のEthernet宛先MAC・IPv4 src/dst・ICMP ID/seqを特定し、異Tenant両点で同じフレームが0件であることを確認する。同一Tenant宛て正常ユニキャストを正対照とする。キャプチャと経路の不備・漏えい・復元失敗時は停止する。異常中断でtrapが実行できない場合は対象を再同定し、この試行が追加した `ip neigh del <一時IP> dev eth1` と `ip addr del <一時IP>/24 dev eth1` だけを手動で実施する。終了後に一時IPと対象Neighborの不在、ベース経路、両Tenantの通常疎通、VNI別RIBとFDBを再確認する。
