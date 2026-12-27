# 構成図

SVGが編集用の正本です。README上部にはP08全体図を表示し、工程固有の確認は以下の図を参照します。

| 工程 | 図 | 目的と参照先 |
|---|---|---|
| P01 | [仮想基盤](p01-virtual-infrastructure.svg) | 2ノードPoCの実行階層と静的FDB。[P01手順](../../poc/p01/README.md) |
| P02 | [IP Clos Underlay](p02-ip-clos-underlay.svg) | eBGP TCPと両方向ECMP、Linux FIB。[P08再検証](../../evidence/p08-integration.md) |
| P03 | [EVPN/VXLAN](p03-evpn-vxlan-overlay.svg) | 単一VNIの制御と転送、MAC・HERの関係。[P08再検証](../../evidence/p08-integration.md) |
| P04 | [2テナント](p04-multi-tenancy.svg) | VNI/RD/RT、Host接続と正の対照付きL2分離。[P08再検証](../../evidence/p08-integration.md) |
| P05 | [縮退と復元](p05-network-resilience.svg) | 過去のF01状態の比較と性能試験保留。[障害試験仕様](../detailed-design.md#5-試験仕様) |
| P06 | [Health Validator](p06-health-validator.svg) | 入力・取得・解析・判定・出力と依存関係。[詳細設計](../detailed-design.md) |
| P07 | [品質保証](p07-quality-assurance.svg) | Mock・FixtureとCIの検査対象。[テスト](../../tests/test_validate.py) |
| P08 | [全体アーキテクチャ](p08-integrated-architecture.svg) | 構築・運用確認・品質検査・証跡の関係とP08の受入状況。[基本設計](../architecture.md) |

## 共通ルール

- 濃紺のカードはSpine、青はLeaf、緑はTenant A、紫はTenant B。青緑は自動化・品質検査です。機器・処理は角丸カード、状態・結果は見出し付きの枠で示します。
- 実線はFabricの接続または処理・転送、破線は論理的な制御を示します。矢印は流れの向き、両矢印は双方向です。交差部に接続点はありません。
- 障害は赤と「停止」ラベル、残存は緑と経路ラベル、未検証・保留は灰色と状態ラベルを使います。実測は工程または「実測」、設計上の想定は「想定」と明記します。
- P01は静的FDBのPoC、P03はVNI 10010の6ノード、P04とP08は8ノードです。

## 編集と検査

SVGの座標、行間、色を編集し、viewBox、title、descとシステムフォント指定を維持します。外部画像・フォント・スクリプトを参照せず、矢印の参照は同一SVG内に限定します。接続やアドレスは[基本設計](../architecture.md)、[トポロジー](../../topology.clab.yml)、FRR設定、各工程の実測と照合してください。

ブラウザで通常幅・狭幅・拡大時の字形、重なり、切れ、矢印と凡例を確認します。狭幅では図を開いて拡大できます。各SVGは自身の背景を持ちます。GitHub上のライト・ダーク両テーマでの表示はPrivate側への登録承認後に確認します。
