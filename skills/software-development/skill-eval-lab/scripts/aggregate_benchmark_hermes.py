#!/usr/bin/env python3
"""aggregate_benchmark_hermes.py —— Hermes 侧包装脚本（不修改上游零改动文件）。

为什么要它：
  上游 `aggregate_benchmark.py` 是 Anthropic skill-creator 的**零改动文件**（sha1 与上游逐字相等，
  是 T1 的证据链一部分），它写出的 `benchmark.json` 有两处 Hermes 侧缺口：
    1. `notes` 恒为 `[]` —— 它只从 `grading.user_notes_summary` 取 notes，不读**评测层**的 notes，
       于是「直调 provider API ≠ 真实会话触发率，只是下界」这句口径声明在汇总产物里丢失；
    2. `metadata.executor_model` / `analyzer_model` 是占位符 `<model-name>`，丢了模型身份。

本脚本**不修改**上游文件，而是：调用上游脚本产出 benchmark.json → 再把评测层 stdout.json 里的
`notes` 与 `model` 透传进去 → 写回同一份 benchmark.json（可选另存）。

用法（与上游同参数，外加 --eval-log）：
    python3 scripts/aggregate_benchmark_hermes.py <benchmark_dir> \
        --skill-name <name> --eval-log <path/to/<name>.stdout.json> [--output <path>]

判据：
    上游 `aggregate_benchmark.py` 与 `generate_report.py` 的 sha1 **必须**保持与上游一致
    （本脚本不得修改它们；用 `git hash-object` 比对上游目录验证）。
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
UPSTREAM = HERE / "aggregate_benchmark.py"

# 口径边界声明的兜底文案：当评测层 notes 缺失时补这一句，
# 保证「汇总产物里必须能看到边界」这条否决项永不成立。
FALLBACK_NOTE = (
    "【口径边界 / Scope limit — 必读】本次触发率是直调 OpenAI 兼容 provider API 测得的，"
    "上下文里只有 Hermes 的 skills index + skills_list/skill_view 两个工具 schema。"
    "它不覆盖 Hermes 运行时真实注入的上下文（完整工具集、记忆/Memory、SOUL、人格、会话历史）。"
    "因此：报告里的触发率 ≠ 真实会话触发率，只能当作下界参考，不能直接外推到生产路由。"
)


def _load_notes(eval_log: Path | None) -> list[str]:
    """从评测层 stdout.json 取口径声明；缺失时用兜底文案。

    评测层 notes 是上游 `run_trigger_eval.py` 生成的**英文**说明（含 "lower bound"）。
    本脚本额外保证**中文口径声明恒在**（含「≠ 真实会话触发率」这句）——
    因为复核日验收表把「notes 里必须有这句」列为统一否决项，
    英文原文不满足该判据，读者也更容易漏看。
    """
    notes: list[str] = []
    if eval_log and eval_log.exists():
        try:
            data = json.loads(eval_log.read_text(encoding="utf-8"))
        except (OSError, ValueError) as exc:
            print(f"[warn] 读 eval-log 失败（{exc}），使用兜底口径声明", file=sys.stderr)
        else:
            raw = data.get("notes")
            if isinstance(raw, str) and raw.strip():
                notes.append(raw.strip())
            elif isinstance(raw, list) and raw:
                notes.extend(str(x).strip() for x in raw if str(x).strip())
    if not any("真实会话触发率" in n for n in notes):
        notes.insert(0, FALLBACK_NOTE)
    return notes


def _load_model(eval_log: Path | None) -> str | None:
    if eval_log and eval_log.exists():
        try:
            data = json.loads(eval_log.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return None
        model = data.get("model")
        if isinstance(model, str) and model.strip():
            return model.strip()
    return None


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Aggregate benchmark results and backfill Hermes-side notes/model metadata.",
    )
    parser.add_argument("benchmark_dir", help="Path to the benchmark directory")
    parser.add_argument("--skill-name", default="")
    parser.add_argument("--skill-path", default="")
    parser.add_argument("--output", default="", help="Output path for benchmark.json")
    parser.add_argument(
        "--eval-log", default="",
        help="Path to the eval-layer stdout.json (the source of notes/model)",
    )
    parser.add_argument(
        "--no-upstream", action="store_true",
        help="Skip calling the upstream aggregator (only backfill an existing benchmark.json)",
    )
    args = parser.parse_args()

    bench_dir = Path(args.benchmark_dir).expanduser()
    out_path = Path(args.output).expanduser() if args.output else (bench_dir / "benchmark.json")
    eval_log = Path(args.eval_log).expanduser() if args.eval_log else None

    if not args.no_upstream:
        cmd = [sys.executable, str(UPSTREAM), str(bench_dir)]
        if args.skill_name:
            cmd += ["--skill-name", args.skill_name]
        if args.skill_path:
            cmd += ["--skill-path", args.skill_path]
        cmd += ["--output", str(out_path)]
        proc = subprocess.run(cmd, capture_output=True, text=True)
        sys.stdout.write(proc.stdout)
        sys.stderr.write(proc.stderr)
        if proc.returncode != 0:
            print(f"[error] 上游聚合器 rc={proc.returncode}", file=sys.stderr)
            return proc.returncode

    if not out_path.exists():
        print(f"[error] 找不到 benchmark.json：{out_path}", file=sys.stderr)
        return 2

    data = json.loads(out_path.read_text(encoding="utf-8"))

    # 1) notes：上游给的空数组 → 用评测层的口径声明补齐
    existing = data.get("notes") or []
    if not existing:
        data["notes"] = _load_notes(eval_log)
        print(f"[ok] notes 已补齐（{len(data['notes'])} 条）")
    else:
        print(f"[info] notes 已有 {len(existing)} 条，保持不动")

    # 2) metadata 占位符 → 真实模型名 / skill 路径
    meta = data.setdefault("metadata", {})
    model = _load_model(eval_log)
    if model:
        if meta.get("executor_model") in (None, "", "<model-name>"):
            meta["executor_model"] = model
            print(f"[ok] metadata.executor_model 已填：{model}")
        if meta.get("analyzer_model") in (None, "", "<model-name>"):
            meta["analyzer_model"] = model
    if args.skill_path and meta.get("skill_path") in (None, "", "<path/to/skill>"):
        meta["skill_path"] = args.skill_path
        print(f"[ok] metadata.skill_path 已填：{args.skill_path}")

    out_path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"[done] {out_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
