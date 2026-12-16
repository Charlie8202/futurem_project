"""F-25FR 분석 재사용 파이프라인 오케스트레이터.

원본(Excel/CSV)이 갱신되면 이 한 줄만 실행하면 된다:

    python run_pipeline.py --config analysis_pipeline/config.json

동작:
  0. 원본 해시 확인 (변경 시 중단, --allow-source-change 로만 진행)
  1. Group 2 성형 특성 집계 + 독립 재현 검증
  2. Group 1 혼련 특성 집계 + 독립 재현 검증
  3. 검토용 Excel 생성
  4. 실행 이력(manifest) 기록, outputs/current.txt 갱신

스키마가 바뀌면 각 단계가 "어느 헤더를 못 찾았는지" 정확히 알려주고 중단한다.
→ analysis_pipeline/schemas/<name>.json 의 해당 항목만 고치면 된다.
"""
from __future__ import annotations

import argparse
import os
import subprocess
import sys
from collections import Counter
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from analysis_pipeline.core import config as core_config
from analysis_pipeline.core import hashing
from analysis_pipeline.core import manifest as core_manifest
from analysis_pipeline.core import snapshot as core_snapshot

PIPELINE = Path(__file__).resolve().parent / "analysis_pipeline"
PY = sys.executable
NODE = PIPELINE / "node_modules" / ".bin" / "node"  # 존재 시 사용


def run(cmd: list[str], label: str) -> subprocess.CompletedProcess:
    print(f"\n=== {label} ===")
    print("  $", " ".join(str(c) for c in cmd))
    result = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8")
    if result.stdout:
        print(result.stdout.rstrip())
    if result.returncode != 0:
        print(result.stderr.rstrip(), file=sys.stderr)
    return result


# 짧은 검증(C3 매일 갱신 화 ~ 금 — 2026-12-15 사용자 승인 · LOG 86): 원본을 다시 읽어 산출을 재현하는 독립 검증
# 12개를 건너뛴다. 남기는 것 = 원본 확인(db-source-check) · 각 단계 산출 · 제품검사 내장 검증 · 3σ 검증(spc-alarm-verify —
# 경보 메일의 근거라 매일 · 사용자 결정 12-15) · 모델 학습. 월요일은 전체 검증.
QUICK_SKIP = {"group2-verify", "group1-verify", "weather-verify", "knead-psd-verify", "material-cfmg-verify",
              "material-usage-verify", "dry-furnace-verify", "dataset-verify", "knead-wait-verify", "shot-fill-verify",
              "shot-db-verify", "model-verify"}
_QUICK = False


def _qrun(name: str, cmd: list[str], label: str) -> subprocess.CompletedProcess:
    if _QUICK and name in QUICK_SKIP:
        print(f"\n=== {label} — 짧은 검증: 건너뜀 ===")
        return subprocess.CompletedProcess(cmd, 0, stdout="짧은 검증 — 건너뜀(월요일 전체 검증)", stderr="")
    return run(cmd, label)


def _qstatus(name: str, r: subprocess.CompletedProcess) -> str:
    if _QUICK and name in QUICK_SKIP:
        return "SKIP"
    return "PASS" if r.returncode == 0 else "FAIL"


def node_exe() -> str:
    if os.environ.get("FUTUREM_NODE"):   # 꾸러미 = <프로젝트>\runtime\node\node.exe
        return os.environ["FUTUREM_NODE"]
    for candidate in (
        PIPELINE / "node_modules" / ".bin" / "node",
        Path.home() / ".cache/codex-runtimes/codex-primary-runtime/dependencies/node/bin/node.exe",
    ):
        if Path(candidate).exists():
            return str(candidate)
    return "node"


def main():
    parser = argparse.ArgumentParser(description="F-25FR 재사용 파이프라인")
    parser.add_argument("--config", default="analysis_pipeline/config.json")
    parser.add_argument("--allow-source-change", action="store_true",
                        help="원본 해시가 기준선과 달라도 진행 (갱신을 확인한 경우)")
    parser.add_argument("--skip-export", action="store_true", help="Excel 생성 생략")
    parser.add_argument("--skip-models", action="store_true", help="예측 모델 학습 생략")
    parser.add_argument("--run-dir", help="출력 폴더 지정 (기본: outputs/run_<timestamp>)")
    parser.add_argument("--quick-verify", action="store_true",
                        help="짧은 검증 — 독립 재현 검증 12개 건너뜀(C3 화 ~ 금). 3σ 검증 · 원본 확인은 그대로")
    parser.add_argument("--no-current", action="store_true",
                        help="끝나도 outputs/current.txt 를 바꾸지 않는다(시험 · 대조 run — 대시보드는 이전 run 을 계속 본다)")
    parser.add_argument("--resume-group2-verify", action="store_true",
                        help="(2026-12-07 사용자 승인 (다)) --run-dir 의 실패한 run 을 「Group 2 독립 재현 검증」부터 잇는다 — "
                             "스냅숏 · 원본 해시 · G2 집계는 그 run 에서 이미 PASS 한 것을 그대로 쓴다(outputs/_source_snapshot 이 그 run 것이어야 함)")
    args = parser.parse_args()
    if args.resume_group2_verify and not args.run_dir:
        parser.error("--resume-group2-verify 는 --run-dir 와 함께 쓴다")

    cfg = core_config.load_config(args.config)
    project = Path(cfg["project_dir"])
    output_root = project / cfg["output_root"]
    ts = datetime.now().strftime("%Y%m%d_%H%M%S")
    run_dir = Path(args.run_dir) if args.run_dir else output_root / f"run_{ts}"
    (run_dir / "group1").mkdir(parents=True, exist_ok=True)
    (run_dir / "group2").mkdir(parents=True, exist_ok=True)
    (run_dir / "weather").mkdir(parents=True, exist_ok=True)

    man = core_manifest.RunManifest(run_dir, cfg)
    global _QUICK
    _QUICK = bool(args.quick_verify)
    man.data["verify_mode"] = "짧은 검증(독립 재현 12개 건너뜀)" if _QUICK else "전체 검증"

    if args.resume_group2_verify:
        # 이어 받기 — 이전 시도의 manifest 에서 G2 집계까지 PASS 한 단계와 기록을 그대로 옮긴다(재계산하지 않음)
        import json as _json
        prev = _json.loads((run_dir / "manifest.json").read_text(encoding="utf-8"))
        keep_until = "group2-aggregate"
        for st in prev.get("steps", []):
            if st.get("status") not in ("PASS", "OK", "SKIP"):
                raise SystemExit(f"이어 받기 불가: 이전 단계 {st.get('name')} 이 {st.get('status')}")
            man.data["steps"].append(st)
            if st.get("name") == keep_until:
                break
        else:
            raise SystemExit("이어 받기 불가: 이전 run 에 group2-aggregate PASS 가 없다")
        for k, v in prev.items():
            if k not in ("steps", "run_at") and k not in man.data:
                man.data[k] = v
            elif k in ("sources", "qm_product_inspection", "g4_all_dedup", "psd_all_dedup", "mu_all_dedup", "knead_from_usage",
                       "drm_extract_cell_hashes"):
                man.data[k] = v
        man.data["resumed"] = {"from_step": "group2-verify", "at": datetime.now().isoformat(timespec="seconds"),
                               "previous_run_at": prev.get("run_at"), "사유": "Group 2 독립 검증 수정(사용자 결정 (가)+(다))"}
        snap_root = project / "outputs" / core_snapshot.SNAPSHOT_DIRNAME
        os.environ["FUTUREM_SOURCE_ROOT"] = str(snap_root)
        g2_json = run_dir / "group2" / "group2_lot_features.json"
        g1_json = run_dir / "group1" / "group1_lot_features.json"
        if not g2_json.exists():
            raise SystemExit("이어 받기 불가: G2 집계 결과가 없다")
        print(f"=== 이어 받기: {run_dir.name} 의 Group 2 독립 재현 검증부터 (스냅숏 {snap_root}) ===")
    else:
        # 0-0. 품질관리 DB → 검사 All 양식 (S3, 2026-12-07 사용자 승인) -------------------------------------
        # config.qm_product_inspection 이 있으면: data/quality.db 를 run 폴더로 복사(조건 ④ — 수집과 안 겹치게) → 원본 응답을
        # 조회 기록과 대조(조건 ③ — 이미 받은 원본이 바뀌거나 없으면 멈춤, 늘어난 것은 기록만) → All 양식(53열 + 추가 3칸)을
        # outputs/_drm_extract/ 에 추출본으로 쓴다(All 읽기 · 독립 검증이 이것을 읽는다). 실행용 G4 양식 사본은 스냅숏 뒤에 쓴다.
        qcfg = cfg.get("qm_product_inspection")
        if "group4" in (cfg.get("db_sources") or {}):
            # C1(2026-12-10 사용자 승인 (나)): G4 도 ② — db_sources.group4 로 DB 에서 바로 읽는다(중간 All 양식 · xlsx 없음).
            # 원본 응답 대조는 아래 db-source-check 가 맡는다(db_raw_dirs 의 quality.db).
            qcfg = None
        qm_rows = None
        if qcfg:
            import shutil as _sh
            from analysis_pipeline.core import qm_g4 as core_qm_g4
            db_src = project / qcfg["db"]
            db_copy = run_dir / "qm" / db_src.name
            db_copy.parent.mkdir(parents=True, exist_ok=True)
            _sh.copy2(db_src, db_copy)
            try:
                dig = core_qm_g4.raw_digest(project / qcfg["raw_dir"], db_copy)
                info = core_qm_g4.write_extract(db_copy, project / "outputs" / "_drm_extract")
                qm_rows, _ = core_qm_g4.build_rows(db_copy)
            except Exception as exc:  # noqa: BLE001 — 원본 손상 · 서버 열 바뀜 → 멈춤
                man.step("qm-product-inspection", "FAIL", str(exc)[:500])
                man.save()
                print(f"\n중단: 품질관리 제품검사 DB 확인 실패 — {exc}")
                raise SystemExit(2)
            man.data["qm_product_inspection"] = {**{k: v for k, v in info.items() if k != "file"}, **dig, "db_copy": str(db_copy)}
            print("=== 품질관리 제품검사 DB → All 양식 ===")
            print("  " + " · ".join(f"{k} {v}" for k, v in info.items() if k not in ("file", "sha256")))
            print(f"  원본 응답 {dig['원본_응답_수']:,}개 조회 기록과 같음")
            man.step("qm-product-inspection", "PASS", f"넣음 {info['넣음']:,} · 원본 응답 {dig['원본_응답_수']:,}")

        # 0-0b. 직접 조회 DB 원본 (B2, 2026-12-08 사용자 승인) ----------------------------------------------
        # config.db_sources 의 원본은 엑셀 대신 수집 DB(data/qm_*.db)를 읽는다(core/db_source). DB 를 run 폴더(qm/)로 복사해
        # 수집과 겹치지 않게 하고(FUTUREM_DB_ROOT), 원본 응답(raw/qm/<화면>/*.xml.gz)을 조회 기록 해시와 대조한다 —
        # 원본 확인 규칙(사용자 승인 12-08): SOURCE_HASHES(엑셀 파일 해시) 대신 수집 원본 응답 해시. 바뀌거나 없으면 멈춘다.
        dbs = cfg.get("db_sources") or {}
        if dbs:
            import shutil as _sh2
            from analysis_pipeline.core import qm_g4 as core_qm_g4b
            db_dir = run_dir / "qm"
            db_dir.mkdir(parents=True, exist_ok=True)
            raw_dirs = cfg.get("db_raw_dirs") or {}
            digests = {}
            for key, rel_db in sorted(dbs.items()):
                src_db = project / rel_db
                if src_db.name in digests:
                    continue
                _sh2.copy2(src_db, db_dir / src_db.name)
                try:
                    digests[src_db.name] = core_qm_g4b.raw_digest(project / raw_dirs[src_db.name], db_dir / src_db.name)
                except Exception as exc:  # noqa: BLE001 — 원본 응답 손상 · 없음 → 멈춤
                    man.step("db-source-check", "FAIL", f"{src_db.name}: {str(exc)[:400]}")
                    man.save()
                    print(f"\n중단: 직접 조회 DB 원본 확인 실패 — {src_db.name}: {exc}")
                    raise SystemExit(2)
            os.environ["FUTUREM_DB_ROOT"] = str(db_dir)
            man.data["db_sources"] = {"원본키": dbs, "복사": str(db_dir), "원본응답": digests}
            print("=== 직접 조회 DB 원본 ===")
            for name, dg in digests.items():
                print(f"  {name}: 원본 응답 {dg['원본_응답_수']:,}개 조회 기록과 같음")
            if cfg.get("mix_binder"):      # 배합 → 바인더 표의 원천(품질관리 재질별배합이력, 2026-12-09 사용자 결정)
                from analysis_pipeline.core import mix_binder as core_mixb
                try:
                    digests["mix_history"] = core_mixb.check_raw(project / cfg["mix_binder"]["raw_dir"])
                except Exception as exc:  # noqa: BLE001
                    man.step("db-source-check", "FAIL", f"mix_history: {str(exc)[:400]}")
                    man.save()
                    print(f"\\n중단: 배합이력 원본 응답 확인 실패 — {exc}")
                    raise SystemExit(2)
                print(f"  mix_history: 원본 응답 {digests['mix_history']['원본_응답_수']:,}개 조회 기록과 같음")
                man.data["db_sources"]["원본응답"] = digests
            man.step("db-source-check", "PASS", " · ".join(f"{n} {d['원본_응답_수']:,}" for n, d in digests.items()))

        # 0-a. 원본 스냅숏 -------------------------------------------------------
        # 작업 폴더 원본은 사내 DRM 이 수시로 다시 감싼다. git 커밋본은 평문이고 기준선과
        # 바이트가 같으므로 커밋본을 outputs/_source_snapshot/ 에 풀어 그것을 읽는다.
        # 하위 단계는 환경변수를 물려받아 core.config.source_files() 가 스냅숏을 본다.
        source_keys = ("group1", "group2", "group3", "group4", "weather",
                       "knead_psd", "material_cfmg", "material_inbound", "material_usage", "dry_furnace", "binder_type",
                       # 분석에는 쓰지 않고 해시 확인 · 회귀 대조에만 두는 기준 원본(2026-11-25 — G3 를 All 로 바꾼 뒤의 커밋본)
                       "reference")
        work_files = []
        for key in source_keys:
            if key in cfg["sources"] and not (qcfg and key == "group4") and key not in dbs:
                work_files.extend(core_config.source_files(cfg, key))
        rel = sorted({p.relative_to(project).as_posix() for p in work_files})
        snap_root, origin = core_snapshot.build_snapshot(project, rel)
        os.environ["FUTUREM_SOURCE_ROOT"] = str(snap_root)
        if qcfg:
            # 실행용 사본 = 기존 G4 양식(1행 = 1시료) — 검사 All 추출본이 스냅숏에서 바뀌는 것과 같은 변환(core/g4_all.to_legacy_rows)
            from analysis_pipeline.core import drm_extract as core_dx0, g4_all as core_g4q
            legacy, tcount = core_g4q.to_legacy_rows(qm_rows)
            core_dx0.write_xlsx(legacy, snap_root / core_qm_g4.OUT_NAME)
            origin[core_qm_g4.OUT_NAME] = "품질관리 DB(S3) · 양식변환"
            core_snapshot.transform_counts[core_qm_g4.OUT_NAME] = dict(tcount)
        # 후공정 검사: 커밋본(2026-08 이전 기준 원본)에 있는 시료는 All 사본에서 뺀다(2026-11-25 사용자 결정)
        g4_files = core_config.source_files(cfg, "group4") if "group4" in cfg["sources"] else []
        g4_all_files = [p for p in g4_files if "_All_" in p.name]
        g2_files = core_config.source_files(cfg, "group2") if "group2" in cfg["sources"] else []
        g2_all_files = [p for p in g2_files if "_All_" in p.name]
        if g2_all_files and "group2" not in dbs:
            from analysis_pipeline.core import g2_all as core_g2_all
            dedup2 = core_g2_all.drop_committed(g2_all_files, [p for p in g2_files if "_All_" not in p.name])
            tot2 = [sum(v[i] for v in dedup2.values()) for i in range(3)]
            fill = Counter()
            for k, v in core_snapshot.transform_counts.items():
                if "_All_" in k and k.startswith("2_"):
                    fill.update(v)
            print(f"  성형 All: 타 {tot2[0]:,} 중 커밋본과 겹침 {tot2[1]:,} 뺌 → {tot2[2]:,} 더함 · "
                  f"MES 충진비율 = 계산 충진비율 일치 {fill['MES충진비율_일치']:,} · 불일치 {fill['MES충진비율_불일치']:,} · "
                  f"비교불가(성형치수 0 이하) {fill['성형치수0이하_비교불가']:,}")
            man.data["g2_all_dedup"] = {"타": tot2[0], "커밋본과_겹쳐_뺌": tot2[1], "더함": tot2[2],
                                        "MES충진비율_검증": dict(fill)}
            if fill["MES충진비율_불일치"]:
                man.step("g2-fill-ratio-check", "FAIL", f"MES 충진비율 불일치 {fill['MES충진비율_불일치']}")
                man.save()
                raise SystemExit(2)
            man.step("g2-fill-ratio-check", "PASS",
                     f"MES 「충진깊이/성형치수」 = 충진깊이÷성형치수 {fill['MES충진비율_일치']:,}타 일치 · 비교불가 {fill['성형치수0이하_비교불가']:,}")
        if "group2" in dbs:
            man.step("g2-fill-ratio-check", "SKIP", "G2 원본 = 직접 조회 DB(B2) — 엑셀 All 의 「충진깊이/성형치수」 열 검증 대상 없음(서버 MOD_MDL_PRES 는 넣지 않음)")
        # 혼련 사용자재 1c All: 커밋본(G1 · 1c M-25FR 2308-2608)과 겹치는 배치를 뺀다(2026-12-01 — 2026-01~08 All 반영, 값 차이 0).
        # 이 사본이 사용자재 집계와 아래 혼련 조건(G1) 사본 둘 다의 원천이라 여기서 한 번만 뺀다.
        mu_files = core_config.source_files(cfg, "material_usage") if "material_usage" in cfg["sources"] else []
        mu_all = [p for p in mu_files if "_All_" in p.name]
        if mu_all and "material_usage" not in dbs:
            from analysis_pipeline.core import knead_from_usage as core_kfu0
            import openpyxl
            base = [p for p in mu_files if "_All_" not in p.name]
            g1_base = [p for p in (core_config.source_files(cfg, "group1") if "group1" in cfg["sources"] else [])
                       if "_derived" not in str(p)]
            keys = core_kfu0.committed_batch_keys(base + g1_base)
            dropped = kept = 0
            for src in mu_all:
                wb = openpyxl.load_workbook(src, read_only=True, data_only=True)
                rows = [list(r) for r in wb.active.iter_rows(values_only=True)]
                wb.close()
                rows2, d, k = core_kfu0.drop_committed_batches(rows, keys)
                dropped += d; kept += k
                if d:
                    out = openpyxl.Workbook(write_only=True)
                    ws = out.create_sheet("Sheet1")
                    for r in rows2:
                        ws.append(r)
                    out.save(src)
            print(f"  혼련 사용자재 1c All: 배치 {dropped + kept:,} 중 커밋본(G1 · 1c)과 겹쳐 뺌 {dropped:,} → 더함 {kept:,}")
            man.data["mu_all_dedup"] = {"배치": dropped + kept, "커밋본과_겹쳐_뺌": dropped, "더함": kept, "커밋본_배치키": len(keys)}
        # 혼련 조건(G1) 2026-09~ : 1c All 의 배치 머리행을 G1 양식으로 옮긴 사본을 스냅숏 안에 만든다(2026-11-25 사용자 결정 (나) — B7 만)
        if cfg.get("knead_from_usage") and "group1" not in dbs:
            from analysis_pipeline.core import knead_from_usage as core_kfu
            import openpyxl
            derived = snap_root / "_derived"
            derived.mkdir(parents=True, exist_ok=True)
            kcount = Counter()
            prefixes = cfg.get("knead_condition_equipment") or ["B7"]
            for src in sorted({q for pat in cfg["knead_from_usage"] for q in snap_root.glob(pat)}):
                wb = openpyxl.load_workbook(src, read_only=True, data_only=True)
                rows = [list(r) for r in wb.active.iter_rows(values_only=True)]
                wb.close()
                g1_rows, c = core_kfu.to_g1_rows(rows, prefixes)
                kcount.update(c)
                if c["배치"]:
                    out = openpyxl.Workbook(write_only=True)
                    ws = out.create_sheet("Sheet1")
                    for r in g1_rows:
                        ws.append(r)
                    out.save(derived / ("1_혼련_from1c_" + src.name))
            print(f"  혼련 조건(1c 머리행 → G1 양식): 배치 {kcount['배치']:,} · 대상외 설비 배치 {kcount['배치_대상외설비']:,} "
                  f"(대상 {', '.join(prefixes)}) · 자재행 {kcount['자재행']:,}")
            man.data["knead_from_usage"] = {"대상설비": prefixes, **dict(kcount)}
        if g4_all_files:
            from analysis_pipeline.core import g4_all as core_g4_all
            g4_base = [p for p in g4_files if "_All_" not in p.name]
            dedup = core_g4_all.drop_committed(g4_all_files, g4_base)
            tot = [sum(v[i] for v in dedup.values()) for i in range(3)]
            print(f"  후공정 검사 All: 시료 {tot[0]:,} 중 커밋본과 겹침 {tot[1]:,} 뺌 → {tot[2]:,} 더함")
            man.data["g4_all_dedup"] = {"시료": tot[0], "커밋본과_겹쳐_뺌": tot[1], "더함": tot[2],
                                        "양식변환": dict(sorted(core_snapshot.transform_counts.items()))}
        counts = Counter(origin.values())
        print("=== 원본 스냅숏 (git 커밋본) ===")
        print("  " + " · ".join(f"{k} {v}" for k, v in sorted(counts.items())))
        for name, src in sorted(origin.items()):
            if src != "커밋본":
                print(f"  {src}: {name}")
        if core_snapshot.cell_hashes:
            # 미커밋 DRM 원본은 파일 바이트가 DRM 재적용마다 바뀌므로 셀 값 해시로 기록한다.
            man.data["drm_extract_cell_hashes"] = dict(sorted(core_snapshot.cell_hashes.items()))
        bad_origin = [n for n, src in origin.items() if "추출본 없음" in src or "추출본 오래됨" in src]
        if bad_origin:
            man.step("source-snapshot", "FAIL", "DRM 원본 추출본 없음/오래됨: " + ", ".join(bad_origin))
            man.save()
            print("\n중단: 미커밋 DRM 원본의 추출본이 없거나 원본보다 오래됐습니다. 다시 추출:")
            print("  powershell -File analysis_pipeline/drm_extract.ps1 -ListFile <목록> -OutDir outputs/_drm_extract")
            raise SystemExit(2)
        man.step("source-snapshot", "PASS", " · ".join(f"{k} {v}" for k, v in sorted(counts.items())))

        # 0. 원본 해시 확인 -----------------------------------------------------
        source_files = []
        for key in source_keys:
            if key in cfg["sources"] and not (qcfg and key == "group4") and key not in dbs:
                source_files.extend(core_config.source_files(cfg, key))
        ok, report = hashing.check_sources(
            sorted(set(source_files)), project / cfg["source_hashes_file"],
            allow_change=args.allow_source_change,
        )
        # 원본 확인 규칙(2026-12-08 사용자 결정 · 12-09 (가)): 해시 확인은 파일로 읽는 원본만. DB 로 바뀐 원본(db_sources 의
        # 원래 엑셀 이름)과 읽지 않게 된 원본(retired_source_patterns — 예 배합-바인더 표, 결정 ③ (가))은 기준선에 남아 있어도
        # 누락으로 보지 않고 기록만 한다(그 확인은 db-source-check 의 원본 응답 해시가 맡는다). SOURCE_HASHES 파일은 손대지 않는다.
        import fnmatch as _fn
        moved_pats = [pat for k in dbs for pat in ([cfg["sources"][k]] if isinstance(cfg["sources"].get(k), str)
                                                  else cfg["sources"].get(k, []))]
        retired_pats = list(cfg.get("retired_source_patterns") or [])
        moved, retired = [], []
        for name in list(report["missing"]):
            if any(_fn.fnmatch(name, pat) for pat in moved_pats):
                moved.append(name)
            elif any(_fn.fnmatch(name, pat) for pat in retired_pats):
                retired.append(name)
        report["missing"] = [n for n in report["missing"] if n not in moved and n not in retired]
        report["db_로_바뀜"] = moved
        report["읽지_않음"] = retired
        if not args.allow_source_change:
            ok = not report["changed"] and not report["missing"]
        man.record_sources(report)
        print("=== 원본 해시 확인 ===")
        if moved or retired:
            print(f"  기준선 중 DB 로 바뀜 {len(moved)} · 읽지 않음 {len(retired)} — 누락 아님(원본 응답 해시로 확인)")
        print(f"  일치 {len(report['matched'])} · 신규 {len(report['new'])} · 변경 {len(report['changed'])} · 누락 {len(report['missing'])}")
        for n in report["new"]:
            print(f"  신규(기준선 없음): {n}")
        if not ok:
            for n in report["changed"]:
                print(f"  변경됨: {n}")
            for n in report["missing"]:
                print(f"  누락됨: {n}")
            man.step("source-hash", "FAIL", "원본이 기준선과 다름")
            man.save()
            print("\n중단: 원본이 기준선과 다릅니다. 갱신이 맞으면:")
            print("  python analysis_pipeline/rebaseline_hashes.py --config", args.config)
            print("  이후 --allow-source-change 로 재실행")
            raise SystemExit(2)
        man.step("source-hash", "PASS", f"{len(report['matched'])}개 일치")

        # 혼련물 입도: All(전 재질 · 2023~) 과 겹치는 검사는 **새 파일 값**(2026-12-01 사용자 결정 — 입도만). 커밋본 사본에서 뺀다.
        # 커밋본 사본을 고치므로 **원본 해시 확인 뒤**에 한다(2026-12-01 — 먼저 하면 기준선 해시가 달라져 실행이 멈춘다)
        psd_files = core_config.source_files(cfg, "knead_psd") if "knead_psd" in cfg["sources"] else []
        psd_all_files = [p for p in psd_files if "_All_" in p.name]
        if psd_all_files and "knead_psd" not in dbs:
            from analysis_pipeline.core import psd_all as core_psd_all
            dpsd = core_psd_all.drop_committed_psd([p for p in psd_files if "_All_" not in p.name], psd_all_files)
            totp = [sum(v[i] for v in dpsd.values()) for i in range(3)]
            tcp = Counter()
            for k, v in core_snapshot.transform_counts.items():
                if k.startswith("1b_") and "_All_" in k:
                    tcp.update(v)
            print(f"  혼련물 입도 All: 검사 {tcp['검사']:,}(요약행 {tcp['요약행']:,} 제외) · 커밋본 {totp[0]:,} 중 All 과 겹쳐 뺌 {totp[1]:,} → 남김 {totp[2]:,}")
            man.data["psd_all_dedup"] = {"All_검사": tcp["검사"], "All_요약행": tcp["요약행"], "커밋본": totp[0],
                                         "커밋본_겹쳐_뺌": totp[1], "커밋본_남김": totp[2], "규칙": "겹치면 새 파일(All) 값"}

        g2_json = run_dir / "group2" / "group2_lot_features.json"
        g1_json = run_dir / "group1" / "group1_lot_features.json"

        # 1. Group 2 -----------------------------------------------------------
        r = run([PY, str(PIPELINE / "lot_feature_pipeline.py"), "--config", args.config,
                 "--output-json", str(g2_json), "--all-lots"], "Group 2 성형 특성 집계")
        man.step("group2-aggregate", "PASS" if r.returncode == 0 else "FAIL", r.stdout.strip()[-500:])
        if r.returncode != 0:
            man.save(); raise SystemExit(1)

    r = _qrun("group2-verify", [PY, str(PIPELINE / "verify_raw_pilot.py"), "--config", args.config,
             "--input-json", str(g2_json)], "Group 2 독립 재현 검증")
    man.step("group2-verify", _qstatus("group2-verify", r), r.stdout.strip()[-500:])
    if r.returncode != 0:
        man.save(); raise SystemExit(1)

    # 2. Group 1 ---------------------------------------------------------------
    r = run([PY, str(PIPELINE / "group1_feature_pipeline.py"), "--config", args.config,
             "--output-json", str(g1_json), "--group2-json", str(g2_json), "--all-lots"],
            "Group 1 혼련 특성 집계")
    man.step("group1-aggregate", "PASS" if r.returncode == 0 else "FAIL", r.stdout.strip()[-500:])
    if r.returncode != 0:
        man.save(); raise SystemExit(1)

    r = _qrun("group1-verify", [PY, str(PIPELINE / "verify_group1_pilot.py"), "--config", args.config,
             "--input-json", str(g1_json), "--group2-json", str(g2_json)],
            "Group 1 독립 재현 검증")
    man.step("group1-verify", _qstatus("group1-verify", r), r.stdout.strip()[-500:])
    if r.returncode != 0:
        man.save(); raise SystemExit(1)

    # 3. 날씨 연계 -----------------------------------------------------------
    wx_json = run_dir / "weather" / "weather_hourly.json"
    wx_linked = run_dir / "weather" / "weather_linked.json"
    if "weather" in cfg["sources"] and core_config.source_files(cfg, "weather"):
        r = run([PY, "-m", "analysis_pipeline.weather.load_weather", "--config", args.config,
                 "--output-json", str(wx_json)], "기상 시간자료 병합")
        man.step("weather-load", "PASS" if r.returncode == 0 else "FAIL", r.stdout.strip()[-500:])
        if r.returncode != 0:
            man.save(); raise SystemExit(1)

        r = run([PY, "-m", "analysis_pipeline.weather.attach_weather", "--config", args.config,
                 "--weather-json", str(wx_json), "--group2-json", str(g2_json),
                 "--output-json", str(wx_linked)], "혼련·성형 시점 기상 연계")
        man.step("weather-attach", "PASS" if r.returncode == 0 else "FAIL", r.stdout.strip()[-500:])
        if r.returncode != 0:
            man.save(); raise SystemExit(1)

        r = _qrun("weather-verify", [PY, "-m", "analysis_pipeline.weather.verify_weather_link", "--config", args.config,
                 "--input-json", str(wx_linked)], "기상 연계 독립 검증")
        man.step("weather-verify", _qstatus("weather-verify", r), r.stdout.strip()[-500:])
        if r.returncode != 0:
            man.save(); raise SystemExit(1)
    else:
        man.step("weather-load", "SKIP", "config.sources.weather 대상 파일 없음")

    # 4. Group 3·4 집계 ---------------------------------------------------
    g3_json = run_dir / "group3" / "group3_lot_features.json"
    g4_json = run_dir / "group4" / "group4_lot_features.json"
    (run_dir / "group3").mkdir(exist_ok=True)
    (run_dir / "group4").mkdir(exist_ok=True)
    r = run([PY, str(PIPELINE / "group3_feature_pipeline.py"), "--config", args.config,
             "--output-json", str(g3_json)], "Group 3 성형검사 특성 집계")
    man.step("group3-aggregate", "PASS" if r.returncode == 0 else "FAIL", r.stdout.strip()[-500:])
    if r.returncode != 0:
        man.save(); raise SystemExit(1)
    r = run([PY, str(PIPELINE / "group4_feature_pipeline.py"), "--config", args.config,
             "--output-json", str(g4_json)], "Group 4 후공정검사 특성 집계")
    man.step("group4-aggregate", "PASS" if r.returncode == 0 else "FAIL", r.stdout.strip()[-500:])
    if r.returncode != 0:
        man.save(); raise SystemExit(1)

    # 4b. 혼련물 입도(PSD) 집계 — 소스가 있을 때만 -----------------------------
    kp_json = run_dir / "knead_psd" / "knead_psd_lot_features.json"
    try:
        kp_files = core_config.source_files(cfg, "knead_psd")
    except KeyError:
        kp_files = []
    if kp_files:
        (run_dir / "knead_psd").mkdir(exist_ok=True)
        r = run([PY, str(PIPELINE / "knead_psd_feature_pipeline.py"), "--config", args.config,
                 "--output-json", str(kp_json)], "혼련물 입도(PSD) 로트 특성 집계")
        man.step("knead-psd-aggregate", "PASS" if r.returncode == 0 else "FAIL", r.stdout.strip()[-500:])
        if r.returncode != 0:
            man.save(); raise SystemExit(1)
        r = _qrun("knead-psd-verify", [PY, str(PIPELINE / "verify_knead_psd.py"), "--config", args.config,
                 "--input-json", str(kp_json)], "혼련물 입도 독립 재현 검증")
        man.step("knead-psd-verify", _qstatus("knead-psd-verify", r), r.stdout.strip()[-500:])
        if r.returncode != 0:
            man.save(); raise SystemExit(1)
    else:
        man.step("knead-psd-aggregate", "SKIP", "config.sources.knead_psd 대상 파일 없음")

    # 4c. CFMG 원료 품질 집계 — 소스가 있을 때만 --------------------------------
    mc_json = run_dir / "material_cfmg" / "material_cfmg_lot_quality.json"
    try:
        mc_files = core_config.source_files(cfg, "material_cfmg")
    except KeyError:
        mc_files = []
    if mc_files:
        (run_dir / "material_cfmg").mkdir(exist_ok=True)
        r = run([PY, str(PIPELINE / "material_cfmg_feature_pipeline.py"), "--config", args.config,
                 "--output-json", str(mc_json)], "CFMG 원료 로트 성적 집계")
        man.step("material-cfmg-aggregate", "PASS" if r.returncode == 0 else "FAIL", r.stdout.strip()[-500:])
        if r.returncode != 0:
            man.save(); raise SystemExit(1)
        r = _qrun("material-cfmg-verify", [PY, str(PIPELINE / "verify_material_cfmg.py"), "--config", args.config,
                 "--input-json", str(mc_json)], "CFMG 원료 성적 독립 재현 검증")
        man.step("material-cfmg-verify", _qstatus("material-cfmg-verify", r), r.stdout.strip()[-500:])
        if r.returncode != 0:
            man.save(); raise SystemExit(1)
    else:
        man.step("material-cfmg-aggregate", "SKIP", "config.sources.material_cfmg 대상 파일 없음")

    # 4c-2. 혼련 사용 자재 → 원료 투입 비율 (별도 산출물, Dataset 미반영) ----------
    # 2026-10-27: Dataset 에 넣기 전에 상관·분산을 먼저 본다(혼련물 대기시간과 같은 방식).
    mu_json = run_dir / "material_usage" / "material_usage.json"
    try:
        mu_files = core_config.source_files(cfg, "material_usage")
    except KeyError:
        mu_files = []
    if mu_files:
        (run_dir / "material_usage").mkdir(exist_ok=True)
        r = run([PY, "-m", "analysis_pipeline.material_usage_pipeline", "--config", args.config,
                 "--output-json", str(mu_json)], "혼련 사용 자재 → 원료 투입 비율")
        man.step("material-usage-aggregate", "PASS" if r.returncode == 0 else "FAIL", r.stdout.strip()[-500:])
        if r.returncode != 0:
            man.save(); raise SystemExit(1)
        r = _qrun("material-usage-verify", [PY, "-m", "analysis_pipeline.verify_material_usage", "--config", args.config,
                 "--input-json", str(mu_json)], "사용 자재 독립 재현 검증")
        man.step("material-usage-verify", _qstatus("material-usage-verify", r), r.stdout.strip()[-500:])
        if r.returncode != 0:
            man.save(); raise SystemExit(1)
    else:
        man.step("material-usage-aggregate", "SKIP", "config.sources.material_usage 대상 파일 없음")

    # 4d. 건조로 온도 로그 집계 — 소스가 있을 때만 --------------------------------
    dr_json = run_dir / "dry_furnace" / "dry_furnace_hourly.json"
    try:
        dr_files = core_config.source_files(cfg, "dry_furnace")
    except KeyError:
        dr_files = []
    if dr_files:
        (run_dir / "dry_furnace").mkdir(exist_ok=True)
        r = run([PY, str(PIPELINE / "dry_furnace_feature_pipeline.py"), "--config", args.config,
                 "--output-json", str(dr_json)], "건조로 온도 로그 시간별 집계")
        man.step("dry-furnace-aggregate", "PASS" if r.returncode == 0 else "FAIL", r.stdout.strip()[-500:])
        if r.returncode != 0:
            man.save(); raise SystemExit(1)
        r = _qrun("dry-furnace-verify", [PY, str(PIPELINE / "verify_dry_furnace.py"), "--config", args.config,
                 "--input-json", str(dr_json)], "건조로 온도 독립 재현 검증")
        man.step("dry-furnace-verify", _qstatus("dry-furnace-verify", r), r.stdout.strip()[-500:])
        if r.returncode != 0:
            man.save(); raise SystemExit(1)
    else:
        man.step("dry-furnace-aggregate", "SKIP", "config.sources.dry_furnace 대상 파일 없음")

    # 4-b. 제품검사 시료 단위 + 규격 이력 (2026-11-30 사용자 승인) — 로트 미연결 시료까지 모든 제품검사 결과.
    # 규격은 시료마다 MES 규격 행(검사 All). 규격 행이 없는 커밋본 시료만 quality_specs(임시).
    pi_json = run_dir / "product_inspection" / "product_inspection.json"
    r = run([PY, "-m", "analysis_pipeline.product_inspection_pipeline", "--config", args.config,
             "--output-json", str(pi_json)], "제품검사 시료 단위 + 규격 이력")
    man.step("product-inspection", "PASS" if r.returncode == 0 else "FAIL", r.stdout.strip()[-500:])
    if r.returncode != 0:
        man.save(); raise SystemExit(1)

    # 4-c. 3σ 조기경보 (2026-12-14 사용자 승인 · LOG 86) — 제품검사 시료 → 상위 10 재질 × 공장 × 규격 항목 관리도 ·
    # R1(경보선 d 규칙) 경보 · 주의 · 이후 42일 이탈 가능성 · R3 규격 이탈 목록. 판정 기준일 = 데이터 마지막 검사일.
    spc_json = run_dir / "alarm" / "spc_alarm.json"
    r = run([PY, "-m", "analysis_pipeline.spc_alarm_pipeline", "--product-inspection-json", str(pi_json),
             "--output-json", str(spc_json)], "3σ 조기경보")
    man.step("spc-alarm", "PASS" if r.returncode == 0 else "FAIL", r.stdout.strip()[-500:])
    if r.returncode != 0:
        man.save(); raise SystemExit(1)
    r = run([PY, "-m", "analysis_pipeline.verify_spc_alarm", "--product-inspection-json", str(pi_json),
             "--spc-json", str(spc_json)], "3σ 조기경보 독립 재현 검증")
    man.step("spc-alarm-verify", "PASS" if r.returncode == 0 else "FAIL", r.stdout.strip()[-500:])
    if r.returncode != 0:
        man.save(); raise SystemExit(1)

    # 5. 통합 Dataset --------------------------------------------------------
    dataset_json = run_dir / "dataset" / "analysis_dataset.json"
    (run_dir / "dataset").mkdir(exist_ok=True)
    if wx_linked.exists():
        build_cmd = [PY, "-m", "analysis_pipeline.build_lot_dataset", "--config", args.config,
                     "--group1-json", str(g1_json), "--group2-json", str(g2_json),
                     "--group3-json", str(g3_json), "--group4-json", str(g4_json),
                     "--weather-json", str(wx_linked), "--output-json", str(dataset_json)]
        if kp_json.exists():
            build_cmd += ["--knead-psd-json", str(kp_json)]
        if mc_json.exists():
            build_cmd += ["--material-cfmg-json", str(mc_json)]
        if dr_json.exists():
            build_cmd += ["--dry-furnace-json", str(dr_json)]
        if mu_json.exists():
            build_cmd += ["--material-usage-json", str(mu_json)]
        if pi_json.exists():
            # 로트 적용 규격 · 판정(MES 규격 행 일원화, 2026-11-30)
            build_cmd += ["--product-inspection-json", str(pi_json)]
        r = run(build_cmd, "통합 Dataset 생성 (로트+표준shape)")
        man.step("dataset-build", "PASS" if r.returncode == 0 else "FAIL", r.stdout.strip()[-500:])
        if r.returncode != 0:
            man.save(); raise SystemExit(1)

        r = _qrun("dataset-verify", [PY, "-m", "analysis_pipeline.verify_lot_dataset", "--config", args.config,
                 "--input-json", str(dataset_json), "--group2-json", str(g2_json)]
                + (["--product-inspection-json", str(pi_json)] if pi_json.exists() else []),
                "통합 Dataset 독립 검증")
        man.step("dataset-verify", _qstatus("dataset-verify", r), r.stdout.strip()[-500:])
        if r.returncode != 0:
            man.save(); raise SystemExit(1)

    # 5a-2. 혼련물 대기시간 (타 단위 별도 산출물) -------------------------
    # 대기시간 변동의 35% 가 로트 안에서 생기고 충진깊이와의 관계도 로트 내에서만
    # 나타난다. 로트 평균으로 누르면 사라지므로 Dataset 에 넣지 않고 따로 낸다.
    wait_json = run_dir / "knead_wait" / "shot_wait.json"
    r = run([PY, "-m", "analysis_pipeline.knead_wait_pipeline", "--config", args.config,
             "--output-json", str(wait_json)], "혼련물 대기시간 타 단위 산출")
    man.step("knead-wait-build", "PASS" if r.returncode == 0 else "FAIL", r.stdout.strip()[-500:])
    if r.returncode != 0:
        man.save(); raise SystemExit(1)

    r = _qrun("knead-wait-verify", [PY, "-m", "analysis_pipeline.verify_knead_wait", "--config", args.config,
             "--input-json", str(wait_json)], "혼련물 대기시간 독립 재현 검증")
    man.step("knead-wait-verify", _qstatus("knead-wait-verify", r), r.stdout.strip()[-500:])
    if r.returncode != 0:
        man.save(); raise SystemExit(1)

    # 5a-2b. 성형 타 단위 충진 (별도 산출물) -----------------------------
    # 충진깊이·성형치수는 성형 1타마다 기록된다. 대기시간 산출물은 대기시간을 추정한 타(67%)만
    # 담으므로, 성형 원본의 유효 타 전부를 따로 낸다(2026-11-09 사용자 지시). Dataset 미포함.
    shot_fill_json = run_dir / "shot_fill" / "shot_fill.json"
    r = run([PY, "-m", "analysis_pipeline.shot_fill_pipeline", "--config", args.config,
             "--group2-json", str(g2_json), "--output-json", str(shot_fill_json)],
            "성형 타 단위 충진 산출")
    man.step("shot-fill-build", "PASS" if r.returncode == 0 else "FAIL", r.stdout.strip()[-500:])
    if r.returncode != 0:
        man.save(); raise SystemExit(1)

    r = _qrun("shot-fill-verify", [PY, "-m", "analysis_pipeline.verify_shot_fill", "--config", args.config,
             "--input-json", str(shot_fill_json)], "성형 타 단위 충진 독립 재현 검증")
    man.step("shot-fill-verify", _qstatus("shot-fill-verify", r), r.stdout.strip()[-500:])
    if r.returncode != 0:
        man.save(); raise SystemExit(1)

    # 5a-2c. 성형 1타 조회용 파일 (C1, 2026-12-10 · 12-11 Parquet, 사용자 승인) ---------------------
    # 대시보드가 고른 로트의 타만 꺼내 읽게 두 JSON(성형 1타 · 대기시간)을 Parquet 으로 옮긴다. JSON 은 그대로 둔다(검증 · 예전 run).
    shot_dir = run_dir / "shot_fill"
    r = run([PY, "-m", "analysis_pipeline.shot_db_build", "--shot-fill-json", str(shot_fill_json),
             "--shot-wait-json", str(wait_json), "--out-dir", str(shot_dir)], "성형 1타 조회용 파일(Parquet)")
    man.step("shot-db-build", "PASS" if r.returncode == 0 else "FAIL", r.stdout.strip()[-500:])
    if r.returncode != 0:
        man.save(); raise SystemExit(1)
    r = _qrun("shot-db-verify", [PY, "-m", "analysis_pipeline.verify_shot_db", "--shot-fill-json", str(shot_fill_json),
             "--shot-wait-json", str(wait_json), "--dir", str(shot_dir)], "성형 1타 조회용 파일 독립 검증")
    man.step("shot-db-verify", _qstatus("shot-db-verify", r), r.stdout.strip()[-500:])
    if r.returncode != 0:
        man.save(); raise SystemExit(1)

    # 5a-3. 샘플 단위 연계 (벽돌 1매 단위 별도 산출물) --------------------
    # 품질 변동의 31~33% 가 로트 '안' 에서 생기고 로트의 54~69% 가 한 로트 안에서
    # 적합·이탈이 공존한다. 로트 평균을 라벨로 쓰면 그 절반이 부정확하다.
    # G3 '제품검사 의뢰번호' + '차수' 로 소지비중을 측정한 그 벽돌의 최종 물성을
    # 1:1 로 잇는다. 로트 단위 Dataset 을 대체하지 않고 따로 낸다.
    sample_json = run_dir / "sample_link" / "sample_link.json"
    r = run([PY, "-m", "analysis_pipeline.sample_link_pipeline", "--config", args.config,
             "--output-json", str(sample_json)], "샘플 단위 연계 (소지비중 ↔ 최종물성)")
    man.step("sample-link", "PASS" if r.returncode == 0 else "FAIL", r.stdout.strip()[-500:])
    if r.returncode != 0:
        man.save(); raise SystemExit(1)


    # 5b. 예측 모델 -------------------------------------------------------
    model_json = run_dir / "models" / "model_results.json"
    have_sklearn = False
    try:
        import sklearn  # noqa: F401
        have_sklearn = True
    except ImportError:
        pass
    if dataset_json.exists() and have_sklearn and not args.skip_models:
        (run_dir / "models").mkdir(exist_ok=True)
        r = run([PY, "-m", "analysis_pipeline.models.train_models", "--config", args.config,
                 "--dataset-json", str(dataset_json), "--output-json", str(model_json),
                 "--artifact-dir", str(run_dir / "models" / "artifacts")],
                "기초 예측 모델 학습 (소지비중·부피비중·기공률·압축강도)")
        man.step("model-train", "PASS" if r.returncode == 0 else "FAIL", r.stdout.strip()[-500:])
        if r.returncode == 0:
            r = _qrun("model-verify", [PY, "-m", "analysis_pipeline.models.verify_models", "--config", args.config,
                     "--dataset-json", str(dataset_json), "--input-json", str(model_json)],
                    "예측 모델 검증")
            man.step("model-verify", _qstatus("model-verify", r), r.stdout.strip()[-500:])

        # 조기 경보 (분류) — 회귀 예측이 안 되므로 위험 로트 순위만
        ew_json = run_dir / "models" / "early_warning.json"
        r = run([PY, "-m", "analysis_pipeline.models.early_warning", "--config", args.config,
                 "--dataset-json", str(dataset_json), "--output-json", str(ew_json)],
                "최종 불량 조기 경보 (분류)")
        man.step("early-warning", "PASS" if r.returncode == 0 else "FAIL", r.stdout.strip()[-500:])
    elif not have_sklearn:
        man.step("model-train", "SKIP", "scikit-learn 미설치 (pip install -r dashboard/requirements.txt)")

    # 6. Excel --------------------------------------------------------------
    if not args.skip_export:
        node = node_exe()
        # 데이터 확장 시 mjs 워크북 빌더가 기본 힙(~4GB)을 초과할 수 있어 힙을 키운다.
        # 혼련 4개 믹서(B7 #1~4) 반영 후 Group1 워크북이 6GB 도 초과 → 8GB.
        node_heap = "--max-old-space-size=8192"
        # Group 1·2 Excel 빌더(.mjs)는 '@oai/artifact-tool' 을 쓴다. 이 패키지는 공개
        # npm 에 없고(E404) 과거 codex-runtime 샌드박스에 내장돼 있던 것이라, 그 환경
        # 밖에서는 설치할 수 없다. 2026-10-19 사용자 확인 — 당장 쓰지 않으므로 SKIP.
        # 두 Excel 은 사람이 열어보는 용도이고 대시보드·Dataset·모델은 JSON 을 읽으므로
        # 분석에 영향이 없다. 필요해지면 나머지 5개처럼 openpyxl 로 다시 구현한다.
        mjs_ready = (PIPELINE / "node_modules" / "@oai" / "artifact-tool").exists()
        if mjs_ready:
            r = run([node, node_heap, str(PIPELINE / "export_workbook.mjs"),
                     f"--input-json={g2_json}", f"--output-xlsx={run_dir / 'group2' / 'Group2_로트특성.xlsx'}"],
                    "Group 2 Excel")
            man.step("group2-export", "PASS" if r.returncode == 0 else "FAIL", "")
            r = run([node, node_heap, str(PIPELINE / "export_group1_workbook.mjs"),
                     f"--input-json={g1_json}", f"--output-xlsx={run_dir / 'group1' / 'Group1_혼련특성.xlsx'}"],
                    "Group 1 Excel")
            man.step("group1-export", "PASS" if r.returncode == 0 else "FAIL", "")
        else:
            reason = ("@oai/artifact-tool 미설치 — 공개 npm 에 없는 패키지(구 codex-runtime "
                      "내장)로 설치 불가. JSON 산출물·대시보드·모델은 정상. "
                      "필요 시 openpyxl 로 재구현")
            man.step("group2-export", "SKIP", reason)
            man.step("group1-export", "SKIP", reason)

        if wx_linked.exists():
            r = run([PY, "-m", "analysis_pipeline.weather.export_weather",
                     f"--input-json={wx_linked}", f"--output-xlsx={run_dir / 'weather' / 'Weather_연계.xlsx'}"],
                    "기상 연계 Excel")
            man.step("weather-export", "PASS" if r.returncode == 0 else "FAIL", "")

        if kp_json.exists():
            r = run([PY, str(PIPELINE / "export_knead_psd.py"),
                     f"--input-json={kp_json}", f"--output-xlsx={run_dir / 'knead_psd' / '혼련물입도.xlsx'}"],
                    "혼련물 입도 Excel")
            man.step("knead-psd-export", "PASS" if r.returncode == 0 else "FAIL", "")

        if mc_json.exists():
            r = run([PY, str(PIPELINE / "export_material_cfmg.py"),
                     f"--input-json={mc_json}", f"--output-xlsx={run_dir / 'material_cfmg' / 'CFMG원료성적.xlsx'}"],
                    "CFMG 원료 성적 Excel")
            man.step("material-cfmg-export", "PASS" if r.returncode == 0 else "FAIL", "")

        if mu_json.exists():
            r = run([PY, str(PIPELINE / "export_material_usage.py"),
                     f"--input-json={mu_json}",
                     f"--output-xlsx={run_dir / 'material_usage' / '혼련사용자재.xlsx'}"],
                    "혼련 사용 자재 Excel")
            man.step("material-usage-export", "PASS" if r.returncode == 0 else "FAIL", "")

        if dr_json.exists():
            r = run([PY, str(PIPELINE / "export_dry_furnace.py"),
                     f"--input-json={dr_json}", f"--output-xlsx={run_dir / 'dry_furnace' / '건조로온도.xlsx'}"],
                    "건조로 온도 Excel")
            man.step("dry-furnace-export", "PASS" if r.returncode == 0 else "FAIL", "")

        if dataset_json.exists():
            r = run([PY, str(PIPELINE / "export_dataset.py"),
                     f"--input-json={dataset_json}", f"--output-xlsx={run_dir / 'dataset' / '통합_Dataset.xlsx'}"],
                    "통합 Dataset Excel")
            man.step("dataset-export", "PASS" if r.returncode == 0 else "FAIL", "")

        if sample_json.exists():
            r = run([PY, str(PIPELINE / "export_sample_link.py"),
                     f"--input-json={sample_json}",
                     f"--output-xlsx={run_dir / 'sample_link' / '샘플단위연계.xlsx'}"],
                    "샘플 단위 연계 Excel")
            man.step("sample-link-export", "PASS" if r.returncode == 0 else "FAIL", "")

        # 디버그용 셀 덤프(.inspect.ndjson)는 크고 산출물이 아니므로 제거
        for stale in run_dir.rglob("*.inspect.ndjson"):
            stale.unlink()

    # 4. 마무리 -------------------------------------------------------------
    # 원본 DB 사본(qm/) 정리(C1, 2026-12-10 사용자 승인): 모든 단계가 PASS 면 사본의 SHA-256 을 manifest 에 적고 지운다
    # (run 마다 7.5GB 가 쌓였다). FAIL 이 있으면 남긴다 — 그 run 을 이어 돌리거나 원인을 볼 때 쓴다.
    qm_dir = run_dir / "qm"
    if qm_dir.exists():
        import hashlib as _hl
        copies = {}
        for fp in sorted(qm_dir.glob("*.db")):
            h = _hl.sha256()
            with open(fp, "rb") as fh:
                while b := fh.read(1 << 24):
                    h.update(b)
            copies[fp.name] = {"sha256": h.hexdigest(), "bytes": fp.stat().st_size}
        man.data["qm_copies"] = {"files": copies, "removed": False}
        if man.ok:
            import shutil as _sh3
            _sh3.rmtree(qm_dir)
            man.data["qm_copies"]["removed"] = True
            print(f"  원본 DB 사본 {len(copies)}개 해시 기록 · 지움({sum(c['bytes'] for c in copies.values()) / 2**30:.1f}GB)")
        else:
            print("  FAIL 항목이 있어 원본 DB 사본(qm/)을 남긴다")
    man.save()
    if not args.no_current:
        core_manifest.update_current_pointer(output_root, run_dir)
    print(f"\n완료. 결과: {run_dir}")
    print(f"manifest: {run_dir / 'manifest.json'}")
    print("전체 검증:", "PASS" if man.ok else "FAIL 항목 있음 (manifest 확인)")
    raise SystemExit(0 if man.ok else 1)


if __name__ == "__main__":
    main()
