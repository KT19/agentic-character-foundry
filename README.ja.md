# Agentic Character Foundry

[English](README.md) | 日本語

**コーディングエージェントのための 3D キャラクター制作基盤**

Blender を裏側で動かし、リグ付きの素体づくりから、顔・髪・多層衣装・装飾の組み立て、布や髪の物理シミュレーション、全フレームの数値検査、アニメーション撮影までを一貫して行えます。キャラクターごとに部品の形や取り付け位置、物理パラメータを定義しておけば、生成・ベイク・検査は共通エンジンが担います。

**エージェントだけでも素体からモーションまで一通り作れますが、作品としての完成度を高めるには人の判断や Blender での手直しが欠かせません。** 候補の生成や物理ベイク、交差・接地などの検査はエージェントに任せ、シルエット・顔立ち・質感・動きの演出を人が確認しながら詰めていく使い方を想定しています。

## 生成例 · Selene

| 正面 | 背面 |
| :---: | :---: |
| <img src="docs/media/selene/full_front.png" width="320" alt="紫と白の衣装を着た Selene の全身正面。横に金色の杖が立つ"> | <img src="docs/media/selene/full_back.png" width="320" alt="Selene の全身背面。長い髪と外スカートの重なり"> |

| Attack · 2 秒 | Breathe · 5 秒 | Spin · 約 4 秒 |
| :---: | :---: | :---: |
| ![踏み込んで杖を振る Selene](docs/media/selene/attack.gif) | ![呼吸と瞬きに合わせて髪と装飾が揺れる Selene](docs/media/selene/breathe.gif) | ![回転で広がった裾と装飾が停止後に収まる様子](docs/media/selene/spin.gif) |

Selene の設定画はテキストから ChatGPT で生成したもので、上の静止画・動画はこのリポジトリで生成した 3D モデルを Blender でレンダリングしています。なお、**この Selene デモについてはエージェントとの対話のみで制作しており、Blender ファイル（`.blend`）の直接編集は一切行っていません。** 再現手順や構成の詳細は [実装例 · Selene（英語）](docs/examples/selene.md) をご覧ください。

## 主な特徴

- **内側から外側へ積み上げる階層モデリング**: 水密・オールクワッドのパラメトリック素体（53 ボーンリグ）を土台に、アニメ調の顔や頭皮に沿った髪、密着衣装、多層の布を内側から順にベイクし、揺れる装飾や持ち物を組み合わせます。
- **感覚に頼らない数値検査**: 保存した `.blend` を mm・角度・フレーム単位で計測し、パーツ同士の隙間やめり込み、横顔バランス（E ライン）や左右対称性、全フレームでの交差・布の自己交差・持ち物の握り・接地・波打ち・髪の折れやチャタリングを確認できます。
- **検証は EEVEE で素早く、仕上げは Cycles で**: 形状・動き・物理の確認は高速な `eevee` を既定にし、照明や質感の最終確認と `deliverables/` への納品時に `cycles` を使います（同じ保存済みビルドを再撮影する場合は、どちらも同一の物理キャッシュを参照します。レンダーエンジンを変えて新しくビルドし直すときは物理も再ベイクされます）。
- **並べて選べる比較環境**: 複数パラメータの候補を設定画の切り抜きと並べる比較ギャラリー（Visual Candidate Gallery）に加え、ブラウザ上で `Saved` と `Candidate` の 1 フレーム比較（`Split` / `Wipe` / `Hold`）・同期 3D ビュー・モーション確認・レシピ反映ができる **Web Studio** を用意しています。

## コーディングエージェントで始める

1. このリポジトリをクローンし、VS Code などのエディターやエージェント環境でフォルダーを開きます。
2. 作りたいキャラクターを文章で伝えます。設定画や参考画像があれば一緒に渡せます（なくても構いません）。
3. 顔立ちや髪型、プロポーションを細かく詰めたいときは、エージェントに比較ギャラリーを作ってもらい、並んだ候補を見ながら好みや修正点を伝えられます。

ワークスペースとターミナルを使えるコーディングエージェントであれば、CLI を通じて新規キャラクターの作成から納品まで一連の作業を進められます。登録済みキャラクターのビルド・比較・検査・納品は、任意の MCP サーバー経由でも実行できます（新規キャラクターの組み立てコード追加やカタログ登録には、リポジトリ内のファイル編集が必要です）。

## 自分のキャラクターを作る

1. `characters/<名前>/` にレシピ（`recipe.json`）と組み立てコードを用意し、[server/config/characters.json](server/config/characters.json) にプリセットとして登録します。
2. [motions/index.json](motions/index.json) から使いたい動きを選ぶか、使い回せる新しい動きや派生バリエーションを追加します。
3. 共通エンジンで生成・ベイク・検査を回し、画像・動画・検査レポートを見ながら調整と仕上げを行います。

普段の制作は `characters/<名前>/` の中で完結させ、共通で使える生成・物理・計測処理が欲しくなったときだけ `server/app/engine/` を広げます。詳しくは [制作の全体像（英語）](docs/character_development.md) と [構成と保守（英語）](docs/architecture.md) を参照してください。

## CLI で試す

Python 3.12 以上、[`uv`](https://docs.astral.sh/uv/)、**Blender** が必要です（MP4 動画を書き出す場合は **`ffmpeg`** も必要です）。Blender は `PATH` に通すか、環境変数 `CHARACTER_FACTORY_BLENDER` に実行ファイルのパスを設定してください。

### まず素体を作る

リポジトリのルートから次を実行します。

```bash
cd server
uv sync
uv run python -m app.interfaces.modeling build-body --id first-body --preset anime_standard
```

`scratch/exports/modeling/bodies/first-body/` にリグ付きの `.blend`、`.glb`、多視点の確認画像が出力されます。体型を変えたい場合は `body-profile anime_standard` で初期値 JSON を書き出し、編集したファイルを `build-body --params` に渡してください（[パラメトリック素体（英語）](docs/parametric_body.md)）。

## MCP 連携（任意）

MCP に対応したクライアントから、ビルド・比較ギャラリー・検査・モーションカタログ・納品などの機能をツールとして呼び出せます。[mcp_config.example.json](mcp_config.example.json) の `--directory` に手元の `server/` の絶対パスを設定してください（起動コマンドの `uv run --extra mcp` で MCP 用の依存関係も自動で入ります）。設定方法とツール一覧は [MCP Configuration（英語）](docs/workflow.md#mcp-configuration) にまとめています。

## Web Studio

レシピに定義した部品パラメータをブラウザ画面から調整し、`Saved` と `Candidate` の 1 フレーム比較や同期 3D ビュー、全フレームの検査レポートを確認したうえで、採用値をそのまま `recipe.json` に保存できます（[Character Studio（英語）](docs/studio.md)）。

リポジトリのルートからサーバーを起動します。

```bash
cd server
uv run uvicorn app.main:app --host 127.0.0.1 --port 8000
```

別のターミナル（Node.js 22 推奨）でフロントエンドを起動し、Vite が表示した URL をブラウザで開きます。

```bash
cd client
npm ci --legacy-peer-deps
npm run dev
```

## ドキュメント（英語）

- [Character Development Overview](docs/character_development.md) — 制作の全体像、変更先の判断基準、新規キャラクターの作成手順
- [Architecture and Maintenance](docs/architecture.md) — ディレクトリ構成、実行モデル、共通エンジンの入口
- [Hierarchical Character Modeling](docs/hierarchical_assembly.md) — 階層ビルドの入力、内側からの布ベイク、検査レポート、リアルタイム向け GLB 出力
- [Authoring Hierarchical Motions](docs/motion_authoring.md) — モーションサンプラー、Motion Index の継承、丸い柄の握り
- [Production and Review Workflow](docs/workflow.md) — MCP 設定、MCP / CLI ツール一覧、納品構成
- [Character Studio](docs/studio.md) — Web Studio の使い方、調整項目の宣言方法、HTTP / MCP API
- [Parametric Base Body](docs/parametric_body.md) — 水密オールクワッド素体、53 ボーンリグ、可動域の目安
- [Example · Selene](docs/examples/selene.md) — サンプルキャラクター Selene の構成と検証内容
- [AGENTS.md](AGENTS.md) — コーディングエージェント向けの作業ルール

## 開発

`server/` でテスト（MCP 接続層を含む）と型チェックを実行できます。

```bash
uv run --extra mcp pytest
uvx pyrefly check
```

Blender を使った結合テストの実行方法は [Development Checks（英語）](docs/hierarchical_assembly.md#development-checks) を参照してください。
