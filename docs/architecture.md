# Resilient Fabric Lab — ネットワーク基本設計書

- 文書版: v1.0（D01〜D05本人承認済み）
- 更新日: 2026-12-06
- 上位文書: `docs/requirements.md` v1.0（Q01〜Q50、R01〜R12承認済み）
- 対象: 初回リリース v1.0.0
- 状態: 設計段階。環境構築・実装・試験未実施。

## 1. 目的と設計原則

2-Tier IP Closを用いた小規模DCファブリックを構築し、eBGP/ECMP、L2 EVPN/VXLAN、テナント分離、単一Fabricリンク・Spine障害からの回復、Pythonによる運用確認を実証する。商用DCの性能や可用性を保証するものではない。

- 8ノード、8データリンク、2テナント。Spine/LeafはFRRとLinux、HostはLinux。
- UnderlayとOverlayの責務を分離し、管理ネットワークをサービス転送に利用しない。
- L3 VNI、IRB、Anycast Gateway、Multihoming、BFD、自動復旧は初回対象外。
- 初期構築と復旧に必要な設定はGitで管理する。任意機能を必須構築経路に組み込まない。

## 2. 論理構成

```mermaid
graph TD
 S1[spine1 AS65000] --- L1[leaf1 AS65001 / VTEP]
 S1 --- L2[leaf2 AS65002 / VTEP]
 S2[spine2 AS65000] --- L1
 S2 --- L2
 L1 --- A1[host-a1]
 L1 --- B1[host-b1]
 L2 --- A2[host-a2]
 L2 --- B2[host-b2]
 L1 -.-|EVPN/VXLAN logical overlay| L2
```

破線は論理的なOverlayであり物理リンクではない。Spine間・Leaf間の直接リンクは作らない。各Hostは単一Leafに収容されるため、Leaf停止・Host接続断に対する冗長性はない。

| ノード | AS | Loopback / Router ID | VTEP | 役割 |
|---|---:|---|---|---|
| spine1 | 65000 | 10.255.0.1/32 | なし | IPv4転送・EVPN中継 |
| spine2 | 65000 | 10.255.0.2/32 | なし | 同上 |
| leaf1 | 65001 | 10.255.0.11/32 | 10.255.0.11 | BGP・VTEP・L2収容 |
| leaf2 | 65002 | 10.255.0.12/32 | 10.255.0.12 | 同上 |

## 3. インターフェース設計（D01承認済み）

ContainerlabのLinuxノードを使用し、eth0を管理用、eth1以降をデータ用とする。実際の名称はPoCで確認する。

| リンク | A側 IF / IP | B側 IF / IP | MTU |
|---|---|---|---:|
| F01 | spine1 eth1 / 10.0.0.0/31 | leaf1 eth1 / 10.0.0.1/31 | 1600 |
| F02 | spine1 eth2 / 10.0.0.2/31 | leaf2 eth1 / 10.0.0.3/31 | 1600 |
| F03 | spine2 eth1 / 10.0.0.4/31 | leaf1 eth2 / 10.0.0.5/31 | 1600 |
| F04 | spine2 eth2 / 10.0.0.6/31 | leaf2 eth2 / 10.0.0.7/31 | 1600 |
| H01 | leaf1 eth3 / L2 br10 | host-a1 eth1 / 192.168.10.11/24 | 1500 |
| H02 | leaf1 eth4 / L2 br20 | host-b1 eth1 / 192.168.20.11/24 | 1500 |
| H03 | leaf2 eth3 / L2 br10 | host-a2 eth1 / 192.168.10.12/24 | 1500 |
| H04 | leaf2 eth4 / L2 br20 | host-b2 eth1 / 192.168.20.12/24 | 1500 |

HostのサービスIFにデフォルトゲートウェイを設定しない。Docker管理IFの既定経路はサービス到達性の証明に用いない。管理サブネットはWSL/VPN/LAN/Dockerとの重複確認後に固定する。IPv4 forwardingはルータで有効化、Hostでは無効を基本とする。逆方向パスフィルタ等がECMPを阻害しないか確認し、必要な変更のみ記録する。

## 4. Underlay

同一の4 TCP BGPセッションでIPv4 UnicastとL2VPN EVPN AFを有効化する。ピアはF01〜F04の直結IP。BGP Router IDはLoopback。FRRのzebra/bgpdを使用する。初期BGPタイマーは採用版の既定値を記録し、BFDは使用しない。

### 4.1 IPv4経路ポリシー

| 方向 | 許可対象 | 備考 |
|---|---|---|
| Leaf→Spine | 当該LeafのLoopback /32のみ | 他Spine経由の経路を再広告しない |
| Spine→Leaf | 当該SpineのLoopback、対向LeafのLoopback | 受信元Leaf自身の経路を除外する設計を基本とする |
| 双方向 | 上記以外は拒否 | 管理・Host・default・接続リンク経路を広告しない |

受信側も対応するprefix-listで制限する。Loopbackは明示的network広告を基本とする。全Connectedのredistributeはしない。Spine間Loopback到達性は不要（R02）。Leaf同士のLoopback到達性は双方向必須。Leaf→各Spine、各Spine→Leafも正常時に確認する。

### 4.2 ECMP

Leafの対向VTEP /32に対し最大2経路を許可する。Spine共通ASにより対向Leaf経路のAS_PATHが揃うことを利用する。BGP RIBとLinux FIB双方を確認する。

| 観測点・宛先 | AS_PATH（正常時） | 期待Next Hop集合 |
|---|---|---|
| leaf1 → 10.255.0.12/32 | 65000 65002 | 10.0.0.0, 10.0.0.4 |
| leaf2 → 10.255.0.11/32 | 65000 65001 | 10.0.0.2, 10.0.0.6 |

同一AS_PATHだけではmultipath成立を保証しない。FRRのmaximum-paths 2を候補とし、他の選択条件も確認する。multipath-relaxは原則不要。単一Pingは到達性の確認であり負荷分散の証明ではない。複数フローで補足確認する場合はハッシュ設定、外側UDP送信元ポート、各リンクの観測を記録する。

## 5. Overlay

SpineはeBGP EVPN経路の中継のみを行い、VNI/Bridge/VTEPは配置しない。LeafはType 2（MAC、必要に応じIP）とType 3（IMET）を広告する。Type 1/4/5は対象外。Spineの中継で元LeafのVTEP Next Hop、RT、VXLAN encapsulation属性を保持し、通常のAS_PATHによるループ防止を維持する。iBGP RRやIPv4 AFのNext Hop操作を流用しない。

SpineにローカルVNIがなくても必要なEVPN経路を保持・再広告できることをPoCで確認する。EVPN専用のポリシー、Next Hop unchanged、RT保持等のCLIと適用範囲は固定FRR版で確認する。設定名の存在だけでEVPN動作を保証しない。無条件allowas-in、AS override、ループ防止無効化を回避する。

| テナント | 論理VLAN | VNI | Bridge | VXLAN IF | RT import/export |
|---|---:|---:|---|---|---|
| A | 10 | 10010 | br10 | vxlan10010 | 65000:10010 |
| B | 20 | 10020 | br20 | vxlan10020 | 65000:10020 |

| Leaf | AのRD | BのRD |
|---|---|---|
| leaf1 | 10.255.0.11:10 | 10.255.0.11:20 |
| leaf2 | 10.255.0.12:10 | 10.255.0.12:20 |

VLAN IDは論理識別用。初期構成はタグなしアクセスポートとVNIごとの独立Bridge。Bridge/VXLAN IFにサービスL3アドレスを設定しない。VTEPはLeaf Loopback、UDP宛先4789。Type 3に基づくHead-End ReplicationでBUMを配送する。Underlay multicastや静的remote VTEPは使用しない。

### 5.1 LinuxとFRRの役割

- Host側Bridgeポートは動的MAC学習を有効にする。
- VXLANデバイスの動的VTEP学習（nolearning）とVXLAN側BridgeポートのMAC学習を無効化する。
- FRR zebraがNetlink経由でLinuxのローカルMAC情報を取得し、bgpdがEVPN広告・受信を行う。遠隔MAC/FDBへの反映を実測する。
- ARP suppressionは必須とせず、初期は通常のARP/BUM転送を利用する（D03承認済み）。MAC-only Type 2を許容し、IP付きType 2を一律必須にしない。
- Bridge間の接続・ルーティングを作らない。管理IFをBridgeに所属させない。

### 5.2 パケットフロー例

host-a1→host-a2: ARPがbr10からVNI10010へ複製され、対向VTEPへ到達する。MAC学習後は遠隔MACのFDBに基づきleaf1がVXLANカプセル化（外側IP 10.255.0.11→10.255.0.12）。Underlay FIBでいずれかのSpineを経由し、leaf2が非カプセル化してbr10からhost-a2へ転送する。VNI10020へは転送しない。

### 5.3 MTU

Host/Host接続IF/Bridge/VXLAN MTU=1500、Fabric MTU=1600。IPv4 outer 20 + UDP 8 + VXLAN 8 + inner Ethernet 14 = 50 bytes（タグなし、IP optionsなし）。1500B inner IPに対してouter IPは1550B。outer EthernetヘッダーはIP MTUに含めない。`ping -M do -s 1472`で両テナントのIPv4疎通を検証し、必要に応じて外側パケットのフラグメント有無も確認する。

## 6. 障害設計

| 状態 | BGPセッション | leaf1→leaf2 FIB NH | leaf2→leaf1 FIB NH |
|---|---:|---|---|
| 正常 | 4 | .0, .4 | .2, .6 |
| F01停止・収束後 | 3 | .4 | .6 |
| spine1停止・収束後 | 2 | .4 | .6 |
| 復旧後 | 4 | .0, .4 | .2, .6 |

Next Hopは10.0.0.xの末尾表記。両障害で両テナント疎通が回復し分離が維持されることを期待する。無瞬断は保証しない。F01停止はleaf1 eth1のadmin down/up。spine1停止・復旧はContainerlabのノード単位stop/startを第一候補とする（対応版でリンク保存・復元を確認）。docker stop/startは比較候補。通常の停止と電源断を区別する。単一ノード復旧不能時、全体再構築は環境復元でありIT13合格にはしない。

各障害3回、前後各10秒以上、200ms Ping、約1秒BGP/FIB観測、300秒上限。両テナントの送信元データIFを指定する。回復は最初の連続5成功の先頭時刻とし、確認時刻も保存する（D05承認済み）。無損失なら観測上ロスなしとし、0ms保証をしない。全試行の生データと失敗を記録する。

## 7. 運用自動化設計

`expected-state.yml`を期待値の正本とし、`scripts/validate.py`は取得・解析・判定・出力を分離する。Docker inspect / exec、FRR JSON、ip/bridge JSON、pingを使用する。コマンドは引数配列・対象ラボ限定・shell=Falseを基本とする。

| HC | 主な期待値 | 取得方法候補 |
|---|---|---|
| 01 | 8ノード稼働 | docker inspect |
| 02 | 4 FabricリンクUP（両端） | ip -j link |
| 03/06 | 4 BGP TCPセッション、両AFで有効・確立 | vtysh summary JSON |
| 04 | R02のLoopback到達性 | 送信元Loopback指定ping、経路確認 |
| 05 | 双方向の正しいNext Hop集合 | ip -j route、必要に応じnexthop object |
| 07 | Type 2/3、正しいRT/RD/Next Hop | vtysh EVPN JSON、疎通でMAC学習後 |
| 08 | 各Leafの2 VNI・Bridge所属、遠隔FDB | ip -j -d link、bridge -j fdb |
| 09/10 | 同一テナント双方向疎通 | データIF指定ping |
| 11 | 構成上の分離・非破壊確認 | bridge所属、RT/VNI確認。厳密試験はIT10 |
| 12 | 1500B IPv4転送 | DF付きping |

判定: PASS=期待一致、WARN=正しい残存経路による疎通維持と冗長性低下、FAIL=機能不成立・想定外経路、ERROR=取得不能/解析不能。停止ノード依存項目は理由付き未評価としPASSにしない。集約優先順位はERROR > FAIL > WARN > PASS、終了コード2/1/1/0。厳密なL2分離は別試験の実績として扱い、通常ValidatorのPASSと混同しない。全体120秒上限、30秒目標、個別上限は要件参照。タイムアウト時も部分結果を保存する方針。

## 8. 構築・再現性・安全性

- WSL2 Ubuntu（24.04 LTS候補）、Docker Engine、Containerlab、固定版FRRイメージ、固定版Hostイメージ。Python 3.12候補。具体版はPoC後に固定。
- `topology.clab.yml`でノード・リンク・設定マウント・初期化を定義。`configs/`にFRR設定、`scripts/setup-network.sh`にLinux初期化を保持する。
- 初期化の実行タイミングはリンク生成後とし、ノード再起動でも必要な設定が再適用される方式を詳細設計で確定する。FRR起動とLinux IF生成の順序、再実行時の挙動を検証する。
- 管理ネットワークからデータ経路への漏洩を防ぐ。外部BGPピアを作らない。Docker API外部公開禁止。特権・capabilityは必要な範囲で確認する。
- 既存環境を破壊しないよう対象ラボ名・ノード名を確認してから操作する。現職の情報・認証情報は使用しない。

## 9. 受入試験・要件トレーサビリティ

| 試験 | 内容 | 対応要件 |
|---|---|---|
| IT01/02 | 8ノード・4 Fabricリンク | Q04–06,Q11 |
| IT03/04/05 | BGP・Loopback・ECMP | Q12–15,R02,R07 |
| IT06/07 | EVPN・VXLAN・FDB | Q16/17/19,R01/R03 |
| IT08/09/10 | テナント双方向・厳密L2分離 | Q18,R06 |
| IT11 | MTU | Q20 |
| IT12/13 | リンク断・Spine停止各3回、復旧 | Q24–27,R05/R09 |
| IT14 | Validator正常/異常/取得失敗 | Q21–23,Q34–36,R08 |
| IT15 | クリーンデプロイ2回 | Q31/32,R04 |

IT10では異なるテナントに一時同一サブネットIPを設定し、ARP・L2フレームを観測する。同一テナント成功を正の対照とし、同一Leaf内およびLeaf間の分離を確認する。終了後IP・キャッシュを復元し正常性を再確認する。単体テスト22件目安、統合15項目、Quality Gate 8項目は上位文書に従う。CIは推奨機能。

## 10. 初期PoCと設計確定条件

| 順序 | 検証 | 合格条件 |
|---|---|---|
| P01 | WSL2/Docker/veth/Bridge/VXLAN | ラボ内でL2/カプセル化転送が成立 |
| P02 | 4ルータUnderlay | 4セッション、両方向2 Next Hop |
| P03 | 1 VNI EVPN | Type2/3、RT、VTEP Next Hop、FDB、疎通 |
| P04 | 2 VNI分離 | IT10の正負対照成立 |
| P05 | Spine停止・単独復旧 | 残存Spine通信、元のリンク・設定復帰 |

PoCの結果によりCLI、イメージ版、初期化手順、管理サブネットを詳細設計へ反映する。必須要件を変える場合は本人承認を得る。工数は70時間基準、80〜100時間をリスク見積もりとし、Ansible・監視は別枠。

## 11. 基本設計レビュー承認記録（2026-12-06）

1. eth0管理・eth1/2 Fabric・Leaf eth3/4 HostというIF割当。
2. IPv4 AFのLoopback限定広告・Leafを中継経路にしないポリシー。
3. ARP suppressionなしを初期案とし、MAC-only Type 2を許容すること。
4. Containerlab stop/startを単一Spine復旧の第一候補とすること。
5. 連続5回成功を通信回復判定に用いること。

D01〜D05は全件本人承認済み（変更・補足なし）。実装・性能の検証結果ではない。

## 12. 参照資料

- FRR EVPN: https://docs.frrouting.org/en/latest/evpn.html
- FRR BGP: https://docs.frrouting.org/en/latest/bgp.html
- FRR Route Maps: https://docs.frrouting.org/en/latest/routemap.html
- Containerlab Linux: https://containerlab.dev/manual/kinds/linux/
- Containerlab stop/start: https://containerlab.dev/cmd/stop/ / https://containerlab.dev/cmd/start/
- Containerlab deploy: https://containerlab.dev/cmd/deploy/
- RFC 7938: https://www.rfc-editor.org/rfc/rfc7938
- RFC 3021: https://www.rfc-editor.org/rfc/rfc3021
- RFC 7432: https://www.rfc-editor.org/rfc/rfc7432
- RFC 7348: https://www.rfc-editor.org/rfc/rfc7348
- RFC 8365: https://www.rfc-editor.org/rfc/rfc8365

参照資料は設計の根拠。最新版の文書に記載された機能が採用する固定版で利用可能かは別途確認する。
