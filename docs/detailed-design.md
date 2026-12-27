# Resilient Fabric Lab — 詳細設計書

- v1.0（DD01〜DD06本人承認済み） / 2026-12-06
- 上位: requirements.md v1.0、architecture.md v1.0、design-decisions.md v1.0
- 状態: 未実装・未検証。固定版のCLI/JSON仕様はPoCで確定する。
- 本書は承認済みの実装用補助文書。承認済みの6主要文書に無断で必須成果物を追加しない。最終的にはarchitecture.mdへ統合可能。

## 1. 実装単位とファイル

| 単位 | ファイル | 合格条件 |
|---|---|---|
| P01 | topology.clab.yml, scripts/setup-network.sh | WSL2/Docker/veth/bridge/VXLAN疎通 |
| P02 | configs/{spine1,spine2,leaf1,leaf2}/frr.conf, daemons | IPv4 BGP4本、双方向FIB2経路 |
| P03 | 同上、setup-network.sh | VNI10010、Type2/3、RT/NH/FDB、疎通 |
| P04 | configs/hosts/, 同上 | VNI10020追加、分離試験 |
| P05 | docs/failure-tests.md | 単独停止・復旧可能 |
| Validator | expected-state.yml, scripts/validate.py | HC01〜12（HC11厳密試験別） |
| 品質 | tests/test_validate.py, tests/fixtures/, pyproject.toml, requirements.txt | pytest全件合格、Ruff |
| CI（推奨） | .github/workflows/ci.yml | push/PRで静的解析・単体試験 |

P01の実機PoCは `poc/p01/` 配下に分離した。この表のルート側ファイル名は正式構成の配置を示す。P01の実行手順は [PoC README](../poc/p01/README.md) を参照。

## 2. Containerlabと初期化

lab name: resilient-fabric-lab。Linux kindで8ノード、8リンクを定義。FRR/Hostイメージはタグまたはdigest固定、実行前にiproute2/bridge/ping/vtyshの有無を確認する。設定と初期化スクリプトは読み取り専用マウントを基本とし、FRRの起動時書き込みが必要ならコンテナ内へコピーする。管理ネットワークは重複確認後に固定。外部ポート公開なし。必要権限はPoCで確認し記録する。

リンク割当とIPはarchitecture.md §3を正本とする。初期化はリンク生成後に行う。FRR起動・リンク生成・Linux設定の順序は実イメージで検証し、タイムアウト付きの準備確認を行う。再実行時は既存IFの型・VNI・所属を確認し、同じ設定なら変更不要、異なる設定ならエラーとして止める。無関係IFや管理IFを削除しない。ノード再起動時にも必要な初期化を再適用できる手順を用意する。

### Linux設定
- Router: loに承認済み/32、eth1/2に/31、MTU1600、UP。IPv4 forwarding有効。rp_filterがECMPを阻害する場合は対象IF・ネット名前空間内のみ調整。
- Leaf: br10/br20、vxlan10010/vxlan10020（local VTEP、dstport4789、nolearning、MTU1500）。BridgeにVXLANとeth3/4をそれぞれ所属させる。VXLAN側bridge port learning off、host側on。ARP suppressionなし、静的remoteなし、Bridge IPなし。各IF UP。
- Host: eth1に指定IP/24、MTU1500、UP、forwarding無効。サービスGWなし。テストはeth1/サービスIPに束縛する。
- MACは固定必須ではない。再構築ごとに実際のローカルMACを取得し対向FDBと照合する。

## 3. FRR詳細方針

zebra/bgpdを有効化。router bgpのAS/router-id/remote-asはarchitecture.mdを参照。IPv4 AFでnetworkによる自己Loopback広告、Spine受信は隣接Leafの/32のみ、送信は自己と反対側Leafの/32のみ。Leaf受信は隣接Spineと対向Leafの/32、送信は自己/32のみ。prefix-listとroute-mapをAF別・方向別に設定し、未許可は拒否。Leafにmaximum-paths 2を設定する候補。BGPタイマーは既定値を記録。IPv4 next hopは直結Spine、EVPN next hopは元LeafのVTEPを維持する。

EVPN AFは同じneighborをactivate。Leafでadvertise-all-vni、VNI別RD/RTを明示。SpineはローカルVNIを持たずにType2/3を受信・中継し、RT・encapsulation属性を保持する。採用版でretain route-target all相当の必要性、EVPN専用next-hop-unchangedの構文、eBGPポリシー適用範囲を検証する。コマンド構文未確認のまま完成Configを生成しない。Type2はMAC-onlyを許容し、双方向トラフィックで学習後に検証する。

## 4. Validatorインターフェース

`python scripts/validate.py [--expected expected-state.yml] [--json-out PATH]`。通常状態を期待値とする。標準出力に人間向け結果、JSONは指定時のみファイルへ保存。終了コード0=全必須確認PASS、1=FAILまたはWARN、2=ERRORあり。停止ノードの依存項目は評価不能の理由を出力し、PASS扱いしない。既知停止に由来する未評価だけでERRORへ昇格しないが、独立した取得失敗はERROR。HC11の厳密試験は手動のIT10で判定し、Validatorの正常結果は構成確認のみを意味する。

### 期待値データ案
- schema_version: 1、lab_name、nodes（役割・IF・Loopback・AS）、links（両端・IP・MTU）、neighbors（装置別対向IP/AS/AF）、ecmp（宛先/期待NH集合）、tenants（VNI/RT/RD/bridge/vxlan/hosts）、probes（送信元IF/IP・宛先）、timeouts。
- 値は承認済みアドレス表から記入し、トポロジー・Configとの整合性をテストする。任意コマンドやshell文字列はYAMLに持たせない。safe_loadと型/必須項目/参照整合性を確認する。

### 関数の責務（名称案）
| 関数 | 責務 |
|---|---|
| load_expected | YAML読み込み・検証 |
| run_command | 引数配列、shell=False、残り時間を反映したtimeout、stdout/stderr/returncode |
| collect_node | docker inspectで稼働状態、ラボ所属確認 |
| collect_router | FRR/ Linux JSONの取得 |
| parse_* | 採用版の構造を正規化。欠落はERROR |
| check_* | 取得状態と期待値の比較（I/Oなし） |
| run_probes | 送信元データIFを束縛したping。MAC学習用疎通をEVPN検証より前に実施 |
| summarize | ERROR > FAIL > WARN > PASS |
| write_report | JSONとCLI出力。部分結果も保存 |
| main | 全体deadline・依存関係・終了コード |

### チェック実装
| ID | 取得・判定 |
|---|---|
| HC01/02 | docker inspect、ip -j link。対象ノードと全リンク両端を確認 |
| HC03/06 | vtysh -c 'show bgp ipv4 unicast summary json' 等。4 TCP、8端点、両AFの状態確認 |
| HC04 | Loopback送信元指定ping・FIB確認。Spine間除外 |
| HC05 | ip -j route show、必要に応じip -j nexthop。双方向NH集合の完全一致、正しい部分集合はWARN、空・異常NHはFAIL |
| HC07 | EVPN route JSON。Type2/3、RD/RT/NH、対向MAC学習を検証 |
| HC08 | ip -j -d link、bridge -j fdb。VNI・Bridge所属・remote FDB確認 |
| HC09/10 | 双方向サービス疎通、管理経路を使用しない |
| HC11 | Bridge/RT/VNI構成の非破壊確認。厳密な分離はIT10 |
| HC12 | IPv4 DF付き1472 byte ICMP payload、両テナント |

Q35の整合確認では、FIBとNext Hop Objectの採取中に状態変化を確認した場合だけ、両方を最大1回再採取する。取得失敗・タイムアウト・解析失敗は自動再試行しない。再採取後も不整合ならERRORとする。再採取でも全体期限を延長せず、期限到達後は後続コマンドを起動しない。

停止Spineに直接依存する項目は理由付き未評価。既知の冗長性低下で残存経路・サービス正常ならWARN、サービス不成立ならFAIL。Pingの無応答とコマンド実行失敗を区別する。取得異常を正常とみなさない。

JSON結果案: schema_version, timestamp（ISO8601）, lab_name, overall, exit_code, duration_ms, checks[{id,target,status,expected,actual,reason,duration_ms}]。未評価の項目はstatus=null、reason必須（第五の総合判定は設けない）。個別上限Docker/Linux5秒、FRR10秒、Ping5秒、全体120秒・正常時30秒目標。全体deadlineはmonotonicで管理、残り時間ゼロで新規実行しない。並列化は必要になってから検討する。

## 5. 試験仕様

| ID | 操作・期待値 |
|---|---|
| IT01/02 | deploy後8ノード、4 Fabricリンク両端UP、Hostリンクも確認 |
| IT03/04 | IPv4 BGP全4、承認済みLoopback到達性（Spine間除外） |
| IT05 | leaf1→.12: .0/.4、leaf2→.11: .2/.6（NHは10.0.0.x） |
| IT06/07 | Type2/3、RT/RD、元VTEP NH、各Leaf 2 VNI、FDB確認 |
| IT08/09 | A/B各双方向ping成功 |
| IT10 | 同一Leaf内とLeaf間の異テナントを一時同一サブネットにしARP/pingとフレーム観測。正常な同一テナントを正対照。IP/キャッシュ復元 |
| IT11 | 両テナントDF ping 1472、必要に応じ外側断片化観測 |
| IT12 | F01 leaf1 eth1 down/up、各3回、BGP3/4→4/4、双方向NH1→2 |
| IT13 | spine1単独stop/start各3回、BGP2/4→4/4、双方向NH1→2、全ラボ再構築は合格としない |
| IT14 | Validator正常0、冗長性低下1、機能異常1、取得異常2を確認 |
| IT15 | destroy/deployを2回、手動設定追加なしで正常性確認 |

障害試験は各試行前に全正常を確認。両テナントで200ms間隔、前後10秒以上、BGP/FIB約1秒、最大300秒。障害操作開始/完了の両時刻、パケットsequenceと送受信結果を記録。連続5成功の先頭を回復時刻、5回目を確認時刻とする。観測上無損失ならその旨を記録し0ms保証はしない。単一フローが障害経路を通らない可能性があるため、可能なら障害前のリンク観測を行い、通過未確認を明記。FIB変化とサービス回復を分離。全試行のログ・CSVを保持、最小/中央値/最大を集計。300秒で回復しない試行は失敗・打ち切りとして扱う。

Spine停止には対応版の `containerlab stop -t topology.clab.yml --node spine1`、復旧には `containerlab start -t topology.clab.yml --node spine1` を第一候補とする。リンク・IP・FRR設定の復元を実測し、必要なら対象ノードだけ初期化を再実行。Graceful stopと電源断は区別する。

### 単体テスト22ケース目安
BGP 3（全確立/一部/不正構造）、ECMP 4（全/部分/空/異常NH）、EVPN 3（正常/欠落/不正属性）、VXLAN 2（正常/所属違い）、疎通 2（成功/無応答）、JSON 2（正常/不正）、例外 3（timeout/実行失敗/停止依存）、集約 3（0/1/2）。必要に応じparametrizeで増やす。実測fixtureと人工fixtureは区別。カバレッジ80%推奨、全件合格必須。

## 6. 実装開始前の確認事項

具体バージョン、イメージ入手可否、WSL2カーネル、管理サブネット、FRR CLI・JSON形式、stop/start復元挙動、初期化順序をPoCで確定。未確認値を固定済みと記載しない。要件変更が必要なら本人承認を得る。70時間基準、80〜100時間リスク見積もり維持。CIは推奨、Ansible/監視は後回し。

## 参考資料
- https://docs.frrouting.org/en/latest/evpn.html
- https://docs.frrouting.org/en/latest/bgp.html
- https://containerlab.dev/manual/kinds/linux/
- https://containerlab.dev/manual/nodes/
- https://containerlab.dev/cmd/stop/
- https://containerlab.dev/cmd/start/

## 7. 詳細設計承認記録

2026-12-06：DD01〜DD06全件承認、変更・補足なし。

| ID | 確定事項 |
|---|---|
| DD01 | Linux初期化は再実行可能、想定外設定で停止 |
| DD02 | AF別ポリシー、固定版でFRR構文検証 |
| DD03 | CLIの期待値指定・JSON出力 |
| DD04 | Next Hop集合比較、ERROR優先 |
| DD05 | 単体22件目安、統合15件 |
| DD06 | P01〜P08の段階的実装 |

具体バージョン・構文・実測は未確定。次工程は開発準備とP01。
