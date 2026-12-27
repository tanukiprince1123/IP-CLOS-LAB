# Resilient Fabric Lab — 冗長化DCネットワーク設計・運用自動化ポートフォリオ

- 文書版: v1.0（全50項目・最終レビューR01〜R12承認済み）
- 更新日: 2026-12-06
- リポジトリ: `resilient-fabric-lab`
- 目標: 2027-01-03、基準70時間、追加費用原則0円
- 目的・対象読者: 冗長化データセンターネットワークの設計・構築・実機検証・運用自動化・品質保証を提示する技術ポートフォリオ。ネットワーク・インフラ・クラウド・SRE・プラットフォーム・自動化・DevOpsの読者を想定。
- 状態: 要件承認完了。環境・実装・テスト未検証。レビュー補足は承認済み。実装方法は基本・詳細設計で具体化する。

## 1. 確定要件（全50項目）

| ID | 要件 | 承認済み仕様 |
|---|---|---|
| Q01 | 目的 | 技術力の証明と技術習得の両立 |
| Q02 | 範囲 | 必須7機能優先。CI・Ansible推奨、監視任意 |
| Q03 | 対象外 | L2 EVPN限定。L3 VNI、Multihoming、Anycast Gateway、複数DC、Kubernetes、Web UI、自動復旧、クラウド展開なし |
| Q04 | 環境 | Windows + WSL2 + Ubuntu、Docker Engine |
| Q05 | NOS | FRRouting + Linux |
| Q06 | 規模 | Spine 2、Leaf 2、Host 4 |
| Q07 | 費用 | 追加費用原則0円（既存契約・電気代除く） |
| Q08 | 開発方式 | AI主導・本人承認型 |
| Q09 | 公開 | 原則として必須受入条件を充足した完成版を公開する。ただし、未完了事項、検証範囲、品質上の制約を明示し、公開前監査と本人承認を得た場合は、開発途中版の公開を許容する。 |
| Q10 | 完成 | 必須機能・品質・理解度を満たす |
| Q11 | 構成 | 2-Tier IP Clos、Fabric 4リンク、Host 4リンク |
| Q12 | AS | Spine共通65000、Leaf個別65001/65002 |
| Q13 | IP | Loopback /32、Fabric /31、下記アドレス表 |
| Q14 | Underlay | IPv4 Unicast Direct eBGP、Loopback広告、経路ポリシー |
| Q15 | ECMP | 最大2経路、初期BFDなし |
| Q16 | Overlay | 同一BGPセッションのL2VPN EVPN AF、Type 2/3、VTEP Next Hop維持 |
| Q17 | VXLAN | Leaf VTEP、UDP 4789、Head-End Replication、静的remoteなし |
| Q18 | 分離 | VLAN論理ID 10/20、L2 VNI 10010/10020、個別Bridge、タグなしホスト接続、GWなし |
| Q19 | RD/RT | RDはLeaf・VNIごとに一意、RTはテナント共通、明示設定 |
| Q20 | MTU | Fabric 1600、Host・Bridge・VXLAN 1500 |
| Q21 | Validator | 読み取り専用CLI、expected-state.ymlとの比較、下記HC項目 |
| Q22 | 取得 | Docker exec、FRR JSON、Linuxコマンド、subprocess |
| Q23 | 判定 | PASS/WARN/FAIL/ERROR、終了コード0/1/2 |
| Q24 | リンク断 | spine1–leaf1間単一リンク停止・復旧 |
| Q25 | Spine停止 | spine1コンテナ停止・復旧 |
| Q26 | 測定 | Ping 200ms、BGP/FIB約1秒、各障害3回、観測上限300秒 |
| Q27 | 復旧 | 障害注入・復旧は手動、正常性確認は自動 |
| Q28 | Ansible | 必須完成後に最小構成、4台への設定投入と冪等性確認 |
| Q29 | 監視 | 余裕がある場合のみPrometheus/Grafana |
| Q30 | 証跡 | Markdown/TXT/JSON/CSV、GitHub、実測と考察を区別 |
| Q31 | 再現性 | READMEと定義ファイルから構築・削除、クリーンデプロイ2回 |
| Q32 | 版管理 | 検証済み版固定、latest原則禁止、Ubuntu 24.04/Python 3.12候補 |
| Q33 | 安全 | 完全独立ラボ、機密・認証情報排除、権限管理、外部経路広告禁止 |
| Q34 | Python品質 | PEP 8、Ruff、型ヒント、Docstring、責務分離、logging |
| Q35 | 例外 | タイムアウト、例外処理、独立項目の処理継続。取得失敗・タイムアウト・解析失敗は自動再試行しない。FIB・Next Hop Objectの採取中に状態変化を確認した場合に限り、整合確認のため最大1回再採取し、再採取後も不整合ならERROR。全体期限は延長せず、期限到達後は後続コマンドを起動しない |
| Q36 | 単体試験 | pytest約22ケース、全件合格、主要判定ロジック行カバレッジ80%以上推奨 |
| Q37 | CI | Push/PR時Ruff・pytest、推奨機能、権限contents: read、10分上限案 |
| Q38 | 統合試験 | 下記15項目、ローカル実行 |
| Q39 | リソース | 軽量構成、WSL2上限16GB案、性能目標暫定 |
| Q40 | リリース | 下記Quality Gate 8項目、重大不具合全件解消 |
| Q41 | リポジトリ | 開発正本は単一Repositoryで管理する。公開配布用Repositoryには、開発正本から承認済みの成果物のみを移行する。公開用Repositoryで独立した機能開発は行わない。 |
| Q42 | README | 日本語主体14セクション、3〜5分で概要把握 |
| Q43 | 文書 | 主要6文書、ADRによる設計判断記録 |
| Q44 | 工程 | GitHub Issues、5 Milestones、完了条件 |
| Q45 | Git | Issue単位ブランチ、Commit規則、PR、本人承認 |
| Q46 | Codex | AGENTS.md、仕様遵守、日本語解説、実測と未実行を区別 |
| Q47 | 連携 | GitHubを正式な情報源、機能単位の開発サイクル |
| Q48 | 学習 | 20分野、100点満点、主要技術80点以上 |
| Q49 | 工数 | 4週間・70時間基準、追加機能抑制 |
| Q50 | 成果物 | Public、Release v1.0.0、MIT License候補、5分面接説明 |

## 2. ネットワーク設計ベースライン

| ノード | AS | Loopback |
|---|---:|---|
| spine1 | 65000 | 10.255.0.1/32 |
| spine2 | 65000 | 10.255.0.2/32 |
| leaf1 | 65001 | 10.255.0.11/32 |
| leaf2 | 65002 | 10.255.0.12/32 |

| Fabricリンク | Spine側 | Leaf側 |
|---|---|---|
| spine1–leaf1 | 10.0.0.0/31 | 10.0.0.1/31 |
| spine1–leaf2 | 10.0.0.2/31 | 10.0.0.3/31 |
| spine2–leaf1 | 10.0.0.4/31 | 10.0.0.5/31 |
| spine2–leaf2 | 10.0.0.6/31 | 10.0.0.7/31 |

| Host | IP | Leaf |
|---|---|---|
| host-a1 | 192.168.10.11/24 | leaf1 |
| host-a2 | 192.168.10.12/24 | leaf2 |
| host-b1 | 192.168.20.11/24 | leaf1 |
| host-b2 | 192.168.20.12/24 | leaf2 |

| Tenant | VLAN論理ID | VNI | Bridge | VXLAN IF | RT import/export |
|---|---:|---:|---|---|---|
| A | 10 | 10010 | br10 | vxlan10010 | 65000:10010 |
| B | 20 | 10020 | br20 | vxlan10020 | 65000:10020 |

RD: leaf1 A=10.255.0.11:10、B=10.255.0.11:20、leaf2 A=10.255.0.12:10、B=10.255.0.12:20。LeafのLoopbackをVTEPとする。管理ネットワークは重複検査後に決定。SpineはVTEPではない。BGP TCPセッション4本、両端観測8件、IPv4/EVPN AFを同一セッションで使用。Leaf・Host接続障害は冗長化対象外。

## 3. 機能・検証要件

必須: Containerlab、Spine-Leaf、eBGP/ECMP、EVPN/VXLAN、テナント分離、リンク断/Spine停止、Python正常性確認。推奨: CI、Ansible。任意: 監視。

| HC | 確認項目 |
|---|---|
| HC01 | 8コンテナ稼働 |
| HC02 | Fabric 4リンクUP |
| HC03 | IPv4 BGP 4セッション確立 |
| HC04 | Leaf間・Leaf→Spine・Spine→LeafのLoopback到達性（Spine間対象外） |
| HC05 | 対向VTEPへの正しい2 Next Hop（FIB） |
| HC06 | 4セッションのEVPN AF有効 |
| HC07 | 必要なType 2/3経路 |
| HC08 | 対象VNI状態 |
| HC09 | Tenant A疎通 |
| HC10 | Tenant B疎通 |
| HC11 | テナント分離（厳密なL2試験は手動で分離） |
| HC12 | 1500B IPv4パケット転送 |

状態取得候補: docker inspect、ip -j link/route、vtyshのIPv4/EVPN summary・route JSON、bridge -j fdb、ip -j -d link、ping。コマンドの版依存性は検証する。取得・解析・判定・出力を分離。終了コード0=正常、1=異常または冗長性低下、2=取得/実行エラー。Docker 5秒、FRR 10秒、Linux 5秒、Ping 5秒、全体120秒の上限案。停止ノードに依存する確認は理由付きでスキップする。

障害試験: 正常時取得→両テナント連続Ping→障害注入→BGP/FIB確認→通信回復→復旧→事後確認。リンク断は4→3→4セッション、Spine停止は4→2→4、対向VTEP経路は2→1→2を期待。各3回。障害前/復旧後各10秒以上、Ping 200ms、状態ポーリング約1秒、上限300秒。最小/中央値/最大、ロス数/率、通信回復、FIB収束、冗長性復帰を記録。実測前に秒数を保証しない。Spine再起動でリンクが戻らなければ再構築を別途記録。

### 統合試験（15項目）

IT01 8ノード起動、IT02 Fabricリンク、IT03 IPv4 BGP、IT04 Loopback到達性（HC04と同じ範囲）、IT05 ECMP、IT06 EVPN Type 2/3、IT07 VXLAN、IT08 Tenant A双方向、IT09 Tenant B双方向、IT10 同一サブネット条件のL2分離、IT11 MTU（ping -M do -s 1472）、IT12 リンク断と復旧、IT13 Spine停止と復旧、IT14 Validator正常/異常判定、IT15 クリーンデプロイ2回。

単体試験目安22件: BGP 3、ECMP 4、EVPN 3、VXLAN 2、疎通2、JSON 2、例外3、総合判定3。Fixtureは実測と人工データを区別。CIはRuff、pytest、pytest-cov。統合試験はローカル。

### Quality Gate

1. 必須7機能動作
2. 単体試験全件合格、重大コード問題なし
3. 統合試験15項目合格
4. 障害各3回で通信回復と復旧確認
5. クリーンデプロイ2回成功
6. README・要件・設計・試験結果完成
7. 機密・認証・ライセンス問題なし
8. 主要技術80点以上、5分説明可能

Critical/Highは全解消。Mediumは影響評価、LowはIssue記録可。未実装の推奨/任意機能は明示する。

## 4. 成果物と工程管理

```text
resilient-fabric-lab/
├── README.md
├── AGENTS.md
├── LICENSE
├── .gitignore
├── requirements.txt
├── pyproject.toml
├── topology.clab.yml
├── expected-state.yml
├── configs/{spine1,spine2,leaf1,leaf2,hosts}/
├── scripts/{setup-network.sh,validate.py}
├── tests/{test_validate.py,fixtures/}
├── docs/{requirements.md,architecture.md,design-decisions.md,development-plan.md,detailed-design.md,environment-setup.md,p08-integration.md,diagrams/}
├── evidence/p08-integration.md
└── .github/workflows/ci.yml
```
各FRRノードにfrr.confとdaemons。障害証跡はbefore/during/after.txt、measurement.csvを基本とする。試験ID、日時、版、Commit、操作、期待/実測、判定、考察、改善案を記録。公開前にGit履歴も含め機密確認。必要な秘匿処理は明示し、原本は非公開で保持する（承認済み補足）。

README: 概要、構成、実装機能、技術スタック、設計上の工夫、Quick Start、自動化、障害試験結果、品質、課題と解決、AI活用、制約/改善、参考資料、ライセンス。

ADR: 背景、候補、決定、理由、トレードオフ、検証。Issue: 背景、要件ID、作業、完了条件、試験、証跡、学習、Milestone。ブランチはmainとIssue単位。Commitはfeat/fix/docs/test/refactor/ci/chore。PRに変更理由、Issue、試験、既知問題。本人が差分確認しマージ承認する。

| Milestone | 期限 | 内容 |
|---|---|---|
| M1 | 12/8 | 要件・設計・準備 |
| M2 | 12/12 | Containerlab・Underlay |
| M3 | 12/19 | EVPN/VXLAN・分離 |
| M4 | 12/26 | 障害・Python・品質 |
| M5 | 1/3 | 総合検証・公開 |

AI連携: 承認済み要件→設計→AGENTS.md→Issue/PR→会話の順で参照。矛盾時は本人判断を求める。Codexは実装前に日本語で説明し、実装・テスト後に差分・実行済み/未実行テスト・残課題を報告。破壊的操作、公開、mainマージは本人承認。自動同期は前提としない。

## 5. 学習・工数

20分野: IP Clos、Spine-Leaf、BGP、eBGP Underlay、ECMP、MP-BGP、EVPN Type、VXLAN/VTEP、RD/RT、マルチテナンシー、Linux Bridge/FDB、Linux RIB/FIB、MTU、障害検知/収束、設計/障害解析、Containerlab/Docker、Python、pytest/品質、Git/GitHub/CI、運用/変更管理。

採点: 基礎20、原理25、Config/コード20、設計判断20、応用15。主要技術80以上。未測定を0点としない。実装ごとに解説・読解・確認・評価・復習。5分説明: 背景30秒、構成60秒、EVPN/冗長化60秒、自動化60秒、障害60秒、学習30秒。AI担当と本人担当を区別する。

承認済み70時間配分: 要件/設計8、環境5、Underlay7、Overlay12、障害7、Python/品質/CI12、文書5、学習9、予備5（合計70）。Ansible/監視は別枠。遅延時は任意・推奨機能を先に見送り、必須削減は承認が必要。

## 6. 最終レビュー（承認済み対応方針・実環境未検証）

| ID | 優先度 | 論点・承認済み対応方針 |
|---|---|---|
| R01 | 高 | SpineのEVPN中継でVTEP Next HopとRTを保持する。IPv4 AFとは別にポリシーを確認し、SpineにVNIを作らずType 2/3を中継できることを実証する。具体的CLIは固定版で検証。 |
| R02 | 高 | 共通Spine ASによりSpine同士のLoopback経路はAS_PATHループ防止で拒否され得る。HC04/IT04の全対象をLeaf間・LeafからSpine・SpineからLeafに明確化し、Spine間を必須対象外とする。 |
| R03 | 高 | FRRとLinuxの連携。VXLANの動的VTEP学習とVXLAN側Bridge MAC学習を無効化し、ホスト側MAC学習は維持。遠隔FDBをEVPNで学習することを確認する。 |
| R04 | 高 | WSL2でveth/bridge/VXLAN/netlink/forwardingの最小PoC。失敗時は承認済みの代替Linux VMを検討。 |
| R05 | 高 | docker stop/startでvethが復帰する保証なし。単一Spine復旧を優先し、全体再構築しか成功しない場合は復旧試験未達として別記録する。 |
| R06 | 高 | 厳密なL2分離は一時同一サブネット設定、ARP/フレーム観測、正の対照を用いる。通常Validatorは構成確認と非破壊疎通のみとし、厳密試験を未実施ならPASSとしない。 |
| R07 | 中 | ECMPは両方向FIBで正しいNext Hop集合を確認。単一Pingでは負荷分散を証明できない。必要に応じ複数フローを補足検証。 |
| R08 | 高 | 管理IF経由の誤疎通を避け、データIF/送信元を明示。停止ノード由来の未観測は理由を記録。ERROR優先の終了コード、想定外経路はFAILとする。 |
| R09 | 中 | Type 2はホスト通信でMAC学習を誘発してから確認。Ping計測は連続成功条件を定義し、200ms/1秒の観測粒度を明示。無損失時は観測上のロスなしと表現。 |
| R10 | 高 | 70時間は楽観的。必須＋CIの再見積もり80〜100時間程度、環境難航時は超過。Ansible/監視は追加。期限・基準工数は承認なしに変更しない。 |
| R11 | 中 | 旧12項目試験はQ38の15項目を最新基準とする。CIは推奨のまま、未実装ならローカル品質確認必須。 |
| R12 | 中 | Python 120秒上限と30秒目標、逐次コマンド数の整合を実測。性能目標は暫定。公開前のライセンス・ログ秘匿確認を実施。 |

### 初期検証の順序

1. WSL2/Docker/Containerlabの起動と2ノードveth/bridge/VXLAN検証。
2. 4ルータUnderlay、Leaf間Loopback/FIB ECMPの確認。
3. 1 VNIでEVPN Type 2/3、RT、Next Hop、FDB、疎通を確認。
4. 2 VNIと分離試験、単一Spine停止/復旧方法の確認。
5. 実測から詳細設計・工数を更新し本人承認。

### 参考資料

- FRR EVPN: https://docs.frrouting.org/en/latest/evpn.html
- FRR BGP: https://docs.frrouting.org/en/stable-10.7/bgp.html （採用版未確定）
- FRR Route Maps: https://docs.frrouting.org/en/latest/routemap.html
- Containerlab Windows: https://containerlab.dev/windows/
- Containerlab deploy: https://containerlab.dev/cmd/deploy/
- Docker stop: https://docs.docker.com/reference/cli/docker/container/stop/
- RFC 7938, 3021, 7432, 7348, 8365: https://www.rfc-editor.org/

## 7. 変更管理・承認状態

2026-12-06: Q01〜Q50承認済み、変更補足なし。v1.0は承認済みベースラインの文書化。2026-12-06: R01〜R12全件承認済み、変更補足なし。レビュー対応方針を正式な要件補足として反映した。GitHub登録・環境実行・試験は未実施。次工程は基本設計と初期PoC。リリースv1.0.0は未作成。

## 公開方針の変更記録

変更日 2026-12-27。v0.9.0先行公開方針の承認に伴う公開配布スナップショットでの反映。

| 要件 | 旧方針 | 新方針 | 影響範囲 |
|---|---|---|---|
| Q09 | 開発中Private、完成後Public | 原則として必須受入条件を充足した完成版を公開する。ただし、未完了事項、検証範囲、品質上の制約を明示し、公開前監査と本人承認を得た場合は、開発途中版の公開を許容する。 | 開発途中版の公開判断・監査・承認 |
| Q41 | 単一Repositoryで管理 | 開発正本は単一Repositoryで管理する。公開配布用Repositoryには、開発正本から承認済みの成果物のみを移行する。公開用Repositoryで独立した機能開発は行わない。 | 開発正本からIP-CLOS-LABへの配布 |

正式v1.0.0の必須条件とQuality Gateは維持する。
