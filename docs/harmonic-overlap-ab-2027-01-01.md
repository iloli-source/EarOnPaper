# #155 倍音の独立再検証（2027-01-01）

## 何を測ったか
著作物ではない、一定長の単音・二音（基本周波数、強い倍音、遅れて鳴る独立上音、弱い基音、無音）の診断信号11件。各2.6秒、17正解ノート、22050 Hz。音高と開始時刻±100msで一対一マッチしたmicro F1（音価や弦一致は対象外）。データセットや実録音のベンチマークに置き換えない。

| 方式 | TP | FP | FN | 音符F1 |
|---|---:|---:|---:|---:|
| Basic Pitch 0.4.0 TFLite normal 生出力 | 17 | 24 | 0 | 0.586 |
| 既存常時処理 (+19/24/28整理、オクターブ/5度裁定、ストローク補完) | 17 | 26 | 0 | 0.567 |
| 上記＋既存オプションpostfilter | 16 | 6 | 1 | 0.821 |
| HCQT+Mel fold1 TAB出力を音高イベント化 | 5 | 26 | 12 | 0.208 |
| HCQT+Mel fold1 補助multi-pitch head（固定閾値0.5） | 2 | 23 | 15 | 0.095 |

実際にCPU上で推論。BPは別venv、0.4.0公式nmp.tflite、TensorFlow CPU 2.16.2、NumPy1.26.4、resampy0.4.2、setuptools80.9.0（旧pkg_resources互換）。正式パッケージ依存条件とは異なる既存製品同様のTFLite互換実験。HCQTはtorch2.11.0+cpu、librosa0.11.0。公式著者ソースの設定でHCQT6倍音＋Mel、19フレーム窓を再構成し、fold1の検証閾値0.45を固定。学習コード/データは不使用。frame→noteは3フレーム以上（50ms以上）連続の同一ピッチ。モデルの論文値はフレーム指標で上表と異なる。HCQTは単音合成波に分布が合わない可能性が大きく、実録音で逆転し得る。現時点で置き換えない。

既存postfilterは上方幽霊を減らした一方、同じ波形を用意して（一つの基音に強い2倍音／基音＋同じ位相・持続の独立上音）別の真値を与えた2ケースには同じ出力を返す。入力サンプルは完全一致。同一波形の区別は音のみから一意には決められない。遅い上音や他の独立倍音など追加証拠を使って確率的に改善する余地はある。既存postfilterも全曲一律ONにする根拠ではない。

## 次段階の採用判断
- Harmonica: 0.3.1 (12/31公開) [PyPI](https://pypi.org/project/harmonica-amt/) 非公式再実装。コードMIT、同梱重みはCC BY-NC-SA 4.0、研究用途のGOAT由来を含む。商用組込み不可のためダウンロードせず、採用対象から外す。論文著者の公式重みは未確認。
- [HCQT+Mel code](https://github.com/ErenReyhanlioglu/Guitar-Transcription) ec63f36b3329020211665ae4be18a949647edf8f と[weights](https://github.com/ErenReyhanlioglu/Guitar-Transcription-Weights) a03b4470a69bffa7799b1926da8eea21b5d3c204 は双方MIT。fold1 model_best.pt SHA-256 3562b9fae650a407e8889d1bf860556dc82a7920e3b66fbc15d47c2cbcb5270e を weights_only=True で安全側の読込み。学習元GuitarSetは [CC BY 4.0](https://zenodo.org/records/3371780) と明示されるが音源データは取得していない。論文は査読中。著者実装のfeature抽出と[amt-tools](https://github.com/cwitkowitz/amt-tools) のVQT/Mel式に従った再構成（元環境完全同一ではない）。
- [Noise2Fret](https://github.com/RiccardoVib/Noise2Fret) コードMIT、README/releaseから利用可能な学習済み重みを確認できず。未推論。
- Astra 6.3は別の音響検証サブレイヤーとして検討。現時点で外部モデルに音源送信・課金していない。公開モデルを安全な試験素材で同条件に比較してから、例えば基音/上音の候補と信頼度を提示して再判定、原音と採用理由を残し、運指最適化と役割を分ける。

## 再現
```sh
# 既存エンジン/venv の Basic Pitch worker を指定。ネットワーク遮断のローカル推論
EARPIPE_BP_PYTHON=/path/to/bp-python PYTHONPATH=. python bench/bench_harmonic_overlap.py --output-dir /tmp/isolated_cases
# 任意のローカルで監査済み・ライセンス確認済みチェックポイント
PYTHONPATH=. python bench/bench_hcqt_overlap.py --source-dir /path/to/Guitar-Transcription --checkpoint /path/to/fold_1/model_best.pt --config /path/to/config.yaml --case-dir /tmp/isolated_cases
```

出力JSONは診断用。合成信号と第三者素材はコミットしない。本結果は2026-07の実録音F1 0.69と直接比較不可。次は自作の独立撥弦テスト、また本人に提供許可を得た実ギター演奏を使って、重複倍音・同時/遅延上音を区別する。

## エクスポートの独立再検証 (#154)
旧方式の5ケース（単音、持続重複、跨ぎ音、休符、同時異音価）を音高・開始・継続拍の完全一致で採点。通常五線MusicXMLは2/5、旧GP5は1/5、内部厳密割当は5/5。元音価を保持するTAB交換形式が必要と判断し、`tabxml` を実験形式で追加した。旧PDFの単一リズム帯とGP5を厳密出力と同一視しない。

前PR時点の全Pythonテストを、ローカルのBasic Pitch/TFLiteとPyGuitarPro 0.11を導入した環境で回した結果、1327 pass / 19 skip / 2 fail（日本語・韓国語PDFのCJKフォント埋め込み。両該当ファイルとテストはmainから変更なし）。これは今回の新tabxml変更前に収集・起動したsuite。追加実装には別途対象テストを実行。Mac実機、CJKフォントの確認は未完。

追加の厳密TAB MusicXML、既存GP5、相互変換、CLI統合、運指の対象テスト98件は全合格（audioread非推奨警告3件）。ruff F・孤立エクスポート検査・MusicXML XSD/Verovio読込も合格。新規モデルの商用採用とGUIは保留。
