"""パイプライン統括とCLI: 音声ファイル → 耳 → 量子化 → 五線譜MusicXML/MIDI。

使い方: pipeline.py transcribe input.wav -o out.musicxml [--midi out.mid]
完全ローカル処理(外部送信なし)。
"""

import os

# #144 決定性(2026-07-26): BLAS/FFTのマルチスレッド浮動小数点加算で CQT/pYIN の
# 結果が実行毎に微妙に揺れ、三連/二分系の境界(80⇔105BPM)で増幅されて採譜全体が
# 変わっていた(bp_worker単体は決定化済みでも本体プロセスが残っていた)。
# 重い数値ライブラリのimport前にシングルスレッドへ固定する。
for _v in ("OMP_NUM_THREADS", "OPENBLAS_NUM_THREADS", "MKL_NUM_THREADS",
           "VECLIB_MAXIMUM_THREADS", "NUMEXPR_NUM_THREADS"):
    os.environ.setdefault(_v, "1")

import argparse
import json
import math
import re
import sys
import shutil
import tempfile
from dataclasses import asdict, replace
from pathlib import Path


from earpipe.services.ear import (
    apply_postfilter,
    arbitrate_octaves,
    complete_fifths,
    complete_missed_strokes,
    cleanup_upper_harmonics,
    bp_python_path,
    choose_engine,
    detect_events,
    detect_events_adaptive,
    detect_events_poly,
    select_events,
)
from earpipe.services.ear.tuning import correct_tuning_file
from earpipe.services.notate import (
    to_score,
    write_midi,
    write_midi_raw,
    write_musicxml,
    write_pdf,
    write_tab_pdf,
)
from earpipe.services.notate.chord import estimate_chords
from earpipe.services.notate.tab_playability import DEFAULT_SETUP, GuitarSetup, UnplayableTabError
from earpipe.services.notate.chordchart import render_chordchart_pdf
from earpipe.services.emitters import (
    EmitContext,
    default_emit_path,
    emit as run_emit,
    emitter_keys,
)
from earpipe.services.notate.analysis_dispatch import (
    AnalysisContext,
    default_analysis_path,
    dispatch_analysis,
)
from earpipe.services.notate.score_diff import diff_notes
from earpipe.services.quality.client import run_compare
from earpipe.services.rights import rights_notice, rights_summary
from earpipe.services.stem.chunk import split_into_chunks
from earpipe.services.notate.dispatch import (
    DispatchContext,
    default_out_path,
    dispatch_format,
)
from earpipe.services.rhythm import (
    BPM_DEFAULT,
    GRID_PER_BEAT,
    anchor_to_zero,
    estimate_grid_ex,
    estimate_tempo_map,
    quantize_events,
)
from earpipe.services.rhythm.audio_tempo import estimate_audio_tempo
from earpipe.services.rhythm.quantize import BPM_MAX, BPM_MIN
from earpipe.services.stem import (
    MELODIC_STEMS,
    STEMS,
    analyze_field,
    denoise,
    load_audio,
    separate_stems,
    trim_leading_silence_file,
)


def _apply_bpm_override(
    bpm_est: float,
    override: float | None,
    rng: tuple[float, float] | None,
) -> float:
    """テンポの任意上書き。exact指定があれば置換、範囲指定なら推定値を
    ×2/÷2で範囲へ畳み込む(倍/半分の取り違え=オクターブ誤りを補正)。"""
    if override is not None:
        value = float(override)
        if not math.isfinite(value) or not 10.0 <= value <= 1000.0:
            raise ValueError(f"BPMは10〜1000の有限値で指定してください: {override!r}")
        return value
    if rng:
        lo, hi = rng
        if not all(math.isfinite(v) for v in (lo, hi)) or lo < 10.0 or hi > 1000.0 or hi <= lo:
            raise ValueError(f"BPM範囲が不正です: {rng!r}")
        b = float(bpm_est)
        if not math.isfinite(b) or b <= 0:
            b = BPM_DEFAULT
        for _ in range(6):
            if b < lo:
                b *= 2
            elif b > hi:
                b /= 2
            else:
                break
        return b
    value = float(bpm_est)
    return value if math.isfinite(value) and value > 0 else BPM_DEFAULT


def transcribe_file(
    in_path: str | Path,
    out_musicxml: str | Path | None = None,
    out_midi: str | Path | None = None,
    out_pdf: str | Path | None = None,
    out_tab: str | Path | None = None,
    out_tab_plain: str | Path | None = None,
    out_chordchart: str | Path | None = None,
    engine: str = "auto",
    sensitivity: str = "auto",
    postfilter: bool = False,
    field_mode: bool = False,
    timing: str = "grid",
    title: str | None = None,
    chord_diagrams: bool = True,
    tab_monophonic: bool = False,
    bpm_override: float | None = None,
    bpm_range: tuple[float, float] | None = None,
    beats_per_measure: int | None = None,
    time_signature: str | None = None,
    key_tonic: str | None = None,
    key_mode: str = "major",
    stem: str | None = None,
    chords_on_staff: bool = False,
    formats: list[tuple[str, str]] | None = None,
    analyses: list[tuple[str, str]] | None = None,
    emits: list[tuple[str, str, dict]] | None = None,
    tab_optional: bool = False,
    faithful_staff: bool = False,
    guitar_setup: GuitarSetup = DEFAULT_SETUP,
) -> dict:
    """音声ファイルを採譜する。engine: auto(既定・#64) / mono(pYIN単音) / poly(basic-pitch多声)。

    auto は音源のポリフォニーを推定して mono/poly を自動選択する(engine_select.choose_engine)。
    混合音源(伴奏あり)はpoly、純単旋律はmonoが選ばれる。poly不能な環境ではmonoへ正直に退避。

    poly の感度は密度適応 sensitivity="auto" が既定(Issue #54):
    normal/high両感度で検出し、high/normal検出数比≥2.3で「normalが取りこぼす
    高密度曲」と判定してhighを採用する(PD15曲で完全分離を実測)。
    normal/high の明示指定(#32)と #31(幽霊除去 postfilter)も選べる。postfilter の既定は False —
    PD15曲実測で倍音フィルタが本物のオクターブ重ねを誤除去し平均で逆効果だったため
    (bench_out/results_rhythm_configs.json)。合成ケースでは設計どおり動くため
    オプトインで残し、再設計の方向性は Issue #31 クローズコメントに記録。

    field_mode の制約(レビュー#40 M7): 降噪(denoise)が効くのは mono 経路のみ。
    poly は bp_worker がファイルパス入力のため降噪波形を渡せず、SNR適応の
    選択フィルタ(select_events)のみ適用される。降噪波形の一時ファイル経由は
    将来課題。
    戻り値: engine / n_events / n_notes / bpm / notes。
    """
    _validate_guitar_setup_outputs(guitar_setup, formats, bool(out_tab or out_tab_plain or out_chordchart))
    if faithful_staff and (not out_musicxml or chords_on_staff or key_tonic):
        raise ValueError(
            "Faithful staff requires MusicXML; chord labels and key override "
            "are not yet supported"
        )
    if faithful_staff and time_signature and time_signature not in (
        "2/4", "3/4", "4/4", "5/4", "6/4", "7/4",
    ):
        raise ValueError("Faithful staff requires a supported quarter-note meter")
    in_path_orig = in_path

    # ステム分離(F-003): --stem 指定時は先に音源を4ステム分離し、指定ステムだけを
    # 以降の採譜対象にする(楽器毎に分けて譜面化するユーザー要望)。分離は重い前処理で
    # アーティファクトが採譜を悪化させうるためオプトイン(先行リサーチの反映)。
    # 分離wavは一時ディレクトリに出力し、本関数終了時に片付ける。
    stem_tmp_dir = None
    stem_used = None
    trim_tmp = None
    tuned_tmp = None
    try:
        if stem is not None:
            if stem not in STEMS:
                raise ValueError(f"--stem は {STEMS} のいずれか(指定: {stem!r})")
            stem_tmp_dir = Path(tempfile.mkdtemp(prefix="earpipe_stem_"))
            result_sep = separate_stems(in_path, stem_tmp_dir)
            if stem not in result_sep.stems:
                raise ValueError(f"ステム {stem!r} が分離結果に存在しません")
            in_path = result_sep.stems[stem]
            stem_used = stem

        # 先頭無音トリム: 曲前の無音は楽譜の頭を休符にして精度を落とすため、
        # 音が鳴ったところから採譜する(ユーザー実証 2026-07-20: 0.67秒カットで精度向上)。
        # カットがあった場合のみ一時wavが作られ、本関数終了時に削除する。
        trimmed_path, trimmed_sec = trim_leading_silence_file(in_path)
        trim_tmp = trimmed_path if trimmed_path != Path(in_path_orig) else None

        # C1基準ピッチ補正(#55): A=440から8cents以上ずれていれば補正済み一時wavに差し替える
        # (in-tune入力は無補正パススルー)。一時ファイルは本関数終了時に削除する。
        # 削除対象は「補正で新規作成された一時ファイル」のみ。str/Path混在でも
        # 入力ファイル本体を誤って消さないよう、実体パスの一致で判定する(修正済みバグ)
        corrected_path, tuning_offset = correct_tuning_file(trimmed_path)
        tuned_tmp = corrected_path if corrected_path != trimmed_path else None
        in_path = corrected_path

        analysis = None
        y_loaded = None
        if field_mode:
            y_loaded, sr_loaded = load_audio(in_path)
            analysis = analyze_field(y_loaded, sr_loaded)

        # エンジン自動選択(#64): 混合音源はmono(pYIN単旋律)だとほぼ拾えず、純単旋律は
        # poly(basic-pitch)だとオクターブ倍音を誤検出する。音源のポリフォニーを推定して
        # 切り替える。先に安価なmono検出を回し、被覆率も判定材料にする。
        engine_choice = None
        resolved_engine = engine
        mono_events_cache = None
        if engine == "auto":
            if y_loaded is not None:
                y, sr = y_loaded, sr_loaded
            else:
                y, sr = load_audio(in_path)
            if field_mode:
                y = denoise(y, sr)
            mono_events_cache = detect_events(y, sr)
            engine_choice = choose_engine(
                y, sr, mono_events_cache, poly_available=bp_python_path() is not None
            )
            resolved_engine = engine_choice.engine

        adaptive_report = None
        if resolved_engine == "poly":
            if sensitivity == "auto":
                selection = detect_events_adaptive(in_path)
                events = selection.events
                adaptive_report = {
                    "profile": selection.profile,
                    "ratio": round(selection.ratio, 3) if selection.ratio != float("inf") else "inf",
                    "n_normal": selection.n_normal,
                    "n_high": selection.n_high,
                    "density_guard": selection.density_guard,  # #137: 嵐退避の正直表示
                }
            else:
                events = detect_events_poly(in_path, sensitivity=sensitivity)
            # #147 剪定実験ゲート(env限定・既定OFF): 検出直後confのフロア。
            # 補完段(5度/ストローク)は意図的に低confを付けるため、必ず補完より前に
            # 適用する。適応プロファイル選択の後段なので選択比率にも干渉しない。
            # A/B実測(2026-07-26, floor=0.35, GuitarSet10曲): F1 0.690→0.692 に対し
            # 縦積み再現率 0.779→0.757 と退行。低confは和音構成音に偏るため
            # confフロアは和音再現と衝突する — 既定採用しない(再現用に残す)。
            conf_floor = float(os.environ.get("EARPIPE_POLY_CONF_FLOOR", "0") or 0)
            if conf_floor > 0:
                events = [e for e in events if e.confidence >= conf_floor]
            # #144: +19/24/28の弱い上方倍音は常時クリーンアップ(正解付き実曲で実測調律。
            # +12はパワーコードのオクターブ構成音と分離不能のため触らない)
            events = cleanup_upper_harmonics(events)
            # #144: オクターブ構成音の裁定 — 偶数倍音比の物理的証拠で+12の
            # 見落とし補完と幽霊除去を行う(分離不明瞭なら何もしない)
            try:
                y_arb, sr_arb = load_audio(in_path)
                # #144: 5度補完→オクターブ裁定の順(逆順は夢見る0.771→0.750と退行)。
                # ただし裁定のパワーコード文脈判定は検出器ネイティブの5度に限定する。
                # 補完5度に文脈を作らせると2声曲でオクターブ裁定が+12幽霊を量産する
                # (muzyx実測 0.830→0.824)
                native = list(events)
                events = complete_fifths(events, y_arb, sr_arb)
                events = arbitrate_octaves(events, y_arb, sr_arb, context_events=native)
                # #144: 検出器がまるごと落とした一打を実測オンセット+曲内語彙で復元
                # (裁定後の最も確からしい語彙で照合するため最後段)
                events = complete_missed_strokes(events, y_arb, sr_arb)
            except Exception:
                pass  # 裁定の失敗で採譜を落とさない
            # 履歴(#144): posterior(生事後確率)によるテンプレ補完はA/Bで下位互換と実測
            # (兄弟音CQT補完あり時 F1 0.618 vs OFF 0.808)のため撤去。CQT相対証拠の方が
            # note事後確率(欠落メンバーで0.1前後に沈む)より判別力が高い。
            if postfilter:
                events = apply_postfilter(events)
        elif mono_events_cache is not None:
            # auto選択でmonoに決まった場合は再検出せず流用する(二重検出回避)
            events = mono_events_cache
        else:
            # field_mode時は分析でロード済みの波形を再利用する(二重ロード回避)
            if y_loaded is not None:
                y, sr = y_loaded, sr_loaded
            else:
                y, sr = load_audio(in_path)
            if field_mode:
                y = denoise(y, sr)
            events = detect_events(y, sr)

        if analysis is not None:
            events = select_events(events, analysis.snr_db)

        def _audio_fallback_bpm() -> float | None:
            """IOI格子の完全破綻時のみ呼ばれる音響ベース推定(#136・遅延評価)。

            失敗はNoneで既定値退避に委ね、フォールバック自体の例外で採譜を落とさない。
            """
            try:
                y_fb, sr_fb = load_audio(in_path)
                return estimate_audio_tempo(y_fb, sr_fb, BPM_MIN, BPM_MAX)
            except Exception:
                return None

        if events:
            est = estimate_grid_ex(  # 格子系(2分/3分)も同時推定(#39)・破綻時は音響へ(#136)
                events, fallback_bpm=_audio_fallback_bpm
            )
            grid_per_beat = est.grid_per_beat
            bpm = _apply_bpm_override(est.bpm, bpm_override, bpm_range)  # 任意上書き
            # 出所の正直表示(#136): 上書き・範囲補正で推定値と変わった場合はoverride
            bpm_source = est.source if bpm == est.bpm and bpm_override is None else "override"
            notes = quantize_events(
                events, bpm, mono=(resolved_engine == "mono"), grid_per_beat=grid_per_beat
            )
            # 記譜アンカー: フェードイン等でトリムが届かない残り無音が先頭休符に
            # ならないよう、最初の音符を0拍目に揃える(格子側のみ。実タイミング保持)
            notes, anchored_lead_beats = anchor_to_zero(notes)
        else:
            bpm = _apply_bpm_override(BPM_DEFAULT, bpm_override, bpm_range)
            bpm_source = "default" if bpm == BPM_DEFAULT and bpm_override is None else "override"
            grid_per_beat = GRID_PER_BEAT
            notes = []
            anchored_lead_beats = 0.0

        # 曲名メタデータの貫通(#42): 未指定なら入力ファイル名を使う。
        # in_path はトリム/補正後の一時ファイルを指すため、必ず元入力名(in_path_orig)を使う
        # (バグ修正: 一時ファイル名 earpipe_xxxx_trimmed が譜面タイトルに漏れていた)
        base_title = title or Path(in_path_orig).stem
        # ステム分離時はどの楽器の譜面か分かるようステム名を併記する
        effective_title = f"{base_title} ({stem_used})" if stem_used else base_title
        score = None if faithful_staff else to_score(
            notes, bpm, title=effective_title,
            beats_per_measure=beats_per_measure,
            time_signature=time_signature,
            key_tonic=key_tonic, key_mode=key_mode,
        )
        chords_on_staff_report = None
        if chords_on_staff:
            # ヴォーカル＆コード1枚もの(#151): 推定コードを五線上部へ合成。
            # --stem 併用時はボーカル単体からのコード推定が不成立のため、
            # 分離前フルミックスを追加採譜して和声を取り、拍軸を写像する。
            from earpipe.services.notate.chordchart import _resolve_beats
            from earpipe.services.notate.staff_chords import inject_chords, remap_spans

            if stem_used:
                full_res = transcribe_file(
                    in_path_orig, engine="poly",
                    field_mode=field_mode,
                    bpm_override=bpm_override, bpm_range=bpm_range,
                    beats_per_measure=beats_per_measure,
                    key_tonic=key_tonic, key_mode=key_mode,
                )
                staff_spans = remap_spans(
                    estimate_chords(full_res["notes"], full_res["bpm"]),
                    src=(full_res["bpm"], full_res["trimmed_leading_sec"],
                         full_res["anchored_lead_beats"]),
                    dst=(bpm, trimmed_sec, anchored_lead_beats),
                )
                chords_source = "full_mix"
            else:
                staff_spans = estimate_chords(notes, bpm)
                chords_source = "self"
            staff_beats = _resolve_beats(notes, beats_per_measure)  # 五線側と同じ拍子解決
            n_injected = inject_chords(score, staff_spans, staff_beats)
            chords_on_staff_report = {
                "source": chords_source,
                "n_injected": n_injected,
                "n_spans": sum(1 for c in staff_spans if c.name != "N.C."),
            }
        if out_musicxml:
            if faithful_staff:
                from earpipe.services.notate.faithful_staff import write_faithful_musicxml
                from earpipe.services.rhythm.meter import estimate_meter

                meter = int(time_signature.split("/")[0]) if time_signature else (
                    beats_per_measure or estimate_meter(notes)
                )
                write_faithful_musicxml(notes, out_musicxml, bpm=bpm,
                                       title=effective_title, beats_per_measure=meter)
            else:
                write_musicxml(score, out_musicxml)  # 旧表示用の簡略化モード
        if out_midi:
            # C3二重表現(Issue #38): MIDIエクスポートは grid(格子) / raw(実タイミング) を選択可能
            if timing == "raw":
                write_midi_raw(notes, out_midi, bpm=bpm)
            elif faithful_staff:
                from earpipe.services.notate.faithful_midi import write_faithful_grid_midi

                write_faithful_grid_midi(notes, out_midi, bpm=bpm)
            else:
                write_midi(score, out_midi)

        result = {
            "input": str(in_path_orig),
            "stem": stem_used,
            "trimmed_leading_sec": round(trimmed_sec, 3),
            "anchored_lead_beats": round(anchored_lead_beats, 3),
            "tuning_offset_cents": round(tuning_offset, 1),
            "engine": resolved_engine,
            "engine_requested": engine,
            "n_events": len(events),
            "n_notes": len(notes),
            "bpm": bpm,
            "bpm_source": bpm_source,  # #136: grid/audio/default/override の正直表示
            "grid_per_beat": grid_per_beat,
            # C2区間別テンポ系列(#56): 分析出力として先行提供。記譜は単一テンポ格子
            # (区間別格子での記譜は将来課題。tempo_map.py docstring参照)
            "tempo_map": [
                [round(s.start_sec, 3), s.bpm] for s in estimate_tempo_map(events)
            ],
            "timing": timing,
            "staff_mode": "faithful" if faithful_staff else "legacy_visual",
            "notes": notes,
        }
        if engine_choice is not None:
            result["engine_select"] = {
                "engine": engine_choice.engine,
                "polyphony": engine_choice.polyphony,
                "mono_coverage": engine_choice.mono_coverage,
                "poly_available": engine_choice.poly_available,
                "fell_back": engine_choice.fell_back,
                "reason": engine_choice.reason,
            }
        if adaptive_report is not None:
            result["adaptive"] = adaptive_report
        if analysis is not None:
            result["field_report"] = asdict(analysis.report)
        if chords_on_staff_report is not None:
            result["chords_on_staff"] = chords_on_staff_report
        if out_pdf:
            if not out_musicxml:
                raise ValueError("--pdf にはMusicXML出力(-o)が必要")
            result["engrave"] = write_pdf(out_musicxml, out_pdf)
        # Strict TAB never silently changes pitches to fit the instrument.
        # A GUI full-output request may explicitly allow only TAB to fail,
        # keeping the faithful MusicXML/PDF/MIDI and reporting the reason.
        for tab_key, tab_path, diagrams in (
            ("tab", out_tab, chord_diagrams), ("tab_plain", out_tab_plain, False),
        ):
            if not tab_path:
                continue
            try:
                result[tab_key] = write_tab_pdf(
                    notes, bpm, tab_path, title=title or Path(in_path_orig).stem,
                    chord_diagrams=diagrams, monophonic=tab_monophonic,
                    beats_per_measure=beats_per_measure,
                    grid_per_beat=grid_per_beat, strict_playability=True,
                )
            except UnplayableTabError as exc:
                if not tab_optional:
                    raise
                result[tab_key] = {
                    "playability": "no_solution_found",
                    "error": str(exc), "n_notes_placed": 0,
                }
        if out_chordchart:
            # コード譜専用ビュー(#123, 可読化改修 #150): 押さえ図legend＋小節グリッド。
            # 押さえ図は --no-chord-diagrams で省略可(ヴォーカル＆コード用途)。
            chords = estimate_chords(notes, bpm)
            cc_path = render_chordchart_pdf(
                notes, chords, bpm, out_chordchart,
                title=title or Path(in_path_orig).stem,
                diagrams=chord_diagrams,
                beats_per_measure=beats_per_measure,
            )
            # result は JSON 化されるため Path は str で格納する(他出力と同形)。
            result["chord_chart"] = {
                "path": str(cc_path),
                "n_chords": sum(1 for c in chords if c.name != "N.C."),
            }

        # 出力形式ディスパッチ(#109): FORMAT_REGISTRY 登録の非レガシー形式
        # (簡譜/リードシート/GP5/UST/ABC/LilyPond)を --format 経由で生成する。
        # 五線譜/MIDI/PDF/TAB は上の専用オプションが担うため対象外。
        if formats:
            ctx = DispatchContext(
                notes=notes,
                bpm=bpm,
                title=effective_title,
                musicxml_path=Path(out_musicxml) if out_musicxml else None,
                beats_per_measure=beats_per_measure,
                time_signature=time_signature,
                guitar_setup=guitar_setup,
            )
            outputs = []
            for key, fmt_out in formats:
                path, meta = dispatch_format(key, ctx, fmt_out)
                outputs.append(
                    {
                        "key": key,
                        "path": str(path),
                        "lossy": meta.lossy,
                        "lossy_note": meta.lossy_note,  # F-104: lossy を隠さない
                    }
                )
            result["formats"] = outputs

        # 解析テキスト出力ディスパッチ(#109 B-2a): 移動ド(F-100)/ローマ数字度数・
        # ナッシュビル(F-091)は登録簿の「形式」ではなく採譜結果の派生注釈。--analysis 経由。
        if analyses:
            actx = AnalysisContext(notes=notes, bpm=bpm)
            analysis_outputs = []
            for key, ana_out in analyses:
                path = dispatch_analysis(key, actx, ana_out)
                analysis_outputs.append({"key": key, "path": str(path)})
            result["analyses"] = analysis_outputs

        # 汎用エミッタ(#109 B-2): 孤立実装済み機能をオプトインで副次出力する。
        # 既定の五線譜/MIDI/PDF/TAB 出力は変えない(既存挙動不変)。
        if emits:
            ectx = EmitContext(
                notes=notes,
                bpm=bpm,
                title=effective_title,
                musicxml_path=Path(out_musicxml) if out_musicxml else None,
                audio_path=Path(in_path),
            )
            emit_outputs = []
            for key, emit_out, params in emits:
                ctx_with_params = replace(ectx, params=params)
                path = run_emit(key, ctx_with_params, emit_out)
                emit_outputs.append({"key": key, "path": str(path)})
            result["emits"] = emit_outputs

        return result
    finally:
        # 一時ファイル(トリム/補正wav・ステムdir)の後始末(#126)。エミッタが
        # audio_path 経由で参照するため、formats/analyses/emits の全ディスパッチが
        # 終わる関数脱出時まで生かす。try/finally なので途中エラーでもリークしない。
        if tuned_tmp is not None:
            tuned_tmp.unlink(missing_ok=True)
        if trim_tmp is not None:
            trim_tmp.unlink(missing_ok=True)
        if stem_tmp_dir is not None:
            shutil.rmtree(stem_tmp_dir, ignore_errors=True)


_ALLOWED_BEATS = ("2/4", "3/4", "4/4")


def _parse_beat(beat: str | None) -> str | None:
    """--beat の拍子文字列を検証して返す。対応: 2/4 3/4 4/4。

    6/8等の複合拍子は意図的に非対応(ポピュラーに少なく、小節長は3/4と同じ=3拍で
    代用できるため。システムをシンプルに保つ・MIE助言 2026-07-23)。
    """
    if not beat:
        return None
    b = beat.strip()
    if b not in _ALLOWED_BEATS:
        raise ValueError(f"--beat は {'/'.join(_ALLOWED_BEATS)} のいずれかで指定してください(指定: {beat!r})")
    return b


def _parse_bpm_range(rng: str | None) -> tuple[float, float] | None:
    """--bpm-range "60-80"(全角〜も可)を (60.0, 80.0) に変換。"""
    if not rng:
        return None
    parts = rng.replace("〜", "-").split("-")
    if len(parts) != 2:
        raise ValueError(f"--bpm-range は 60-80 の形式で指定してください(指定: {rng!r})")
    lo, hi = float(parts[0]), float(parts[1])
    if not math.isfinite(lo) or not math.isfinite(hi) or lo < 10 or hi > 1000 or hi <= lo:
        raise ValueError(f"--bpm-range の範囲が不正です: {rng!r}")
    return (lo, hi)


def _parse_format_specs(
    specs: list[str] | None, input_path: str
) -> list[tuple[str, str]] | None:
    """``["jianpu=out.txt", "abc"]`` を ``[(key, out_path), ...]`` に解決する。

    ``KEY=PATH`` 形式でパスを明示でき、省略時は登録簿の拡張子から既定パスを組む。
    """
    if not specs:
        return None
    parsed: list[tuple[str, str]] = []
    for spec in specs:
        key, sep, path = spec.partition("=")
        key = key.strip()
        out_path = path.strip() if sep else default_out_path(key, input_path)
        parsed.append((key, out_path))
    return parsed


def _parse_analysis_specs(
    specs: list[str] | None, input_path: str
) -> list[tuple[str, str]] | None:
    """``["movable_do=out.txt", "roman"]`` を ``[(key, out_path), ...]`` に解決する。

    ``KEY=PATH`` でパスを明示でき、省略時は '入力名.KEY.txt' を組む。
    """
    if not specs:
        return None
    parsed: list[tuple[str, str]] = []
    for spec in specs:
        key, sep, path = spec.partition("=")
        key = key.strip()
        out_path = path.strip() if sep else default_analysis_path(key, input_path)
        parsed.append((key, out_path))
    return parsed


def _parse_emit_specs(
    specs: list[str] | None, input_path: str
) -> list[tuple[str, str, dict]] | None:
    """``["simplify=out.xml#level=0.7", "validate"]`` を ``[(key, path, params), ...]`` に解決。

    文法: ``KEY[=PATH][#k=v,k=v]``。PATH 省略時は '入力名.KEY.拡張子'、
    ``#`` 以降はエミッタ固有パラメータ(カンマ区切りの k=v)。

    '#'をパラメータ区切りとみなすのは末尾が k=v(,k=v)* 文法に合致する場合のみ。
    GuitarSet の 'C#' 入り曲名のようにパス自体が '#' を含むケースを
    黙って切り詰めない(最後の'#'で判定するのでパス側の'#'は保持される)。
    """
    if not specs:
        return None
    param_grammar = re.compile(r"\s*[\w.-]+\s*=[^,#=]*(,\s*[\w.-]+\s*=[^,#=]*)*\s*")
    parsed: list[tuple[str, str, dict]] = []
    for spec in specs:
        head, sep_p, param_str = spec.rpartition("#")
        if not sep_p or not param_grammar.fullmatch(param_str):
            head, param_str = spec, ""
        params: dict[str, str] = {}
        if param_str:
            for kv in param_str.split(","):
                if not kv.strip():
                    continue
                pk, _, pv = kv.partition("=")
                params[pk.strip()] = pv.strip()
        key, sep, path = head.partition("=")
        key = key.strip()
        out_path = path.strip() if sep else default_emit_path(key, input_path)
        parsed.append((key, out_path, params))
    return parsed


def _add_guitar_setup_args(parser):
    parser.add_argument("--guitar-capo", type=int, default=0, help="TAB MusicXMLのカポ位置（既定0）")
    parser.add_argument("--guitar-tuning", default="40,45,50,55,59,64",
                        help="TAB MusicXMLのカポ前の開放6弦 MIDI 音高（低音→高音、カンマ区切り）")
    parser.add_argument("--guitar-max-fret", type=int, default=19,
                        help="TAB MusicXMLの物理フレット上限（既定19、最大24）")


def _guitar_setup_from_args(args) -> GuitarSetup:
    try:
        pitches = tuple(int(p.strip()) for p in args.guitar_tuning.split(","))
        return GuitarSetup(tuning=pitches, capo=args.guitar_capo, max_fret=args.guitar_max_fret)
    except (TypeError, ValueError) as exc:
        raise ValueError("不正なギター設定: カポ、6弦調弦、フレット上限を確認してください") from exc


def _validate_guitar_setup_outputs(setup, formats, other_guitar_output=False):
    if setup == DEFAULT_SETUP:
        return
    keys = {key for key, *_ in (formats or [])}
    if ("tabxml" not in keys or keys.intersection({"gp5", "gp5strict"})
            or other_guitar_output):
        raise ValueError("カポ・調弦指定は厳密TAB MusicXML専用です。GP5、TAB PDF、コード譜と同時には出力できません")


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description="earpipe — 採譜エンジン spike v0")
    sub = p.add_subparsers(dest="command", required=True)
    pt = sub.add_parser("transcribe", help="音声ファイルを五線譜MusicXMLに採譜")
    _add_guitar_setup_args(pt)
    pt.add_argument("input", help="入力音声(wav/mp3等)")
    pt.add_argument("-o", "--output", help="MusicXML出力先(既定: 入力名.musicxml)")
    pt.add_argument("--midi", help="MIDI出力先(任意)")
    pt.add_argument("--faithful-staff", action="store_true",
                    help="音高・開始拍・音価を変更しない実験的多声五線譜MusicXML")
    pt.add_argument("--pdf", help="五線譜PDF出力先(任意。ADR-004: Verovio)")
    pt.add_argument("--tab", help="ギターTAB譜PDF出力先(任意。6弦標準EADGBE・NF-045)")
    pt.add_argument("--tab-plain", dest="tab_plain", help="押さえ図なしTAB(コードネームのみ)の出力先(任意)")
    pt.add_argument("--tab-optional", action="store_true",
                    help="TABの運指解が見つからない場合は理由をJSONに記録し、他の楽譜を保持")
    pt.add_argument(
        "--chord-chart", dest="chord_chart",
        help="コード譜(押さえ図legend＋小節グリッド)PDF出力先(任意・#123/#150。"
             "--no-chord-diagrams で押さえ図なし)",
    )
    pt.add_argument(
        "--tab-mono", dest="tab_mono", action="store_true",
        help="TAB譜を各拍の主旋律1音に絞る(多声ステム抽出時に演奏可能な単音TABにする)",
    )
    # 「分かる人は指定してね」= BPM/拍子/キーの任意上書き(未指定は自動検出)
    pt.add_argument("--bpm", type=float, default=None, help="テンポを数値で指定(自動検出を上書き)")
    pt.add_argument(
        "--bpm-range", dest="bpm_range", default=None,
        help="テンポの範囲を指定 例:60-80(倍/半分の取り違えを範囲へ畳み込んで補正)",
    )
    pt.add_argument("--beat", default=None, help="拍子を指定 例:4/4 3/4 2/4(自動検出を上書き)")
    pt.add_argument("--key", dest="key_tonic", default=None, help="キーの主音を指定 例:C C# A(自動検出を上書き)")
    pt.add_argument(
        "--mode", dest="key_mode", default="major", choices=["major", "minor"],
        help="キーの旋法(既定major。--key と併用)",
    )
    pt.add_argument(
        "--chord-diagrams", dest="chord_diagrams", action="store_true", default=True,
        help="TABのコード帯に押さえ図を表示(既定ON)",
    )
    pt.add_argument(
        "--no-chord-diagrams", dest="chord_diagrams", action="store_false",
        help="コード帯はコードネームのみ(押さえ図なし)",
    )
    pt.add_argument("--title", help="譜面タイトル(既定: 入力ファイル名)")
    pt.add_argument(
        "--field-mode", action="store_true",
        help="フィールド録音モード(C8): SNR適応の選択的抽出+非音程成分の分類報告",
    )
    pt.add_argument(
        "--engine", choices=("auto", "mono", "poly"), default="auto",
        help="auto=音源のポリフォニー推定でmono/poly自動選択(既定・#64) / "
             "mono=pYIN単音 / poly=basic-pitch多声",
    )
    pt.add_argument(
        "--sensitivity", choices=("auto", "normal", "high"), default="auto",
        help="poly検出感度。auto=密度適応の自動選択(既定・#54) / high=弱音を拾う低閾値(#32)",
    )
    pt.add_argument(
        "--postfilter", action="store_true",
        help="幽霊除去の後処理(#31)を有効化(既定OFF: PD実測で平均逆効果のため。詳細はIssue #31)",
    )
    pt.add_argument(
        "--timing", choices=("grid", "raw"), default="grid",
        help="MIDIエクスポートのタイミング表現(C3二重表現)。grid=格子(既定・楽譜整合) / raw=実タイミング(評価・DAW向け)",
    )
    pt.add_argument(
        "--stem", choices=STEMS, default=None,
        help="ステム分離(F-003)して指定楽器だけを採譜(vocals/drums/bass/other・要Demucs)",
    )
    pt.add_argument(
        "--chords-on-staff", dest="chords_on_staff", action="store_true",
        help="推定コードネームを五線譜の上部へ合成(#151 ヴォーカル＆コード1枚もの。"
             "--stem 併用時はフルミックスを追加採譜して和声を取得)",
    )
    pt.add_argument(
        "--format", dest="formats", action="append", metavar="KEY[=PATH]", default=None,
        help="追加の出力形式(F-104 FORMAT_REGISTRY・複数指定可)。例: --format jianpu=out.txt。"
             "PATH省略時は '入力名.KEY.拡張子'。対応: jianpu/leadsheet/ust/abc/lilypond",
    )
    pt.add_argument(
        "--analysis", dest="analyses", action="append", metavar="KEY[=PATH]", default=None,
        help="解析テキスト出力(F-091/F-100・複数指定可)。例: --analysis movable_do。"
             "PATH省略時は '入力名.KEY.txt'。対応: movable_do/roman/nashville",
    )
    pt.add_argument(
        "--emit", dest="emits", action="append", metavar="KEY[=PATH][#k=v]", default=None,
        help="孤立実装済み機能のオプトイン副次出力(#109 B-2・複数指定可)。"
             "例: --emit validate / --emit simplify#level=0.7。既定の記譜出力は不変。"
             f"対応: {'/'.join(emitter_keys())}",
    )

    # 楽器毎に分けて譜面化(F-003): 1回の分離で旋律ステム各々を別々の譜面にする
    ps = sub.add_parser("separate-transcribe", help="ステム分離して楽器毎に別々の譜面を生成")
    ps.add_argument("input", help="入力音声(wav/mp3等)")
    ps.add_argument("--out-dir", required=True, help="ステム別の譜面出力先ディレクトリ")
    ps.add_argument("--title", help="譜面タイトル(既定: 入力ファイル名+ステム名)")
    ps.add_argument(
        "--include-drums", action="store_true",
        help="drums(非音程)も採譜対象に含める(既定: 旋律ステムのみ)",
    )

    # ステム分離のみ(採譜なし): UIが抽出楽器を提示→選んだ楽器だけ後段で採譜する用途
    psep = sub.add_parser("separate", help="ステム分離のみ実行し各stemのwavパスをJSONで返す(採譜なし)")
    psep.add_argument("input", help="入力音声(wav/mp3等)")
    psep.add_argument("--out-dir", required=True, help="ステムwavの出力先ディレクトリ(呼び出し側が管理)")
    psep.add_argument(
        "--model", default="htdemucs_6s",
        help="Demucsモデル(既定htdemucs_6s=guitar/pianoも分離。htdemucsは4-stem)",
    )

    # 長尺音源の分割(F-004): 無音優先で max-sec を超えないチャンクへ
    pc = sub.add_parser("chunk", help="長尺音源を無音優先で複数wavに分割(F-004)")
    pc.add_argument("input", help="入力音声(wav/mp3等)")
    pc.add_argument("--out-dir", required=True, help="チャンクwavの出力先ディレクトリ")
    pc.add_argument("--max-sec", type=float, default=600.0, help="1チャンクの最大秒(既定600)")

    # 譜面差分(2つの採譜結果の意味論的差分): A/B の音源を採譜して音符列を比較
    pd = sub.add_parser("diff", help="2音源を採譜して音符列の意味論的差分を出力")
    pd.add_argument("a", help="基準側の音源(例: 正解/旧版)")
    pd.add_argument("b", help="比較側の音源(例: 採譜結果/新版)")
    pd.add_argument("-o", "--out", help="差分JSONの出力先(既定: 標準出力)")
    pd.add_argument("--engine", choices=("auto", "mono", "poly"), default="auto", help="採譜エンジン")

    # AIの耳による比較評価(外部ツール ai-ears/ears.py compare を起動)
    pcmp = sub.add_parser("compare", help="AIの耳(ai-ears)で原音とtranscriptionを比較評価")
    pcmp.add_argument("original", help="原音(参照)")
    pcmp.add_argument("transcription", help="採譜結果(MusicXML/MIDI等)")
    pcmp.add_argument("--report", help="評価レポートの出力先(任意)")

    # 権利ガイダンス表示(F-073): 採譜物の配布/販売前の著作権注意を教育的に示す
    sub.add_parser("rights", help="採譜物の権利ガイダンス(配布/販売前の著作権注意)を表示")

    # マイク/ライン録音入力(F-005): 録音してwav保存、任意でそのまま採譜(要 sounddevice)
    pr = sub.add_parser("record", help="マイク/ラインから録音してwav保存(任意で採譜・要sounddevice)")
    pr.add_argument("--out", required=True, help="録音wavの出力先")
    pr.add_argument("--seconds", type=float, default=10.0, help="録音秒数(既定10)")
    pr.add_argument("--samplerate", type=int, default=44100, help="サンプルレート(既定44100)")
    pr.add_argument("--transcribe", action="store_true", help="録音後そのまま採譜する")

    # render: 採譜済みMusicXMLから追加形式/解析を生成(再採譜なし・#116)。
    prr = sub.add_parser(
        "render",
        help="採譜済みMusicXMLから追加形式/解析を生成(再採譜なし・#116)",
    )
    _add_guitar_setup_args(prr)
    prr.add_argument("--from-musicxml", dest="from_musicxml", required=True,
                     help="入力MusicXML(採譜済み中間物)")
    prr.add_argument("--faithful-midi", help="忠実五線譜MusicXMLから格子MIDIを生成（同音重複保持）")
    prr.add_argument("--format", dest="formats", action="append", metavar="KEY[=PATH]",
                     default=None, help="追加の出力形式(jianpu/leadsheet/ust/abc/lilypond/gp5)")
    prr.add_argument("--analysis", dest="analyses", action="append", metavar="KEY[=PATH]",
                     default=None, help="解析テキスト(movable_do/roman/nashville)")
    prr.add_argument("--emit", dest="emits", action="append", metavar="KEY[=PATH][#k=v]",
                     default=None, help="汎用エミッタ(音声不要のもの)")
    prr.add_argument("--bpm", type=float, default=None, help="テンポ上書き(既定はMusicXMLの値)")
    prr.add_argument("--title", default=None, help="タイトル(任意)")

    args = p.parse_args(argv)

    if args.command == "separate":
        return _run_separate(args)
    if args.command == "separate-transcribe":
        return _run_separate_transcribe(args)
    if args.command == "chunk":
        return _run_chunk(args)
    if args.command == "diff":
        return _run_diff(args)
    if args.command == "compare":
        return _run_compare(args)
    if args.command == "rights":
        print(rights_notice())
        return 0
    if args.command == "record":
        return _run_record(args)
    if args.command == "render":
        return _run_render(args)

    out = args.output or str(Path(args.input).with_suffix(".musicxml"))
    formats = _parse_format_specs(args.formats, args.input)
    analyses = _parse_analysis_specs(args.analyses, args.input)
    emits = _parse_emit_specs(args.emits, args.input)
    # 任意上書きのパース: --beat "4/4"/"6/8"→拍子文字列、--bpm-range "60-80"→(60,80)
    time_signature = _parse_beat(args.beat)
    bpm_range = _parse_bpm_range(args.bpm_range)
    result = transcribe_file(
        args.input,
        out_musicxml=out,
        out_midi=args.midi,
        out_pdf=args.pdf,
        out_tab=args.tab,
        out_tab_plain=args.tab_plain,
        out_chordchart=args.chord_chart,
        chord_diagrams=args.chord_diagrams,
        tab_monophonic=args.tab_mono,
        tab_optional=args.tab_optional,
        faithful_staff=args.faithful_staff,
        guitar_setup=_guitar_setup_from_args(args),
        bpm_override=args.bpm,
        bpm_range=bpm_range,
        time_signature=time_signature,
        key_tonic=args.key_tonic,
        key_mode=args.key_mode,
        engine=args.engine,
        sensitivity=args.sensitivity,
        postfilter=args.postfilter,
        field_mode=args.field_mode,
        timing=args.timing,
        title=args.title,
        stem=args.stem,
        chords_on_staff=args.chords_on_staff,
        formats=formats,
        analyses=analyses,
        emits=emits,
    )
    summary = {k: v for k, v in result.items() if k != "notes"}
    summary["output"] = out
    summary["rights"] = rights_summary()  # F-073: 権利注意を成果物に添える
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return 0


def _run_render(args) -> int:
    """採譜済みMusicXMLから追加形式/解析/エミッタを生成する(再採譜なし・#116)。

    Demucs 分離 + basic-pitch 多声検出をやり直さず、MusicXML を notes/bpm に
    復元して dispatch_format/dispatch_analysis/emit を回す。GUI の「詳細
    エクスポート」が採譜済み中間物を再利用して各形式を高速生成するための入口。
    """
    from earpipe.services.notate.musicxml_read import notes_from_musicxml

    guitar_setup = _guitar_setup_from_args(args)
    formats = _parse_format_specs(args.formats, args.from_musicxml)
    _validate_guitar_setup_outputs(guitar_setup, formats)
    notes, bpm = notes_from_musicxml(args.from_musicxml)
    if args.bpm is not None:
        bpm = _apply_bpm_override(bpm, args.bpm, None)
    base = args.from_musicxml
    analyses = _parse_analysis_specs(args.analyses, base)
    emits = _parse_emit_specs(args.emits, base)
    title = args.title or Path(args.from_musicxml).stem

    result: dict = {"source_musicxml": str(args.from_musicxml), "bpm": bpm}
    if args.faithful_midi:
        import xml.etree.ElementTree as ET
        from earpipe.services.notate.faithful_staff import is_faithful_staff
        from earpipe.services.notate.faithful_midi import write_faithful_grid_midi

        if not is_faithful_staff(ET.parse(args.from_musicxml).getroot()):
            raise ValueError("Faithful MIDI requires faithful staff MusicXML; legacy staff may alter events")
        result["faithful_midi"] = str(write_faithful_grid_midi(notes, args.faithful_midi, bpm=bpm))
    if formats:
        ctx = DispatchContext(
            notes=notes, bpm=bpm, title=title,
            musicxml_path=Path(args.from_musicxml),
            guitar_setup=guitar_setup,
        )
        result["formats"] = [
            {"key": key, "path": str(dispatch_format(key, ctx, out)[0])}
            for key, out in formats
        ]
    if analyses:
        actx = AnalysisContext(notes=notes, bpm=bpm)
        result["analyses"] = [
            {"key": key, "path": str(dispatch_analysis(key, actx, out))}
            for key, out in analyses
        ]
    if emits:
        ectx = EmitContext(notes=notes, bpm=bpm, title=title,
                           musicxml_path=Path(args.from_musicxml))
        result["emits"] = [
            {"key": key, "path": str(run_emit(key, replace(ectx, params=params), out))}
            for key, out, params in emits
        ]
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


def _run_separate(args) -> int:
    """ステム分離のみ実行(F-003)。各ステムwavを out-dir に残し、パスをJSONで返す。

    採譜は行わない。UI が抽出楽器を提示し、ユーザーが選んだ楽器だけを後段で
    (このwavを stem=None で採譜して)譜面化するための軽量エントリ。out-dir の
    削除は呼び出し側(アプリ)が担う。
    """
    out_dir = Path(args.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    sep = separate_stems(args.input, out_dir, model=args.model)
    print(json.dumps(
        {
            "input": args.input,
            "model": sep.model,
            "stems": {name: str(path) for name, path in sep.stems.items()},
        },
        ensure_ascii=False, indent=2,
    ))
    return 0


def _run_separate_transcribe(args) -> int:
    """楽器毎に分けて譜面化(F-003): 分離は1回だけ行い、各旋律ステムを別譜面に採譜。"""
    out_dir = Path(args.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    base = args.title or Path(args.input).stem

    stem_dir = Path(tempfile.mkdtemp(prefix="earpipe_sep_"))
    try:
        sep = separate_stems(args.input, stem_dir)
        targets = STEMS if args.include_drums else MELODIC_STEMS
        per_stem = []
        for name in targets:
            if name not in sep.stems:
                continue
            out_xml = out_dir / f"{base}_{name}.musicxml"
            out_pdf = out_dir / f"{base}_{name}.pdf"
            # 分離済みwavを直接採譜する(stem=Noneで二重分離を避ける)。
            # drumsは非音程なので音程の正しさは保証されない(正直な注記)。
            r = transcribe_file(
                sep.stems[name], out_musicxml=out_xml, out_pdf=out_pdf,
                title=f"{base} ({name})",
            )
            per_stem.append(
                {"stem": name, "n_notes": r["n_notes"],
                 "engine": r["engine"], "output": str(out_xml)}
            )
    finally:
        shutil.rmtree(stem_dir, ignore_errors=True)

    print(json.dumps({"input": args.input, "out_dir": str(out_dir),
                      "model": sep.model, "stems": per_stem},
                     ensure_ascii=False, indent=2))
    return 0


def _run_chunk(args) -> int:
    """長尺音源分割(F-004): 無音優先で max-sec を超えないチャンク wav を書き出す。"""
    import soundfile as sf

    if not math.isfinite(args.max_sec) or not 0.1 <= args.max_sec <= 86400:
        raise ValueError("--max-sec は0.1〜86400秒の有限値で指定してください")
    y, sr = load_audio(args.input)
    chunks = split_into_chunks(y, sr, max_sec=args.max_sec)
    out_dir = Path(args.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    written = []
    for ch in chunks:
        path = out_dir / f"chunk_{ch.index:03d}.wav"
        sf.write(str(path), ch.samples, int(sr))
        written.append({"index": ch.index, "path": str(path),
                        "start_sec": round(ch.start_sec, 3), "end_sec": round(ch.end_sec, 3)})
    print(json.dumps({"input": args.input, "out_dir": str(out_dir),
                      "n_chunks": len(written), "chunks": written},
                     ensure_ascii=False, indent=2))
    return 0


def _run_diff(args) -> int:
    """譜面差分: A/B 両音源を採譜し、音符列の意味論的差分(diff_notes)を出力する。"""
    ra = transcribe_file(args.a, engine=args.engine)
    rb = transcribe_file(args.b, engine=args.engine)
    diffs = diff_notes(ra["notes"], rb["notes"])
    payload = {"a": args.a, "b": args.b, "diff_count": len(diffs), "diffs": diffs}
    text = json.dumps(payload, ensure_ascii=False, indent=2)
    if args.out:
        Path(args.out).write_text(text + "\n", encoding="utf-8")
    else:
        print(text)
    return 0


def _run_compare(args) -> int:
    """AIの耳(外部 ai-ears)で比較評価を実行し、その出力と終了コードを中継する。"""
    proc = run_compare(args.original, args.transcription, args.report)
    if proc.stdout:
        print(proc.stdout, end="")
    if proc.stderr:
        print(proc.stderr, end="", file=sys.stderr)
    return proc.returncode


def _record_audio(seconds: float, samplerate: int):
    """マイク/ラインから seconds 秒を録音し mono 波形(np.ndarray)を返す(F-005)。

    sounddevice は任意依存(ハードウェア必須でCI不可)。未導入時は導入方法を示して
    RuntimeError を送出する(黙って失敗しない)。
    """
    if not math.isfinite(float(seconds)) or not 0.1 <= float(seconds) <= 86400:
        raise RuntimeError("録音秒数は0.1〜86400秒の有限値で指定してください")
    if not 8000 <= int(samplerate) <= 384000:
        raise RuntimeError("サンプルレートは8000〜384000Hzで指定してください")
    try:
        import sounddevice as sd
    except ImportError as e:  # 任意依存
        raise RuntimeError(
            "マイク録音には sounddevice が必要です: `pip install sounddevice`"
            "(PortAudio が要る場合あり)。録音済みファイルなら `transcribe` を使ってください。"
        ) from e
    frames = int(float(seconds) * int(samplerate))
    audio = sd.rec(frames, samplerate=int(samplerate), channels=1, dtype="float32")
    sd.wait()
    return audio.reshape(-1)


def _run_record(args) -> int:
    """マイク/ライン録音入力(F-005): 録音してwav保存、任意でそのまま採譜する。"""
    import soundfile as sf

    try:
        audio = _record_audio(args.seconds, args.samplerate)
    except RuntimeError as e:
        print(str(e), file=sys.stderr)
        return 2
    sf.write(args.out, audio, int(args.samplerate))
    result = {"out": args.out, "seconds": args.seconds, "samplerate": args.samplerate}
    if args.transcribe:
        out_xml = str(Path(args.out).with_suffix(".musicxml"))
        r = transcribe_file(args.out, out_musicxml=out_xml)
        result["transcribed"] = {"n_notes": r["n_notes"], "output": out_xml}
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
