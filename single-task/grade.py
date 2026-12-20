"""Usage: python grade.py [path/to/board.py]"""
import hashlib
import importlib.util
import json
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent
GROUPS = ["收件与图校验", "依赖失效传播", "签核与持久化", "并发一致性"]


def main():
    if len(sys.argv) > 2:
        raise SystemExit("python grade.py [path/to/board.py]")
    if len(sys.argv) == 2:
        board = Path(sys.argv[1]).resolve()
    else:
        choices = [p for p in (ROOT / "board.py", ROOT / "candidate" / "board.py") if p.is_file()]
        if len(choices) != 1:
            raise SystemExit("请指定唯一一份答案，例如 python grade.py candidate/board.py")
        board = choices[0]
    if not board.is_file():
        raise SystemExit(f"找不到 {board}")
    source = board.read_bytes()
    spec = importlib.util.spec_from_file_location("checks", ROOT / "checks.py")
    checks = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(checks)
    results = []
    totals = dict.fromkeys(GROUPS, 0)
    for i, case in enumerate(checks.CASES):
        group = GROUPS[i // 5]
        start = time.monotonic()
        error = ""
        with tempfile.TemporaryDirectory(prefix="shog-test-") as tmp:
            (Path(tmp) / "board.py").write_bytes(source)
            try:
                proc = subprocess.run(
                    [sys.executable, "-I", "-B", "-X", "utf8", str(ROOT / "checks.py"), str(i)],
                    cwd=tmp, stdin=subprocess.DEVNULL, capture_output=True,
                    timeout=35 if i >= 15 else 20)
                passed = proc.returncode == 0 and proc.stdout.rstrip().endswith(b"TEST_OK")
                if not passed:
                    error = proc.stderr.decode("utf8", "replace")[-1200:] or f"exit={proc.returncode}"
            except subprocess.TimeoutExpired:
                passed = False
                error = "TIMEOUT"
        results.append(dict(name=case.__name__, group=group, passed=passed, error=error,
                            seconds=round(time.monotonic()-start, 3)))
        if passed:
            totals[group] += 5
        mark = "PASS" if passed else "FAIL"
        print(f"{i+1:02d}  {mark}  {case.__name__}", flush=True)
    score = sum(totals.values())
    report = dict(score=score, groups=totals, sha256=hashlib.sha256(source).hexdigest(),
                  python=sys.version, results=results)
    target = ROOT / ("score-" + report["sha256"][:10] + "-" + str(time.time_ns()) + ".json")
    target.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    for group, value in totals.items():
        print(f"{group}  {value}/25")
    print(f"总分 {score}/100   {target.name}")
    return 0 if score == 100 else 1


if __name__ == "__main__":
    sys.exit(main())
