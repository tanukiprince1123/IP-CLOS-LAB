# Resilient Fabric Lab

[![Validator quality checks](https://github.com/tanukiprince1123/IP-CLOS-LAB/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/tanukiprince1123/IP-CLOS-LAB/actions/workflows/ci.yml)

**冗長化データセンターネットワークの設計・構築・実機検証・運用自動化**を実践する技術ポートフォリオです。2 Spine・2 Leaf・4 HostでeBGP/ECMP、EVPN/VXLAN、2テナントのL2分離を構成し、Python Health Validatorとpytest・Ruff・CIを整備しました。

**開発途中版（v0.9.0 Pre-release予定）**。必須機能の実機検証は6/7、P08対象は13/13、全統合試験は13/15です。障害収束性能を含むIT12・IT13は継続課題です。正式v1.0.0の受入条件は未充足です。

![2 Spine・2 Leaf・4 HostとEVPN/VXLAN、2テナント、正常性確認・品質検査の関係](docs/diagrams/p08-integrated-architecture.svg)

## 1. プロジェクト概要

2 Spine・2 Leaf・4 Hostの小規模IP Closで、経路制御、L2転送、テナント分離と障害時の確認を再現します。ネットワーク、インフラ、プラットフォーム、自動化の設計判断を、設定、確認コマンド、証跡まで辿れるように整理しています。検証環境はWindows上のWSL2ローカルラボです。

## 2. 技術課題・目的

| 課題 | 設計と確認 |
|---|---|
| 経路の冗長化 | eBGPでLoopbackを広告し、対向VTEPへのgateway・IF集合をLinux FIBで照合 |
| L2分離と転送 | VNI別BridgeとRTで転送を分け、正の対照と異テナント側の実フレーム捕捉結果を比較 |
| 運用確認の再現性 | 取得・解析・判定を分け、期待値、実測値、未評価理由、終了コードを出力 |
| 変更の品質保証 | 実測由来と合成のFixture、Mock、pytest、Ruff、GitHub Actionsで回帰を検査 |

## 3. 全体アーキテクチャ

SpineはUnderlay転送とEVPN中継、LeafはVTEPとHost接続を担当します。Tenant AはVNI 10010、Tenant BはVNI 10020です。[基本設計](docs/architecture.md)

## 4. 技術スタック

| 層 | 採用技術 |
|---|---|
| 実行基盤 | Windows、WSL2、Ubuntu 24.04、Docker Engine 29.10.1、Containerlab 0.83.0 |
| ネットワーク | 固定DigestのFRRouting 10.7.1系、Linux veth・Bridge・VXLAN、IPv4 eBGP、MP-BGP EVPN |
| 自動化・品質 | Python 3.12.3、PyYAML、pytest、pytest-cov、Ruff、GitHub Actions |

[環境の固定版](docs/environment-setup.md) · [実行時依存](requirements.txt) · [検査用依存](requirements-dev.txt)

## 5. 主要機能

- Fabric 4リンクで対向Leaf Loopbackに双方向各2 Next Hopを形成します。
- EVPN Type 2/3で遠隔MACとVTEPを学習し、VNI別のFDBとHead-End Replicationを確認します。
- 各LeafのアクセスIFをTenant別Bridgeに所属させ、同一Tenantの疎通と異Tenant間のL2分離を検証します。
- Health ValidatorでHC01〜12をまとめ、障害時にも確認可能な項目の判定を続けます。

## 6. 開発工程

| 工程 | 図 | 関連文書・証跡 |
|---|---|---|
| P01 仮想ネットワーク基盤 | [静的FDBの2ノードPoC](docs/diagrams/p01-virtual-infrastructure.svg) | [PoC手順](poc/p01/README.md) · [環境構築手順](docs/environment-setup.md) |
| P02 IP Clos Underlay | [eBGP・ECMP](docs/diagrams/p02-ip-clos-underlay.svg) | [P08 Underlay再検証](evidence/p08-integration.md) |
| P03 EVPN/VXLAN | [制御と転送](docs/diagrams/p03-evpn-vxlan-overlay.svg) | [P08 Overlay再検証](evidence/p08-integration.md) |
| P04 マルチテナント | [VNIとL2分離](docs/diagrams/p04-multi-tenancy.svg) | [P08 分離・MTU再検証](evidence/p08-integration.md) |
| P05 冗長性 | [F01停止と復元](docs/diagrams/p05-network-resilience.svg) | [障害試験仕様](docs/detailed-design.md#5-試験仕様) |
| P06 Health Validator | [取得・解析・判定](docs/diagrams/p06-health-validator.svg) | [P08 IT14実測](evidence/p08-integration.md) |
| P07 品質保証 | [テストとCI](docs/diagrams/p07-quality-assurance.svg) | [テスト](tests/test_validate.py) · [Workflow](.github/workflows/ci.yml) |
| P08 総合検証 | [統合アーキテクチャ](docs/diagrams/p08-integrated-architecture.svg) | [本人操作手順](docs/p08-integration.md) |

## 7. 実機検証結果

P02〜P07の過去の実績と、P08で新たに取得した結果を示します。[P08実測要約](evidence/p08-integration.md)に今回の判定を記録しています。

| 工程 | 実測した主な範囲 |
|---|---|
| P02・P03 | BGP TCP 4本と双方向ECMP、単一VNIのEVPN Type 2/3、遠隔FDB・HERと疎通 |
| P04 | 8ノード・8リンク、Tenant A/B双方向疎通、ARP 8ケース・未知ユニキャスト4ケースの分離と復元、DF付き1472バイトPing 4方向 |
| P05（中間） | F01停止・復元を観測。S01-01のみ有効（S01 1/3、S02 0/3）。S01-02は中断、S01-02-R1は機能確認済み・性能計測不能 |
| P06 | IT14の正常 PASS / 0、冗長性低下 WARN / 1、機能異常 FAIL / 1、取得異常 ERROR / 2。復元後は全HC PASS、対象ラボ撤収済み |
| P08 | IT01〜11・14・15の13/15項目合格。必須機能6/7。クリーンデプロイ2回と対象ラボ撤収を確認。IT12・13はP05保留 |

P06の正常時は同一実行でWSL内 **3.133秒**、Windows Stopwatch **7.587秒**（認証・WSL呼び出し込み）でした。120秒付近のタイムアウト精度は未検証です。

## 8. Health Validator

`scripts/validate.py` は[期待値YAML](expected-state.yml)と照合し、稼働・リンク、BGP/ECMP、EVPN/FDB、両Tenant疎通、構成分離、MTUを確認します。判定優先順位は ERROR > FAIL > WARN > PASS。従属項目の未評価には理由が付きます。厳密なL2分離は実機のIT10で検証します。

HC12にはWSLホストの `/usr/bin/nsenter` とiputils `/usr/bin/ping` が必要です。対象コンテナID、稼働PIDの名前空間、Dockerの `SandboxKey` を照合します。固定イメージのBusyBox PingはDF指定に対応していないため、このプローブはホストのiputilsで実行します。

## 9. 品質保証・CI

開発正本ではP07・P08のPush・PR・main CIが成功しました。P08のmain CIはRun 52082725993、23秒、Python 3.12.3、pytest 44/44、Ruff違反0、行457/489です。ローカル回帰は行93.46%、分岐86.42%でした。

IP-CLOS-LABのCIは[Actions](https://github.com/tanukiprince1123/IP-CLOS-LAB/actions)で確認できます。バッジとActionsはPrivate期間中、閲覧権限が必要です。

```bash
python3.12 -m venv .venv
.venv/bin/python -m pip install -r requirements-dev.txt
.venv/bin/python -m ruff check scripts/validate.py tests
.venv/bin/python -m pytest -q --cov --cov-report=term-missing
.venv/bin/python -m pytest -q --cov --cov-branch --cov-report=term-missing
```

分岐単独値は `--cov-report=json:/tmp/validator-coverage.json` を追加し、`covered_branches / num_branches` を参照します。[Fixtureの由来](tests/fixtures/README.md)

## 10. Quick Start

公開後は以下で取得できます。Private期間中は閲覧権限のあるGitHubアカウントで認証してください。リリース情報は[Releases](https://github.com/tanukiprince1123/IP-CLOS-LAB/releases)に掲載予定です。

```bash
git clone https://github.com/tanukiprince1123/IP-CLOS-LAB.git
cd IP-CLOS-LAB
```

[環境構築手順](docs/environment-setup.md)で固定版と依存関係を確認し、[起動前の照合](docs/p08-integration.md#起動前の照合)で同名ラボの残存とCIDR衝突を確認します。本人がWSLのBashで、リポジトリ直下から実行します。

```bash
(
  set -Eeuo pipefail
  sudo -v
  lab=resilient-fabric-lab
  d=(sudo -n docker --host unix:///var/run/docker.sock)
  routers=(spine1 spine2 leaf1 leaf2)
  nodes=("${routers[@]}" host-a1 host-a2 host-b1 host-b2)
  n() { "${d[@]}" exec "clab-$lab-$1" "${@:2}"; }

  test -f topology.clab.yml
  test ! -e "clab-$lab"
  test ! -L "clab-$lab"
  names=$("${d[@]}" ps -a --format '{{.Names}}')
  nets=$("${d[@]}" network ls --format '{{.Name}}')
  test -z "$(awk -v p="clab-$lab-" 'index($0,p)==1' <<< "$names")"
  test -z "$(awk -v n="$lab-mgmt" '$0==n' <<< "$nets")"
  sudo -n /usr/local/bin/containerlab deploy -t topology.clab.yml
  sudo -n /usr/local/bin/containerlab inspect -t topology.clab.yml
  for role in "${nodes[@]}"; do
    test "$(n "$role" printenv P03_NODE)" = "$role"
    n "$role" sh /p03/setup-network.sh check
  done
  for role in "${nodes[@]}"; do n "$role" sh /p03/setup-network.sh apply; done
  for role in "${routers[@]}"; do n "$role" sh /p03/setup-network.sh release; done
)
```

初期化直後はFRRが応答しないことがあります。4台のFRR応答とBGP・EVPNの確立を確認後、Dockerソケットと対象名前空間にアクセスできる権限で実行します。正常時は全HC PASS・終了コード0です。失敗時は出力を保存し、原因を確認してから次へ進みます。

```bash
sudo /usr/bin/python3 -B scripts/validate.py
```

撤収前に管理網の接続先が対象8台だけであることを照合し、ID・名前空間・Bridgeを控えます。対象外の接続先があれば停止します。詳しい照合と残存確認は[対象限定の撤収](docs/p08-integration.md#対象限定の撤収)を参照してください。

```bash
sudo /usr/local/bin/containerlab destroy -t "$(pwd -P)/topology.clab.yml" --cleanup
```

## 11. 技術ドキュメント

[要件と受入条件](docs/requirements.md) · [基本設計](docs/architecture.md) · [詳細設計](docs/detailed-design.md) · [設計判断](docs/design-decisions.md) · [開発計画](docs/development-plan.md) · [図の索引と編集方法](docs/diagrams/README.md)

## 12. 制約・未検証事項

- 2回目の初期化直後はFRRの版取得に失敗しました。全4台の応答を追加設定なしで確認してから検証を再開しました。原因は未特定です。

- P05のIT12・IT13は未完了です。S01有効1/3、S02有効0/3です。観測器はmain未統合、WSL時計異常の根本原因は未特定です。
- 交差RT異常経路注入、障害遷移中の厳密なL2分離、120秒付近のタイムアウト精度、第三者環境での再現性は未検証です。
- 一部のValidator例外経路は未到達です。依存は版固定で、全wheelのハッシュは未固定です。
- Hostは単一Leaf収容です。検証結果はローカルラボでの観測範囲に限ります。

## 13. 開発プロセス・本人とAIの担当範囲

本人が要件・操作範囲・完了を承認し、実機操作、観測結果の確認、理解度評価を行います。AIは設計案、実装・テスト、証跡の照合、文書化を支援しました。実測、設計上の想定、未検証は工程ごとに記録します。[開発計画](docs/development-plan.md)

## 14. License

自作成果物は [MIT License](LICENSE) です。FRRouting、Containerlab、Docker、Pythonパッケージ、GitHub Actions等はそれぞれのライセンスに従います。
