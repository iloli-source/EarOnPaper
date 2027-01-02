# earpipe — Pitchsieve 採譜エンジン

音声ファイル → 五線譜 MusicXML（＋MIDI／PDF／ギターTAB譜 PDF）を**完全ローカル**で処理するパイプライン。
"絶対音感エミュレータ" のコア実装。ライセンス: Apache-2.0。

---

## クイックスタート

### 1. 前提

| 要件 | バージョン |
|---|---|
| Python（メインエンジン） | **3.12 以上**（3.14 推奨） |
| Python（多声検出 Basic Pitch） | **3.12 専用** ※ |
| OS | macOS / Linux / Windows（厳格TAB MusicXMLのネイティブCI済み、全機能・配布版は未検証） |

> ※ Basic Pitch は Python 3.14 未対応のため、3.12 の仮想環境を別途作成して subprocess 経由で呼び出します。多声検出（`--engine poly`）を使わない場合は不要です。

---

### 2. セットアップ

```bash
# リポジトリをクローン
git clone https://github.com/iloli-source/EarOnPaper.git
cd EarOnPaper/spike/ear-pipeline

# メインエンジン用 venv（Python 3.12+）
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
```

#### 多声検出（`--engine poly`）を使う場合のみ

```bash
# Python 3.12 が必要（pyenv 等で用意してください）
python3.12 -m venv .venv312
.venv312/bin/pip install basic-pitch

# または環境変数で既存の Python 3.12 を指定
export EARPIPE_BP_PYTHON=/path/to/python3.12
```

#### ステム分離（`--stem`）を使う場合のみ

```bash
# Demucs 用 venv（依存が重く衝突しやすいため別環境にする）
python3 -m venv .venv-demucs
.venv-demucs/bin/pip install demucs

# または環境変数で既存の Python を指定
export EARPIPE_DEMUCS_PYTHON=/path/to/python
```

> `.venv312` / `.venv-demucs` は **`spike/ear-pipeline` 直下に置けばエンジンが規約で自動検出**します（環境変数の明示指定は任意）。

#### AI エージェントにセットアップさせる

環境構築は **Claude Code / Cursor / Cline などの AI コーディングエージェントに丸ごと任せられます**。リポジトリを開いた状態で次のプロンプトを貼るだけです（AI が README と `requirements.txt` を読んで判断します）:

```text
spike/ear-pipeline の採譜エンジンを macOS/Linux で動くようにセットアップして。
1. メインエンジン用 .venv を Python 3.12+ で作り requirements.txt を入れる
2. 多声検出(--engine poly / auto)用 .venv312 を Python 3.12 で作り basic-pitch を入れる
3. ステム分離(--stem)用 .venv-demucs を作り demucs を入れる
4. 各 venv は spike/ear-pipeline 直下に置く（エンジンが規約で自動検出するため）
5. GUIアプリのURL取り込み(YouTube等)も使うなら yt-dlp と ffmpeg をインストールする
   (macOS: brew install yt-dlp ffmpeg)
6. 動作確認として下記を実行し、エラーが無く出力ファイルが生成されることを報告して:
   .venv/bin/python -m earpipe.pipeline transcribe <サンプル音源> \
     -o out.musicxml --pdf out.pdf --tab out_tab.pdf --stem other --engine poly
```

#### GUIアプリ（app/・URL取り込み）を使う場合のみ

音源のURL取り込み（YouTube等）はユーザーマシン上の `yt-dlp` をローカル実行します。**AIで音源を取り込む際は必要なモジュールをインストールしてください**:

```bash
# macOS (Homebrew)
brew install yt-dlp ffmpeg
```

環境変数 `EARPIPE_YTDLP` で実行ファイルを明示指定することもできます（未指定時は Homebrew → PATH の順で自動探索）。未インストールの場合、URL取り込みはエラーメッセージで正直に案内します。

> **なぜ venv を 3 つに分けるか**: Basic Pitch は Python 3.12 専用、Demucs は依存が重く衝突しやすいため、メイン／多声検出／ステム分離をそれぞれ独立させています。mono 採譜だけなら `.venv` 1 つで動きます。

---

### 3. 採譜してみる

```bash
# 既定（--engine auto: 音源に応じ mono/poly を自動選択）
.venv/bin/python -m earpipe.pipeline transcribe 音源.wav -o 楽譜.musicxml

# 多声 + MIDI も出力
.venv/bin/python -m earpipe.pipeline transcribe 音源.wav \
    --engine poly \
    -o 楽譜.musicxml \
    --midi 楽譜.mid

# フィールド録音（雑音まじり）
.venv/bin/python -m earpipe.pipeline transcribe 録音.wav \
    --engine poly \
    --field-mode \
    -o 楽譜.musicxml

# ギターTAB譜 PDF（コードネーム＋押さえ図つき）
.venv/bin/python -m earpipe.pipeline transcribe 音源.wav \
    -o 楽譜.musicxml \
    --tab 楽譜_tab.pdf
```

> **対応入力形式:** wav / mp3 / flac など librosa が読める形式

#### 出力

| ファイル | 内容 |
|---|---|
| `.musicxml` | 五線譜（MuseScore / Finale / Sibelius 等で直接開ける） |
| `.mid` | MIDI（DAW に取り込み可） |
| `--pdf` | 五線譜 PDF（Verovio 浄書） |
| `--tab` | ギターTAB譜 PDF（6弦標準EADGBE・コード帯つき。下記参照） |
| 標準出力 JSON | イベント数・音符数・推定 BPM・先頭無音カット秒・チューニングずれ・区間テンポ等 |

#### 前処理: 先頭無音の自動トリム

音源の頭の無音（曲前の空白）は楽譜の先頭を休符にして精度を落とすため、
**最初に音が鳴る位置まで自動で詰めてから採譜します**（ユーザー実測で精度向上を確認・2026-07-20）。
カットした秒数は JSON の `trimmed_leading_sec` で報告します。音の頭を削らないよう 0.05 秒のマージンを残します。

#### 厳格TAB MusicXMLと忠実五線譜

GP5や商用Guitar Proアプリなしで、採譜済みMusicXMLから厳格なギターTAB MusicXMLを生成できます（[#169](https://github.com/iloli-source/EarOnPaper/pull/169)、[#171](https://github.com/iloli-source/EarOnPaper/pull/171)）。

```bash
# 既存のMusicXMLから、標準調弦で厳格TABを生成（再採譜なし）
.venv/bin/python -m earpipe.pipeline render --from-musicxml 楽譜.musicxml --format tabxml=楽譜_tab.musicxml

# カポ2での厳密TAB（開放弦はカポ前、物理フレット上限19）
.venv/bin/python -m earpipe.pipeline render --from-musicxml 楽譜.musicxml --format tabxml=楽譜_tab.musicxml --guitar-capo 2 --guitar-max-fret 19

# 明示的な変則調弦（低音→高音、MIDI音高）
.venv/bin/python -m earpipe.pipeline render --from-musicxml 楽譜.musicxml --format tabxml=楽譜_tab.musicxml --guitar-tuning 38,45,50,55,59,64

# 忠実五線譜モードで量子化済みの音符を保持
.venv/bin/python -m earpipe.pipeline transcribe 音源.wav -o 楽譜.musicxml --faithful-staff --midi 楽譜.mid
# 忠実五線譜MusicXMLから格子MIDIを再生成
.venv/bin/python -m earpipe.pipeline render --from-musicxml 楽譜.musicxml --faithful-midi 楽譜.mid
```

Windowsでは上記 `.venv/bin/python` を `.venv\Scripts\python.exe` に読み替えてください。ネイティブCIはCairoの依存も検証しています（[ワークフロー](../../.github/workflows/tab-native-smoke.yml)）。

- 厳格TABは各弦の重複、最大4指、フレット幅、保持音などの制約を検査し、割当不能ならエラーを返します。音を黙って省略・移調しません。従来の簡略化TAB/PDFとは別モードです。
- カポ・調弦は既定値（カポ0、6弦標準EADGBE、物理上限19）を維持。非既定の設定は厳格TAB MusicXML専用で、GP5・旧TAB PDF・コード譜との同時出力は不可。自動認識ではありません。
- GUIの「忠実五線譜（実験版）」を選ぶと格子MIDIと整合。キー上書き・コードラベルは非対応。旧表示は既定のまま。厳格TAB MusicXMLの出力時にカポ、開放弦MIDI、物理フレット上限を指定できます。
- 固定入力のMusicXML/MIDI読み戻し1,482/1,482一致、[ネイティブCI](https://github.com/iloli-source/EarOnPaper/actions/runs/53244740589) はMac101/Windows100合格（Windowsのsymlinkテスト1件skip）、GP5不要。採譜の真値一致・実際の弦/指や全GUI操作・インストーラーの保証とは別です。

#### 従来のギターTAB譜PDF（出力プロファイル・NF-045）

- **運指割り当て**: ポジション（4フレット幅＋開放弦）単位の動的計画法で**手の移動が最小**になる弦・フレットを選ぶ（ローコード偏重を回避）
- **音域外の音**: オクターブ折り返しで収め、折り返した音数を正直に報告（`n_octave_shifted`）
- **コード帯**: クロマ・テンプレート相関でコードを推定し、変化点にコードネーム＋押さえ図を表示。確信度が閾値未満の区間は誤魔化さず **N.C.** と表示
- `--tab-plain` で押さえ図なし版（コードネームのみ）を同時生成、`--no-chord-diagrams` で図を無効化

---

### 4. オプション一覧

```
transcribe 音源 [オプション]

  -o, --output FILE      MusicXML 出力先（省略時: 入力名.musicxml）
  --midi FILE            MIDI 出力先（任意）
  --pdf FILE             五線譜 PDF 出力先（-o と同時に指定）
  --tab FILE             ギターTAB譜 PDF 出力先（6弦標準EADGBE・コード帯つき）
  --tab-plain FILE       押さえ図なしTAB（コードネームのみ）の出力先
  --no-chord-diagrams    TABのコード帯を押さえ図なしにする（既定は図あり）
  --engine auto|mono|poly  auto=音源に応じ自動選択（**既定**・#64）/ mono=pYIN単旋律 / poly=Basic Pitch多声
  --sensitivity auto|normal|high
                         poly 検出感度（auto=密度適応・既定、high=弱音拾う）
  --field-mode           フィールド録音モード（SNR 適応・非音程成分を除去）
  --postfilter           幽霊音符除去フィルタ（既定 OFF）
  --timing grid|raw      MIDI タイミング（grid=楽譜整合/既定、raw=実タイミング）
  --title TEXT           楽譜タイトル（省略時: ファイル名）
  --stem NAME            ステム分離して指定楽器だけ採譜（vocals/drums/bass/other・要Demucs）
  --tab-mono             TAB譜を各拍の主旋律1音に絞る（多声ステム抽出時に演奏可能な単音TABにする）
  --bpm N                テンポを数値で指定（自動検出を上書き）
  --bpm-range LO-HI      テンポ範囲を指定 例:60-90（倍/半分の取り違えを範囲へ畳み込んで補正）
  --beat 4/4|3/4|2/4     拍子を指定（自動検出を上書き）
  --key TONIC            キーの主音を指定 例:C C# A（--mode と併用・自動検出を上書き）
  --mode major|minor     キーの旋法（既定major）
  --format KEY[=PATH]    追加の出力形式（複数可）: tabxml/jianpu/leadsheet/ust/abc/lilypond/gp5
  --faithful-staff       忠実五線譜モード（実験版。量子化した音符を保持）
  --guitar-capo N        厳格TAB MusicXMLのカポ位置（既定0）
  --guitar-tuning LIST   カポ前の開放6弦MIDI音高（低音→高音）
  --guitar-max-fret N    物理フレット上限（既定19、最大24）
  --analysis KEY[=PATH]  解析テキスト（複数可）: movable_do（移動ド）/roman（度数）/nashville
  --emit KEY[=PATH][#k=v] 実装機能のオプトイン副次出力（複数可）。既定の記譜出力は不変。
                         例: --emit validate / --emit simplify#level=0.7 / --emit diagnose
                         （drums/velocity/sustain/transpose/handoff/profile 等 30種以上）
```

`transcribe` 以外のサブコマンド:

```
render --from-musicxml FILE --format tabxml=FILE [--faithful-midi FILE]  再採譜なしで出力（忠実MIDIには忠実五線譜が必要）
separate 音源 --out-dir DIR [--model M]  ステム分離のみ実行し各stemのwavパスをJSONで返す（採譜なし）。
                                         既定 htdemucs_6s（ギター/ピアノも分離）。GUIの楽器選択用
separate-transcribe 音源 --out-dir DIR   ステム分離して楽器毎に別譜面（F-003）
chunk 音源 --out-dir DIR [--max-sec N]   長尺音源を無音優先で複数wavに分割（F-004）
diff A音源 B音源 [-o FILE]               2音源を採譜し音符列の意味論的差分を出力
compare 原音 transcription [--report F]  AIの耳（ai-ears）で比較評価
record --out FILE [--seconds N] [--transcribe]  マイク/ライン録音（F-005・要sounddevice）
rights                                   採譜物の権利ガイダンス（配布/販売前の著作権注意・F-073）
```

> **注意**: `--format`/`--analysis`/`--emit` は**オプトインの副次出力**で、素の `transcribe` の
> 既定出力(五線譜/MIDI/PDF/TAB)には反映されない。厳格TAB MusicXML等のGUIに明示接続した形式を除き、
> 「CLIから到達可能」であって「既定挙動に組込み済み」ではない。「ユニット緑だが本番未到達」を機械ゲート
> （`scripts/check_orphan_exports.py`・CI常設）で厳密検出する。関数は名前import/直接呼び出しでの
> 到達を要求し、実装済みだが未到達の関数は理由付きで allowlist(現9件)に凍結している。

---

### 5. 音質と限界（正直な記録）

| 指標 | 値 | 条件 |
|---|---|---|
| Note F1@100ms（raw） | **0.765** | PD 正解付き 15 曲・多声 auto |
| score_rhythm（楽譜レベル） | **0.410** | 同上 |
| キー主調正解率 | **86.7%** | PD 15 曲 |
| 基準ピッチ補正精度 | **±5 cents** | A=440 ±50 cents の変則音源 |
| フィールド録音（雑音のみ） | 誤発火 **0.000** | 27 条件すべて |

**既知の限界:**
- テンポは一定テンポを仮定（ルバート・途中変速には追従しない）
- 拍子推定はアクセント周期から L/4 を推定（確証が弱い場合は 4/4 に退避）
- 転調追従は未実装（曲全体で単一調を推定）
- 高速トリル・装飾音は min_dur の下限で消失する場合あり
- **同一楽器の複数トラック（ツインギター・ピアノ連弾等）は分離できない**（#130）:
  Demucs は楽器クラス単位の分離のため 1 つのステムに混合される。混合ステムは
  ポリフォニー高判定になり、ギター TAB は各瞬間の最も目立つ音を拾った
  単旋律（リード/バッキング混在の 1 本の線）になる。コード帯がバッキングの
  和声情報を補足する。楽器インスタンス分離は現行研究でも未解決級（将来の R&D 枠 #114）

---

### 6. テスト

```bash
# エンジン全テスト（1165 件）
.venv/bin/python -m pytest tests/ -q

# 並列実行（pytest-xdist）
.venv/bin/python -m pytest tests/ -n 20 -q

# カバレッジつき
.venv/bin/python -m pytest tests/ --cov=earpipe --cov-report=term-missing

# AI の耳（審判ハーネス・64 件）
cd ../../tools/ai-ears
.venv/bin/python -m pytest tests/ -q
```

---

### 7. 正解付きベンチ（PD コーパス）

`tools/ai-ears/testdata/pd-corpus/` に正解 MIDI を配置した上で実行します（詳細は `bench/README`・著作権消滅 PD 曲のみ対象）。

```bash
# 基本ベンチ
.venv/bin/python bench/bench_pd.py

# 密度適応の受入測定（C1/C3 合格確認）
.venv/bin/python bench/bench_pd.py --adaptive

# キー・綴り計測（C4 合格確認）
.venv/bin/python bench/bench_key_spelling.py

# 拍子整合・譜面検査（C3/#57 / C5/#59 合格確認）
.venv/bin/python bench/bench_score_checks.py
```

---

### 7.5 実曲スモーク（YouTubeギター10本・テスト時必須）

合成データ(PD)が緑でも実曲では破綻し得る（#136: 歪みギターステムでテンポ推定が既定値退避）。
権利確認済みの音源を用いた実演奏スモークで比較し、**精度改善は生データのメトリクス改善で効果を証明してから採用する**（2026-07-24 運用ルール）。

```bash
# 権利確認済みの入力のみを使用すること。無許諾楽曲の外部取得はしない。
# 既存の実曲スモークスクリプト（許諾のある入力でのみ実行）
.venv/bin/python usertest/yt_guitar_smoke.py

# 疎通確認（1本だけ）
.venv/bin/python usertest/yt_guitar_smoke.py --limit 1
```

結果は `usertest/output/yt-guitar/report.md`（クロマ一致・オンセット相関・bpm_source・警告一覧）。

```bash
# 正解付き実曲ベンチ(#144): 作曲者本人演奏を絶対正解とするnoteレベルF1(参照データはローカル専用)
.venv/bin/python usertest/gt_bench_yume.py
```

検出モデル比較R&D(#145)用に `mt3-infer` を別venvで併設できる（要 `brew install git-lfs`）:

```bash
python3.12 -m venv .venv-mt3 && .venv-mt3/bin/pip install mt3-infer
.venv-mt3/bin/mt3-infer transcribe -m mr_mt3 入力.wav -o 出力.mid   # MR-MT3(MIT・比較実測でrecall 0.95)
```

比較実測(2026-07-25・夢見るベンチ): MR-MT3はrecall 0.953だがprecision 0.42(F1 0.59)、
basic-pitch+証拠スタック(本体)がF1 0.74-0.76で最良。MT3-PyTorchは本素材で機能せず(F1 0.16)、
YourMT3はmt3-infer 0.2.0で実行不能。詳細: docs/research/amt-model-successors-research.md

譜面から合成した再生音 `render.wav` が各曲フォルダに残り、原音との聴き比べエビデンスになる。
音源は gitignore 配下(`usertest/input/yt-guitar/`)に保存され、リポジトリには混入しない（私的テスト利用・F-006裁定と同方針）。

---

### 8. ディレクトリ構成

```
spike/ear-pipeline/
├── earpipe/
│   ├── pipeline.py          # CLI + オーケストレータ
│   ├── contracts.py         # 契約 IF（PitchEvent / QuantizedNote 等）
│   └── services/
│       ├── stem/            # 前処理・フィールド分類
│       │   └── preprocess.py # ロード・先頭無音トリム
│       ├── ear/             # 音高検出（mono=pYIN / poly=Basic Pitch）
│       │   ├── tuning.py    # 基準ピッチ補正（A=440±50cents）
│       │   └── adaptive.py  # 密度適応の自動感度選択
│       ├── rhythm/          # テンポ推定・量子化・拍子推定
│       │   ├── quantize.py  # 格子量子化・estimate_grid
│       │   ├── tempo_map.py # 区間別テンポ系列
│       │   └── meter.py     # 拍子推定（アクセント周期）
│       └── notate/          # 記譜・出力プロファイル（NF-045）
│           ├── score.py     # music21 Score 構築
│           ├── spelling.py  # キー推定・異名同音スペリング
│           ├── engrave.py   # Verovio → 五線譜 PDF
│           ├── tab.py       # ギターTAB譜 PDF（運指DP・重なり検査）
│           ├── chord.py     # コード推定（クロマ・テンプレート相関）
│           └── chord_shapes.py # コード押さえ図（開放形＋バレー計算）
├── tests/                   # pytest（1165 件）
├── bench/                   # PD 正解付きベンチ
├── usertest/                # 体験テスト（採譜→聴き比べビューア。音源は非公開）
└── requirements.txt
```

---

### 9. 設計原則

- **完全ローカル**: 採譜〜出力の全経路でネットワーク送信ゼロ（ソケット遮断テストで実証）
- **二層構造**: 耳（楽器非依存）と記譜（出力プロファイル）を分離。TAB / 简谱等はプラグイン層（NF-045）で追加可能
- **依存は一方向**: stem → ear → rhythm → notate。循環依存は静的テストで禁止
- **正直な退避**: 格子で説明できない入力はデフォルト値を返し、黙って誤った結果を返さない

---

### 10. ライセンス

Apache-2.0。Basic Pitch（Spotify）も Apache-2.0。Verovio は LGPL-3.0（配布形態に注意・[ADR-004](../../docs/architecture/ADR-004-verovio.md) 参照）。
