# EarOnPaper — 採譜プロジェクト (AI Music Transcription)

> *Transcribing the world into music.* エンジンのコードネーム: **Pitchsieve**

**絶対音感エミュレータ** — 雑音を含む日常録音から、絶対音感を持つ人のように音程成分だけを選択的に抽出して楽譜にする。**ターゲットは採譜に関わる全ての人**。専門知識のない**非音楽家でも音源から楽譜を得られる**アクセシビリティを主眼にしつつ、音楽家向けの理論系出力（簡譜/度数/Nashville/任意GP5等）も用意する。詳細: [プロダクトビジョン](docs/requirements/product-vision.md)

## エンジンを使ってみる

採譜エンジン（Pitchsieve）は `spike/ear-pipeline/` にあります。**セットアップ・使い方は [`spike/ear-pipeline/README.md`](spike/ear-pipeline/README.md) を参照してください。**

```bash
# クローン後、3 コマンドで試せます
cd spike/ear-pipeline
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
.venv/bin/python -m earpipe.pipeline transcribe 音源.wav -o 楽譜.musicxml
```

出力の `.musicxml` は MuseScore（無料）でそのまま開けます。

> **AI にセットアップを任せる:** Claude Code / Cursor などの AI コーディングエージェントにこのリポジトリを渡し、[エンジン README のセットアップ手順](spike/ear-pipeline/README.md#2-セットアップ) にある「AI エージェントにセットアップさせる」プロンプトを貼れば、必要な仮想環境（メイン／多声検出／ステム分離）と依存を自動で用意させられます。

> **AI（アプリ）で音源を取り込む際は必要なモジュールをインストールしてください:** 機能ごとに追加モジュールが要ります。**URL取り込み**（YouTube等）= `yt-dlp` と `ffmpeg`（macOS は `brew install yt-dlp ffmpeg`）／**楽器分離** = Demucs用venv（`.venv-demucs`）／**多声検出**（和音・伴奏入り音源）= basic-pitch用venv（`.venv312`・Python 3.12）。入れ方は [エンジン README のセットアップ](spike/ear-pipeline/README.md#2-セットアップ) 参照。未インストールの機能は正直にエラー/フォールバックします。

> **エンジンは既定 `auto` で音源に応じて自動選択されます（Issue #64 で実装）。** 音源のポリフォニーを推定し、伴奏を含む混合音源は `poly`（basic-pitch 多声）、弾き語り・口笛・鼻歌などの単旋律は `mono`（pYIN 単音）を選びます。ノイズは音符化しません。明示指定したい場合のみ `--engine mono|poly` を付けてください。`poly` の利用には basic-pitch 用 Python（`EARPIPE_BP_PYTHON`）が必要で、無い環境では `mono` に正直にフォールバックします。

## なぜ全部公開するのか

AI を使った自動採譜は **ニッチ中のニッチ** だ。「音声を渡したら楽譜が出てくる」を本気で作ろうとした人なら、すぐにわかる。

- 論文はあるが実装がない
- 実装はあるが評価がない
- 評価があるが再現できない
- 有料ツールはブラックボックスで、なぜそう出力するのかが全くわからない

このプロジェクトはその壁を全部体験した。文献をかき集め、試して、失敗して、また試した記録をすべてそのままここに置いてある。ベンチ設計・精度評価・泥臭い実験ログ、ぜんぶ。

**同じ問題に取り組む誰かの足場になれば、それだけで十分な価値がある。**  
だから丸ごと公開した。もし役に立ったら、[GitHub Sponsors](https://github.com/sponsors/tadahappy) で応援してもらえると嬉しい。

---

## 現在地（2027-01-02）

2026年7月に壁となった倍音と実音の識別・演奏可能なTABの問題を再検証中。**採譜精度と、推定済み音符を正しく出力する機能を分けて開発・評価する。**

### mainに統合済み

- [PR #156](https://github.com/iloli-source/EarOnPaper/pull/156)：厳格TABの弦・4指・フレット・持続音の制約を検証。不可能な運指を無理に出さない。
- [PR #169](https://github.com/iloli-source/EarOnPaper/pull/169)：GP5不要のTAB MusicXMLをGUIから直接出力。明示的な「忠実五線譜」モードで量子化済みの音高・開始拍・音価を保持し、同音が重なるMIDIも保持する。従来の表示モード及び既定採譜エンジンは変更しない。固定入力1,482音のMusicXML/MIDI独立読み戻しは1,482/1,482一致。
- [PR #171](https://github.com/iloli-source/EarOnPaper/pull/171)：厳格TAB MusicXMLでカポ・6弦調弦・物理フレット上限を明示指定。未指定は標準調弦/カポ0。自動カポ推定や実演奏の元運指の特定とは別。
- [Mac/WindowsネイティブCI](https://github.com/iloli-source/EarOnPaper/actions/runs/53244740589)：Mac 101、Windows 100、計201件合格、失敗0（既存Windows symlinkテスト1件skip）。実Electron IPCの出力スモークを含む。インストーラー配布、全GUI操作、全曲の採譜精度の保証ではない。

使い方：[エンジンREADME](spike/ear-pipeline/README.md#厳格tab-musicxmlと忠実五線譜)。商用Guitar Proアプリ・GP5は必須ではなく、GP5互換は任意。

### 採譜精度の研究（main未統合）

[研究PR #161](https://github.com/iloli-source/EarOnPaper/pull/161) では複数のモデル・音響証拠・短音救済を比較中。既定エンジンの置換や研究用重みの配布はしていない。

| 評価条件 | 結果 |
|---|---|
| 権利確認済み古い譜面を制御レンダリング・22音源2,477音 | 2,473音検出、誤検出0、音高/開始時刻F1 99.92% |
| 別ギターの録音済み単音を混合した12診断音源594音 | F1 78.66%、同音異弦0/6 |
| 追加の独立楽器の録音単音から混合した8音源423音 | 凍結候補の正解353→356音、誤検出6件維持 |

いずれも全曲の独立した人間の同時演奏での正解率ではない。短音・弱音・密集和音・同音異弦、実演奏→TAB→再生の一致、候補モデルのライセンスと製品統合は継続課題。[#154](https://github.com/iloli-source/EarOnPaper/issues/154) [#155](https://github.com/iloli-source/EarOnPaper/issues/155) [#157](https://github.com/iloli-source/EarOnPaper/issues/157) [#158](https://github.com/iloli-source/EarOnPaper/issues/158) [#160](https://github.com/iloli-source/EarOnPaper/issues/160)。

権利確認できる自作・提供・公有領域の音源を使い、正解は採点専用にする。音源・生成譜面、研究用モデル等の権利・配布条件も別途扱う。

---

## 2026-07-27時点の記録（過去ベースライン）

> **精度の正直な現在地と原理的な限界**: 和音入りTAB譜は出力可能（課題曲の和音縦積み再現率 92.6%・プロ録音10曲平均 77.9% / F1 0.690）。ただし「プロの手書きTABと同じ完成度の全自動生成」は倍音縮退・弦割り当て不定性という物理的な壁により当時は到達できなかった——理由と実測根拠は [docs/tab-limitations.md](docs/tab-limitations.md) にまとめてある（最新公開モデルMuScriptorとの比較含む）。当時の現実的な路線は「たたき台TAB＋人間の仕上げ」。上記の2027年再検証でも完全自動化は未達。

※「フェーズ」は機能実装の P1スパイク/P2 MVP/P3将来構想 を指す（要件一覧参照）。下表はそれとは別の**プロジェクト工程**。

| 工程 | 状態 | 成果物 |
|---|---|---|
| 1. リサーチ | **完了** | [調査結論](docs/research/conclusions-v5.md)・[実行仕様書](docs/research/gate-execution-spec.md) |
| 2. ビジョン | **確定** | [絶対音感エミュレータ](docs/requirements/product-vision.md)（科学・当事者・市場の3方向で裏づけ済み） |
| 3. 要件定義 | **v2.7確定** | [機能一覧117件](docs/requirements/functional-requirements.md)・[非機能一覧50件](docs/requirements/non-functional-requirements.md)・[HTMLビューア](docs/requirements/requirements-viewer.html) |
| 4. UI/UX方針 | **確定** | [デザイン方針書](docs/requirements/uiux/uiux-direction.md) |
| 5. 評価基盤 | **実装済み** | [AIの耳ハーネス](tools/ai-ears/)（4指標・pytest 49件） |
| 6. エンジン開発 | **実装済み** | [Pitchsieve](spike/ear-pipeline/)。既定出力は五線譜/TAB PDF・MIDI・MusicXML（自動評価ハーネス「AIの耳」の**合成データ採点**で満点＝実曲精度の完成ではない）。簡譜/リード/度数/移動ド・GP5・音質診断・ドラム譜・移調/簡略化ほかは**オプトイン副次出力**（`--emit`/`--analysis`/`--format`・既定譜面/GUIには非反映）。孤立検査ゲート(#111)で本番未到達関数を厳密検出し理由付きで凍結。ステム分離は4-stem（vocals/drums/bass/other）と6-stem（ギター/ピアノを個別分離）。BPM・拍子・キーは自動検出に加え任意上書き対応 |
| 7. デスクトップアプリ | **MVP動作（楽器選択対応）** | [app/](app/)（Electron）。ドラッグ&ドロップまたは**YouTube等のURL貼付**（yt-dlpローカル実行・私的利用前提・F-006裁定変更2026-07-23）→**採譜前のモード確認画面**（⚡スピード重視=TAB譜/五線譜から1形式だけ最速生成、📚楽譜の数重視=全形式。2026-07-27）→**Demucsで楽器分離→ギター/ピアノ/ボーカル/ベースを選んで採譜**（同一楽器の複数トラックは1つに混合される制限あり #130）→PDFアプリ内表示（ギターはTAB/五線譜切替・GP風リズム表記/休符/和音囲み #127）→エクスポート。**BPM/拍子/キーの任意指定**（分かる人は指定・未指定は自動）。処理画面は宇宙背景。解析ビュー（信頼度ハイライト＋波形）あり。楽譜エディタ・スペクトログラムは今後（#125） |

## 確定済みの主要判断

- **ビジョン: 絶対音感エミュレータ**。耳（解析エンジン）は楽器非依存、楽器・記譜法は出力プロファイルの選択肢（二層アーキテクチャ原則 NF-050）
- **出力形: デフォルトは五線譜（一次画面含む・ユーザー裁定）＋TAB含む全形式をオプションで網羅**（F-104・プラグイン型出力層NF-045）。「TAB特化」ではない
- **評価: 客観指標＋聴感の二段判定** — 自動採点（AIの耳4指標）＋非音楽家による聴き比べ。数値の飽和より「同じ曲に聞こえる」を最終ゴールとする
- **品質ループは自走**: 合成データで正解付き自動採点ループを回す。人手レビューなしに精度を改善できる
- **完全ローカル処理**: 音源・生成楽譜はネットワークに送信しない。サーバーが成果物に触れない構造を設計原則として維持
- **対応楽曲長**: 現行GUIでの2時間保証・24時間対応は未実証。`chunk` サブコマンドはあるが、GUIの標準採譜経路には未接続（D4M-021・結線と実測完了までこの表示とする）

## 検証プロセス

結論・要件はすべて複数モデルによる批判ループで鍛えてある:

- リサーチ: 批判→調査→改善を4周
- 要件: 批判3巡＋網羅ギャップスキャン＋トレーサビリティ監査（資料40本×要件）
- ビジョン: 絶対音感を論文・当事者証言・市場の3方向から科学的に裏づけ
- UI/UX: 複数モデルで調査→相互レビュー→方向性確定

## ディレクトリ

```
docs/
├── research/          # リサーチ・実行準備
│   ├── conclusions-v5.md        # 事業リサーチ最終結論（v1〜v4も履歴保存）
│   ├── gate-execution-spec.md   # 実行仕様書 改訂3（4ゲート・二段判定）
│   ├── g0-prime-kit.md          # G0'実施キット（自走可能）
│   ├── g0-reviewer-brief.md     # 製品レビュー依頼書（PDF出力実現後に使用・温存）
│   ├── absolute-pitch-*.md      # 絶対音感の3方向調査
│   ├── waveform-*.md / instruments-ui-*.md  # 波形・計器UI調査
│   ├── critique/ rounds/        # 批判ループ・深掘り調査（履歴）
│   ├── youtube-survey.md        # YouTube網羅調査
│   └── naming-clearance.md      # 命名クリアランス（Otohiki第1推奨・決定は保留）
├── requirements/      # 要件定義（v2.7）
│   ├── product-vision.md                # プロダクトビジョン（最上位文書）
│   ├── functional-requirements.md       # 機能117件（MoSCoW・フェーズ・出典つき）
│   ├── non-functional-requirements.md   # 非機能50件（IPA準拠＋固有カテゴリ）
│   ├── requirements-viewer.html         # フィルタ・検索つきビューア
│   ├── critique/                        # 要件への批判3巡・監査レポート
│   └── uiux/                            # UI/UX調査・打ち合わせ・デザイン方針書
tools/
└── ai-ears/           # AIの耳評価ハーネス（音高一致・出だし・テンポ・譜面健全性）
```

## コントリビューション

- **Issue駆動**: 開発作業はIssueを立ててから着手し、結果つきでクローズ
- 前提が変わったら関連ドキュメントを連鎖更新する

