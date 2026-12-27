# 開発環境の構築

## 前提と採用版

対象はWindows上のWSL 2、Ubuntu 24.04.5 LTS、amd64、systemd稼働環境。P01実測はWSL 3.0.5.0、Linux 6.18.58.1-microsoft-standard-WSL2、Python 3.12.3。Windows PowerShellで `wsl --version` と `wsl -l -v` を確認し、Ubuntuで以下を確認する。

```bash
cat /etc/os-release
dpkg --print-architecture
uname -r
ps -p 1 -o comm=
python3 --version
```

期待値はUbuntu Noble、`amd64`、PID 1が `systemd`。既存のDocker Engine、Docker DesktopのWSL連携、Dockerソケット、競合パッケージの有無を確認する。既存環境がある場合は停止し、削除や置換の要否を確認する。以下のsudo操作は対象と影響を確認して実施する。Docker APIはUnixソケットを使用し、Dockerグループへの追加やTCP公開は行わない。

| ソフトウェア | 実測版 | 固定パッケージ版 |
|---|---|---|
| Ubuntu | 24.04.5 LTS | — |
| Python | 3.12.3 | — |
| Docker Engine | 29.10.1 | `5:29.10.1-1~ubuntu.24.04~noble` |
| Docker CLI | 29.10.1 | `5:29.10.1-1~ubuntu.24.04~noble` |
| containerd | 2.4.2 | `2.4.2-4~ubuntu.24.04~noble` |
| tcpdump | 4.99.4 | `4.99.4-3ubuntu4.24.04.1` |
| Containerlab | 0.83.0 | 公式Linux amd64アーカイブ |
| FRRouting | 10.7.1（`vtysh` 出力は `10.7.1_git`） | Quayのlinux/amd64 digest |

## Docker公式APTの登録

既存の鍵・ソース・シンボリックリンクを検出したら停止する。署名鍵の信頼範囲は `Signed-By` でDocker公式APTソースに限定する。次の例は実測した操作を整理したもので、この文書からのクリーン実行は未実施。[Docker公式Ubuntu導入手順](https://docs.docker.com/engine/install/ubuntu/)

```bash
(
  set -euo pipefail
  key=/etc/apt/keyrings/docker.asc
  source_file=/etc/apt/sources.list.d/docker.sources
  for path in "$key" "$source_file"; do
    if [[ -e "$path" || -L "$path" ]]; then
      printf '停止: 既存のファイル %s\n' "$path" >&2
      exit 1
    fi
  done

  sources=(/etc/apt/sources.list.d)
  if [[ -e /etc/apt/sources.list || -L /etc/apt/sources.list ]]; then
    sources+=(/etc/apt/sources.list)
  fi
  if sudo grep -rIlE --include='*.sources' --include='*.list' \
      'download\.docker\.com/linux/ubuntu' "${sources[@]}"; then
    echo '停止: Docker公式ソースの既存記述あり' >&2
    exit 1
  else
    rc=$?
    [[ "$rc" -eq 1 ]] || exit "$rc"
  fi

  tmp_key=$(mktemp)
  trap 'rm -f -- "$tmp_key"' EXIT
  curl -fsSL https://download.docker.com/linux/ubuntu/gpg -o "$tmp_key"
  grep -q '^-----BEGIN PGP PUBLIC KEY BLOCK-----' "$tmp_key"
  sudo install -d -m 0755 /etc/apt/keyrings
  sudo sh -c 'umask 022; set -C; cat > "$1"' sh "$key" < "$tmp_key"
  sudo sh -c 'umask 022; set -C; cat > "$1"' sh "$source_file" <<'DOCKER_SOURCE'
Types: deb
URIs: https://download.docker.com/linux/ubuntu
Suites: noble
Components: stable
Architectures: amd64
Signed-By: /etc/apt/keyrings/docker.asc
DOCKER_SOURCE
  stat -c '%U:%G %a %n' "$key" "$source_file"
)
```

期待値は両ファイルが `root:root 644`。途中で止まった場合は作成済みファイルを確認してから再開する。

## 固定版の確認と導入

同じBashで、まず索引更新とシミュレーションを実行する。APTは署名済み索引を検証し、取得するパッケージを索引のハッシュと照合する。実測した索引のSHA-256は開発側の証跡に保管している。

```bash
packages=(
  'docker-ce=5:29.10.1-1~ubuntu.24.04~noble'
  'docker-ce-cli=5:29.10.1-1~ubuntu.24.04~noble'
  'containerd.io=2.4.2-4~ubuntu.24.04~noble'
  'tcpdump=4.99.4-3ubuntu4.24.04.1'
)
(
  set -euo pipefail
  sudo apt-get -o APT::Update::Error-Mode=any update
  for package in "${packages[@]}"; do
    metadata=$(apt-cache show "$package")
    test -n "$metadata"
    printf '%s\n' "$metadata" | awk '/^(Package|Version|Architecture|Depends|SHA256):/'
  done
  apt-get -s install --no-install-recommends "${packages[@]}"
)
```

P01実測では新規16件（指定4件・依存12件）、更新・削除各0件。指定版の欠落、署名・取得エラー、依存関係エラー、想定外の変更があれば停止する。シミュレーションと実際の確認画面を照合して導入する。サービス起動やDocker管理ブリッジ、ファイアウォール規則の変更が発生し得る。

| パッケージ | 実測時のAPT索引に記載された amd64 SHA-256 |
|---|---|
| docker-ce | `79d7738aaf80901e4f7670d6307aaf140602838190d95c401e3d81de2e2e3b49` |
| docker-ce-cli | `0d5ea2fbce633569e771faa9af8c983721b7403a4096e3c7e9f98287de316574` |
| containerd.io | `15cc3d6c64422ed278f60cb3c9a5df760a3de38055affc335c6ee40c12411b75` |
| tcpdump | `6333724c69b1078759fa3c5914d7d0369fdfb6aab21694b038d1685c4c09772e` |

```bash
sudo apt-get install --no-install-recommends --no-remove "${packages[@]}"
systemctl is-active containerd docker
dpkg-query -W -f='${Package}\t${Version}\t${Architecture}\n' docker-ce docker-ce-cli containerd.io tcpdump
sudo docker --host unix:///var/run/docker.sock version --format 'Client={{.Client.Version}} Server={{.Server.Version}}'
containerd --version
tcpdump --version
```

両サービスが `active`、Dockerが `Client=29.10.1 Server=29.10.1` であることを確認する。containerdが稼働しDockerのみ停止している場合は `sudo systemctl start docker` で起動して再確認する。起動失敗や版の不一致の場合は先へ進まない。ここでの版指定は、そのインストールで選ぶ版を固定する。将来のAPTアップグレード防止は保証されず、Holdや自動更新の設定変更は対象外。

## ContainerlabとFRR

公式アーカイブの取得、SHA-256照合、収録バイナリの確認を終えてから配置する。同名ファイルやリンクがある場合は停止する。[Containerlab公式配布物](https://github.com/srl-labs/containerlab/releases/expanded_assets/v0.83.0)

```bash
(
  set -euo pipefail
  stage=$(mktemp -d)
  archive="$stage/containerlab.tar.gz"
  trap 'rm -f -- "$archive" "$stage/containerlab"; rmdir -- "$stage"' EXIT
  target=/usr/local/bin/containerlab
  test ! -e "$target" && test ! -L "$target" || exit 1
  curl -fL -o "$archive" \
    https://github.com/srl-labs/containerlab/releases/download/v0.83.0/containerlab_0.83.0_linux_amd64.tar.gz
  printf '%s  %s\n' '1ee43b8fd5979d8baa205e267480d69177f7461b2d1bf512df144800c08cfe2c' "$archive" | sha256sum -c -
  tar -tzf "$archive" containerlab
  tar -xzf "$archive" -C "$stage" containerlab
  test -f "$stage/containerlab"
  test ! -L "$stage/containerlab"
  sudo sh -ec 'test ! -e "$2" && test ! -L "$2" && install -o root -g root -m 0755 -- "$1" "$2"' \
    sh "$stage/containerlab" "$target"
  stat -c '%U:%G %a %n' "$target"
  "$target" version
)
```

期待値はチェックサム一致、`root:root 755`、`version: 0.83.0`。不一致や取得失敗では停止し、別版への変更は本人確認を取る。

```bash
image='quay.io/frrouting/frr@sha256:9aeb1c4947207a3d405674c4de06451d8b7e0d00e6f7d1f8e61e7354273efc63'
sudo docker --host unix:///var/run/docker.sock pull --platform linux/amd64 "$image"
sudo docker --host unix:///var/run/docker.sock image inspect "$image" \
  --format '{{.Os}}/{{.Architecture}} {{json .RepoDigests}}'
```

期待値は `linux/amd64` と指定したRepoDigest。FRRのランタイム版は起動後に `vtysh` で確認する。

## 管理ネットワークの重複確認

```bash
ip -4 route show table all
ip -6 route show table all
sudo docker --host unix:///var/run/docker.sock network ls
```

Windows PowerShellで `Get-NetRoute`、Dockerでは既存の各対象に `sudo docker network inspect <ネットワークID>` を実行し、IPv4/IPv6の経路とIPAMを候補CIDRと照合する。通常のデフォルト経路を除き、候補を包含する広域経路も重複とする。VPNを使用する場合は接続状態で確認し、接続先が変われば再確認する。同名リソース、重複、取得不能があれば起動しない。公開証跡には判定だけを残す。

P01では `172.20.20.0/24` と `fd00:acf8:1::/64` を確認時点のWSL・Windows・Docker IPAMと照合し、重複なしだった。VPNの接続状態は未確認。P08での再構築と確認範囲は[実測要約](../evidence/p08-integration.md)を参照。導入後は[P01実行手順](../poc/p01/README.md)へ進む。P02以降でも起動前に版、digest、重複、対象リソースを確認する。
