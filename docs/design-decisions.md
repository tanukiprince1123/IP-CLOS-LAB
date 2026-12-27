# Resilient Fabric Lab — 設計判断記録（ADR）

- 版: v1.0 / 2026-12-06
- 根拠: requirements.md v1.0、architecture.md v1.0
- 状態: 承認済みの判断を記録。動作検証は未実施。

各行は背景・代替案・決定理由・欠点・検証方法を含む簡略ADR。代替案は比較のための整理であり、本人が個別に比較検証した実績ではない。

| ADR | 根拠 | 背景・代替案 | 決定・理由 | トレードオフ | 検証 |
|---|---|---|---|---|---|
| 001 | Q04–06,R04 | 商用NOS・Linux VM | WSL2 + Containerlab + FRR。費用と再現性を優先 | カーネル互換性・商用NOSとの差 | P01 |
| 002 | Q11–12 | 3-tier・全装置個別AS | 2 Spine/2 Leaf、Spine共通AS・Leaf個別AS | Leaf単独障害は非冗長、Spine間Loopback対象外 | P02,IT04/05 |
| 003 | Q13–15,D02 | OSPF/IS-IS・全connected再配布 | 直結eBGP、/31、Loopback限定広告、ECMP2 | ポリシー管理が必要、BFDなし | IT03–05 |
| 004 | Q16,R01 | iBGP RR・静的VXLAN | 同一TCPでEVPN AF、Spine中継、VTEP NH維持 | AF固有の属性制御・RT保持が必要 | P03,IT06 |
| 005 | Q17–20,D03,R03 | VLAN-aware bridge・IRB・multicast | VNI別Bridge、HER、MAC-only Type2許容、ARP suppressionなし | BUM複製負荷、L3通信非対応 | IT06–11 |
| 006 | Q19 | RT自動生成 | RD個別、RTテナント共通明示 | 手動値の整合性管理 | IT06/10 |
| 007 | Q20 | MTU1500・jumbo | Fabric1600/Host1500 | 実環境のMTU制約は別途評価 | IT11 |
| 008 | D01 | IF任意割当 | eth0管理、eth1/2 Fabric、Leaf eth3/4 Host | IF名の実環境依存 | IT01/02 |
| 009 | Q21–23,R08 | SSH・API・自動修復 | Docker exec + JSON + 期待値比較、読み取り専用 | ラボ固有、Docker権限に注意 | IT14,pytest |
| 010 | Q24–27,D04/05,R05/R09 | 全再構築・単発Ping | 手動障害、単独stop/start第一候補、連続5成功 | 停止は電源断と異なる、測定分解能有限 | P05,IT12/13 |
| 011 | Q18,R06 | 異なるIP網のPingのみ | 同一サブネットの正負対照試験 | 一時IP変更と復元が必要 | IT10 |
| 012 | Q31–40 | latest・手動のみ | 固定版・pytest・再構築2回・CI推奨 | バージョン更新時に再検証 | IT15,Quality Gate |
| 013 | Q41–50 | 会話だけで管理 | GitHub正本、Issue/PR、本人承認、20分野学習 | 記録・レビュー工数 | Release前確認 |
| 014 | Q02/28/29/49 | 全機能同時開発 | 必須優先、CI→Ansible→監視の順 | 任意機能を延期し得る | Milestoneレビュー |

## 参照
- https://docs.frrouting.org/en/latest/evpn.html
- https://docs.frrouting.org/en/latest/bgp.html
- https://containerlab.dev/cmd/stop/
- https://containerlab.dev/cmd/start/
- https://www.rfc-editor.org/rfc/rfc7938
- https://www.rfc-editor.org/rfc/rfc8365
