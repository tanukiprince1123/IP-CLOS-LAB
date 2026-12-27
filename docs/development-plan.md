# Resilient Fabric Lab — 開発計画 v1.0

設計時点（2026-12-06）は環境・実装・試験未着手で、GitHub未登録だった。目標2027-01-03、基準70h、リスク80〜100h。Ansible・監視は別枠。表の工程キーと日付は当初の計画値であり、実際のIssue番号・完了日とは区別する。

P01の実機試験・撤収確認は2026-12-08にPASS。開発正本はPrivateで管理し、IP-CLOS-LABには承認済み成果物のみを配布する。公開判断は[要件定義](requirements.md#公開方針の変更記録)に従う。

## Milestones
| ID | 期限 | 完了条件 |
|---|---|---|
| M1 Requirements & Design | 12/08 | 承認済み文書登録、開発準備、P01 |
| M2 Underlay Fabric | 12/12 | P02 |
| M3 EVPN/VXLAN Overlay | 12/19 | P03/P04 |
| M4 Reliability & Automation | 12/26 | P05/P06、単体テスト開始 |
| M5 Release v1.0.0 | 01/03 | P07/P08、Quality Gate全件 |

## Issue計画
| Key | Milestone | 作業 | 要件 | 完了条件 | 基準h |
|---|---|---|---|---|---:|
| INIT | M1 | 文書・Git登録、設計工数含む | Q41–47 | 正本登録、本人確認 | 8 |
| P01 | M1 | WSL2/Docker/Containerlab/FRR基盤PoC | Q04–06,Q31–33,R04 | 固定版候補、veth/bridge/VXLAN疎通、証跡、後片付け | 5 |
| P02 | M2 | Underlay | Q11–15,D01–02 | 4 BGP TCP、双方向FIB2 NH、許可経路のみ | 7 |
| P03 | M3 | 単一VNI EVPN | Q16–19,R01,R03 | Type2/3、VTEP NH/RT、FDB、疎通 | 8 |
| P04 | M3 | 2テナント、MTU | Q18–20,R06 | A/B双方向疎通、同一サブネット分離、DF1472 | 4 |
| P05 | M4 | 障害試験・復旧 | Q24–27,D04–05 | 各3回、単独復旧、実測CSV・TXT | 7 |
| P06 | M4 | Python Validator | Q21–23,Q34–35,DD03–04 | HC01–12対応、終了コード0/1/2、HC11厳密試験は別 | 7 |
| P07 | M5 | 単体テスト/Ruff/CI | Q36–37,DD05 | 22件目安全合格、CIは推奨 | 5 |
| P08 | M5 | 総合検証・文書・公開 | Q30–31,Q38–40,Q50 | IT01–15、クリーン2回、Gate、本人承認 | 5 |
| LEARN | 全期間 | 技術理解・面接 | Q48 | 20分野記録、主要80以上、5分説明 | 9 |
| BUFFER | 全期間 | 予備 | Q49 | 超過理由を記録 | 5 |
| 合計 | | | | | 70 |

INITの8hは既に行った設計作業を含む予算枠であり実績ではない。実績は本人が記録する。P01が遅延したらバージョン・環境の問題を先に解消し、任意機能を見送る。M1〜M5は目標日であり実績ではない。P07のCIは推奨、単体テストは必須。P08に先立ちP05で復旧方式を検証する。

## Issueテンプレート
背景 / 要件ID / 作業範囲 / 対象ファイル / 完了条件 / 試験方法 / 証跡 / 学習項目 / 見積・実績 / 依存Issue / Milestone。ラベル: design, feature, bug, test, documentation, learning, infrastructure, ci。

## 運用
main + 作業ブランチ、本人承認後にPRをマージ。各Issue完了時にテスト・学習ログを更新。5h超過で予備、10h超過でAnsible/監視見送り、15h超過で再見積もり。必須要件変更は本人承認が必要。Quality Gateはrequirements.mdを参照。未完了項目を明示し、技術的な完成度・検証結果・公開安全性に基づいて公開とリリースを判断する。

## 学習記録
日付、Issue、技術分野、本人回答、評価根拠、点数、復習課題、再評価日。20分野はQ48に従う。初期値は未測定。採点は基礎20、原理25、Config/コード20、判断20、障害応用15点。
