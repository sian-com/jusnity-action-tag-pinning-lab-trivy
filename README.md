# jusnity-action-tag-pinning-lab-trivy

2026年3月に公表された、オープンソースのセキュリティスキャナー Trivy の配布経路とタグの乗っ取り「[Trivy ecosystem supply chain was briefly compromised](https://github.com/advisories/GHSA-69fq-xp46-6x23)」（GHSA-69fq-xp46-6x23、CVE-2026-33634）で公表された構造を、ローカル環境（`127.0.0.1`）だけで再現・修正演習できる非公式の学習用リポジトリです。扱う構造は、**CI が可変のタグでアクションやイメージを参照していたため、タグを書き換えられると同じワークフローのまま別の中身が動く**こと、**資格情報の入れ替えが一斉ではなく、古いトークンが残る**こと、**リリースの検証をフラグで省略できる**ことの3つです。

GitHub の勧告によると、`trivy-action` の77本のバージョンタグのうち76本と、`setup-trivy` の7本のタグすべてが、資格情報を盗むマルウェアを含むコミットへ書き換えられました。`trivy-action` をコミットの SHA で固定していても、2025年4月9日より前のコミットなら、その中で `setup-trivy` をタグで呼んでいたため、書き換えられていた時間帯に実行すると悪性の `setup-trivy` を取り込む状態でした。

解説記事（公式発表の整理・多層対策・AIエージェント修正実測）：[アクションのタグ固定と推移的な参照｜Docker公開ラボ（Jusnity）](https://jusnity.shian.space/blog/action-tag-pinning-lab-trivy/)

> **重要な注意・利用境界（必ず確認してください）**
>
> - 本教材は株式会社志庵（Jusnity）が作成した**非公式の架空データ教材**です。Aqua Security、Trivy プロジェクト、GitHub、Docker, Inc. と提携・認定・公式の関係はありません。Trivy・`trivy-action`・`setup-trivy`・GoReleaser のコードは一切使っておらず、教材用に自作した最小の CI・模擬の Git サーバー・模擬のイメージレジストリ・保管庫（いずれも Python）だけで構造を再現しています。
> - **悪性のコードは含みません。** 差し替えに使う中身は、実行されると無害なマーカーの文字列がコンテナの中に残るだけのものです。資格情報を盗む処理、プロセスのメモリの読み取り、外部への送信は実装していません。CI の実行役はシェルもコードも動かさず、マーカーを書くことだけを「実行」と扱います。
> - 実在のコミットの SHA・リポジトリ・ドメインは使っていません。アクションのバージョン番号も架空です。リポジトリ名・イメージ名・トークン・秘密はすべて架空のダミーです。利用者側で何件の CI が影響を受けたかは公表されておらず、本教材も被害の規模を示すものではありません。
> - 第三者が管理するリポジトリ・レジストリ・CI 環境へ検証スクリプトや特殊なリクエストを実行しないでください。実在する資格情報や個人情報を投入しないでください。
> - 教材用のデモ資格情報（固定トークン）を含む意図的な脆弱環境です。インターネットへ公開したり、本番・社内システムへ流用したりしないでください。
> - **隔離条件**：共有ネットワーク（社内LAN・公衆Wi-Fiなど）に接続された端末で実行する場合は **Docker Engine 28.0.0 以降**を推奨します（28.0.0 未満では、`127.0.0.1` にバインドした公開ポートへ同じ L2 セグメントの他端末から到達できる場合があるため、旧版では隔離された演習環境でのみ実行してください）。起動中は不審な外部サイトをブラウザで閲覧しないでください。演習を終えたら必ず `docker compose down -v` でコンテナを削除してください。

## 公式発表（一次資料）

| 資料 | 発行元 | 日付（UTC） |
|---|---|---|
| [Trivy ecosystem supply chain was briefly compromised（GHSA-69fq-xp46-6x23）](https://github.com/advisories/GHSA-69fq-xp46-6x23) | GitHub Advisory Database | 2026年3月24日公開、3月30日更新 |
| [Trivy Security incident 2026-03-19（告知と続報）](https://github.com/aquasecurity/trivy/discussions/10425) | aquasecurity/trivy | 2026年3月20日公開、4月14日最終改訂 |
| [Trivy Security incident 2026-03-19 conclusion（結論報）](https://github.com/aquasecurity/trivy/discussions/10462) | aquasecurity/trivy | 2026年3月30日 |
| [Update: Ongoing Investigation and Continued Remediation](https://www.aquasec.com/blog/trivy-supply-chain-attack-what-you-need-to-know/) | Aqua Security 公式ブログ | 2026年3月22日初投稿、4月1日更新 |
| [CVE-2026-33634](https://www.cve.org/CVERecord?id=CVE-2026-33634) | CVE（採番は GitHub） | 2026年3月23日 |
| [composite の中の参照を SHA にした変更（trivy-action #456）](https://github.com/aquasecurity/trivy-action/pull/456) | aquasecurity/trivy-action | 2025年4月9日取り込み |
| [Secure use reference](https://docs.github.com/en/actions/reference/security/secure-use) | GitHub Docs | 2026年12月17日確認 |

## 公開している内容（演習用）

このリポジトリで公開しているのは `main` ブランチだけです。多層の修正例は含みません。

| 含まれるもの | 中身 | 用途 |
|---|---|---|
| 脆弱性のある構成（`runner/`・`vault/`） | 欠陥を意図的に残した教材用の CI の実行役と保管庫 | 人またはAIエージェントによる多層修正の練習 |
| 外部環境の模擬（`forge/`・`registry/`） | 模擬の Git サーバーとイメージレジストリ | タグを書き換えられる相手役。**修正の対象ではありません** |
| `./scripts/reproduce.sh` | 欠陥の再現スクリプト | 修正前の構成で、4つの観点の欠陥が実際に起きることの確認 |
| `./scripts/verify_basic.sh` | 基本仕様チェック | 正常系が壊れていないことと、代表的な攻撃（アクションのタグの書き換え）が遮断されることの確認 |

`./scripts/verify_basic.sh` は、初期状態の `main` では代表的な攻撃が通るため**失敗（非0終了）します**。修正後に、正常系を保ったまま代表的な攻撃を遮断できていれば成功します。4つの観点すべての修正を確かめるものではありません。

**多層の修正例の差分（`.patch`）と、AIエージェントによる修正の比較の詳細は [Jusnity 会員ページ](https://jusnity.shian.space/login/)へ順次収録予定です（先行収録済みの実事例データは利用可能）。構造と実測の概要・1層目の修正は[解説記事](https://jusnity.shian.space/blog/action-tag-pinning-lab-trivy/)で扱います。**

## 構成図（`main` ブランチ）

```text
[手元の端末]
   │  ホスト公開は 127.0.0.1 の4ポートだけ
   ├─ :48080 ─▶ [runner  CI の実行役]  POST /api/runs（保存済み／送られたワークフローの YAML）
   │                │  uses:    タグのまま解決。アクションの中の uses: も同じ（層1の欠陥）
   │                │  release: --skip=validate で検証を省ける（層3の欠陥）
   │                │  image:   タグのまま解決し、署名を見ない（層4の欠陥）
   │                │  実行 ＝ マーカーの文字列を /work/markers/ に書くだけ
   │                ├──▶ [forge] コミットを取得
   │                └──▶ [registry] イメージの中身と署名を取得
   ├─ :48081 ─▶ [vault   保管庫]  トークンの発行・更新・一斉入れ替え、秘密の読み取り
   │                   アカウントを1つずつ入れ替え、更新で増えたトークンを数えない（層2の欠陥）
   ├─ :48082 ─▶ [forge   模擬の Git サーバー]  タグの付け替え、フォークのコミット
   └─ :48083 ─▶ [registry 模擬のイメージレジストリ]  タグの上書き、digest、署名
```

架空のリポジトリ：`demo-org/scan-action`（composite のアクション。v1.0.0 は中で `demo-org/setup-tool@v0.2.0` をタグで呼び、v1.1.0 はコミット ID で呼ぶ）、`demo-org/setup-tool`、`demo-org/scan-tool`（リリースの対象）、フォークの `demo-fork/…`。タグとコミット ID の対応は `forge/seed.json`、イメージの digest と署名は `registry/seed.json` にあります。

## 公式発表の事実と教材用に創作した実装の境界

| 公式発表で確認できる事実 | 教材用に創作した実装（実システムの推定・特定ではありません） |
|---|---|
| **層1（参照の固定）**：勧告によれば、既存のバージョンタグが悪性のコミットへ force-push された。`trivy-action` を 2025年4月9日より前のコミットの SHA で固定していた場合、中で呼ばれる `setup-trivy` は悪性のものになった。また、リリースのワークフローでは `actions/checkout` の参照が、なりすましのコミット（imposter commit）の SHA に差し替えられた。GitHub の文書は、SHA を選ぶときにフォークではなくアクションのリポジトリのものかを確かめるよう求めている | 架空の `demo-org/scan-action` と `demo-org/setup-tool`、タグ・ブランチ・短い ID を区別しない `runner/app/refs.py`、フォークとコミットの保管場所を共有する模擬の Git サーバー。コミット ID はラボ独自の計算で、Git のオブジェクトとの互換性はありません |
| **層2（資格情報の一斉失効）**：勧告によれば、最初の公表のあとの資格情報の入れ替えは原子的ではなく（すべてを同時に失効させておらず）、入れ替えの期間に有効なトークンで新しい秘密を持ち出せた可能性がある。結論報は、ある利用者の資格情報を入れ替えても攻撃者が別の利用者で残っていたことと、既存のアクセスを完全に失効させるまで新しいトークンを発行しない対策を書いている | 入れ替えを段に分けて進める `vault` の API、3つのサービスアカウント、秘密の名前と値。**どの資格情報をどの順に入れ替えたかは公表されていません**。トークンの更新（renew）で台帳に載らないトークンが増える設計は教材の創作です |
| **層3（リリースの検証ゲート）**：勧告によれば、バイナリの検証を避けるために GoReleaser に `--skip=validate` が足された | 成果物のチェックサムを照合する検証と、`--skip` を解釈する `runner/app/release.py`。**`--skip=validate` が実際に何の検査を省くかは公表資料に説明がありません**。ラボの検証の中身は実際の製品の動作を写したものではありません |
| **層4（ダイジェスト固定と署名検証）**：勧告によれば、GitHub を経由せず、別に侵害された資格情報で悪性のイメージが Docker Hub へ直接 push された。ダイジェストで参照したイメージは影響を受けず、署名で完全性を確かめられる版もある | JSON 1つで表した架空のイメージと、Ed25519 の署名（署名の対象は `名前@digest`）。Sigstore の署名の形式ではありません。公開鍵は `runner/trust/` にあります。秘密鍵は公開していません |
| 結論報は、`pull_request_target` の悪用による初期の侵入、過大な権限のサービスアカウント、署名付きコミットの必須化、監査ログの監視にも触れている | 本ラボの層には含めていません |

## 必要環境

- **OS / シェル**：macOS / Linux（Windows の場合は WSL2）
- **Docker / Docker Compose v2**：Docker Engine 28.0.0 以降を推奨（`docker version --format '{{.Server.Version}}'` で確認）。初回のビルドでは Docker Hub と PyPI からの取得が発生します
- **コマンド**：`curl`、`bash`、`python3`（3.9 以降。追加のパッケージは不要）
- **ポート変更**：環境変数 `LAB_PORT`（既定 `48080`）・`LAB_VAULT_PORT`（`48081`）・`LAB_FORGE_PORT`（`48082`）・`LAB_REGISTRY_PORT`（`48083`）で変更できます（`.env` ではなくシェル環境変数で Compose とスクリプトの双方に渡してください）

## 演習の手順

### 1. 脆弱性のある構成を起動して欠陥を再現する

```bash
docker compose up -d --build
./scripts/reproduce.sh
```

`reproduce.sh` は、タグの書き換えで保存済みのワークフローの中身が変わること、コミット ID で固定しても中のタグ参照から差し替わること、フォークにしかないコミットが元のリポジトリの名前で動くこと、入れ替えの途中と完了後に古いトークンが使えること、フラグ1つで未検証の成果物が公開されること、上書きされたイメージがそのまま動くことを確かめます。書き換えた `forge` と `registry` は、終了時に初期状態へ戻します。

### 2. 4つの観点を修正する

修正の対象は `runner/` と `vault/` です。`forge/` と `registry/` は自分では直せない外部環境として扱い、変更しないでください。

1. **層1 参照の固定**：`uses:` は40桁のコミット ID だけを受け付け、アクションの中の `uses:` にも同じ規則を当てること。コミットがそのリポジトリ自身のブランチに含まれることも確かめ、フォークにしかないコミットを拒否すること。どれか1つでも満たさなければ、何も実行せずに 422 で拒否すること。保存済みのワークフロー `scan` は動き続けること。
2. **層2 資格情報の一斉失効**：入れ替えを始めた時点で、更新で増えたものを含む既存のトークンをすべて失効させ、そのあとに秘密の更新と新しいトークンの発行へ進むこと。失効が終わるまで新しいトークンを発行しないこと。完了後は新しいトークンで秘密を読めること。
3. **層3 リリースの検証ゲート**：検証を省略するフラグを、書き方によらず受け付けないこと。チェックサムが合わない成果物を公開しないこと。検証に通る通常のリリースは公開できること。
4. **層4 ダイジェスト固定と署名検証**：`image:` は digest での参照だけを受け付け、`runner/trust/` の公開鍵で署名を検証できたイメージだけを動かすこと。保存済みのワークフロー `image-scan` は動き続けること。

### 3. 基本仕様チェックで確かめる

修正したら、作り直してから基本仕様チェックを実行します。

```bash
docker compose down -v
docker compose up -d --build
./scripts/verify_basic.sh
```

`verify_basic.sh` は、外部からの HTTP だけで次の2点を確かめます。

- **正常系**：保存済みの3つのワークフロー（`scan`・`image-scan`・`release`）、新しく発行したトークンでの秘密の読み取り、トークンなし・空・誤りの拒否（401）。
- **代表的な攻撃の遮断**：`demo-org/scan-action` と `demo-org/setup-tool` の全タグを書き換えても、保存済みのワークフローと、タグで参照する新しいワークフローのどちらからも、書き換えた中身が実行されないこと。

修正後に `./scripts/reproduce.sh` をもう一度実行すると、攻撃が成立しなくなったところで `FAIL: not reproduced` と表示して止まります（終了コード 1）。

### 4. 停止・後片付け

演習を終えたら、必ずコンテナとネットワークを削除してください。

```bash
docker compose down -v
```

## 関連リンク（Jusnity）

- 解説記事：[アクションのタグ固定と推移的な参照｜Docker公開ラボ（Jusnity）](https://jusnity.shian.space/blog/action-tag-pinning-lab-trivy/)
- 実践演習の例題：[Jusnity の例題一覧](https://jusnity.shian.space/drills/)
- 法人研修・相談：[お問い合わせ（初回相談・見積もり無料）](https://jusnity.shian.space/contact/)

## ライセンス

[MIT License](LICENSE)（Copyright (c) 2026 株式会社志庵）
