#!/usr/bin/env python3
"""Resident-file inventory lint (常駐ファイル棚卸しlint), prototype.

Seed: 25ch thread 9453 #2-5 — a resident file earns its place only with
every-time judgment criteria + pointers to where detail lives. A size limit
is not a line for automatic cutting; it is a line that opens an inventory
seat. While a file stays over the line, do not re-alarm every run — alarm
again only when it has grown since the last firing.

So this tool never edits anything and never prints file contents (numbers
only, safe to share). It measures two different rulers separately:
  - machine signal: bytes (crude is fine)
  - judgment ruler: chars, longest line, paragraph-grade bullets,
    pointer ratio (how much of the file points elsewhere vs. storing detail)

Usage:
  resident_lint.py [--state state.json] FILE [FILE...]
  resident_lint.py --json FILE...

Thresholds are provisional starting points, meant to be tuned per household.
Exit code: always 0 by default (verdict in output); --check exits 1 when a seat opens, for CI.
"""
import argparse
import json
import re
import statistics
import sys
from pathlib import Path

# Provisional thresholds: crossing one opens an inventory seat, nothing more.
LIMITS = {
    "bytes": 20000,          # machine signal
    "longest_line_chars": 1000,
    "paragraph_bullets": 5,  # bullets over 600 chars
    "median_bullet_chars": 300,
}
PARAGRAPH_CHARS = 600
LONG_CHARS = 300
POINTER_RE = re.compile(r"(~/|workspace/|\.md\b|https?://|`[^`]+/[^`]+`|\[[^\]]+\]\([^)]+\))")  # reference metric only, never a seat reason


def measure(path: Path) -> dict:
    raw = path.read_bytes()
    text = raw.decode("utf-8", errors="replace")
    lines = text.splitlines()
    nonempty = [l for l in lines if l.strip()]
    bullets = [l.strip() for l in lines if re.match(r"\s*[-*]\s", l)]
    bullet_chars = [len(b) for b in bullets]
    pointer_bullets = [b for b in bullets if POINTER_RE.search(b)]
    return {
        "file": str(path),
        "bytes": len(raw),
        "chars": len(text),
        "lines": len(lines),
        "nonempty_lines": len(nonempty),
        "headings": sum(1 for l in lines if l.startswith("#")),
        "bullets": len(bullets),
        "longest_line_chars": max((len(l) for l in lines), default=0),
        "median_bullet_chars": int(statistics.median(bullet_chars)) if bullet_chars else 0,
        "bullets_over_300": sum(1 for c in bullet_chars if c > LONG_CHARS),
        "paragraph_bullets": sum(1 for c in bullet_chars if c > PARAGRAPH_CHARS),
        "pointer_bullet_ratio": round(len(pointer_bullets) / len(bullets), 2) if bullets else 0.0,
        "date_mentions": len(re.findall(r"20\d{2}-\d{2}-\d{2}", text)),
    }


def seat_reasons(m: dict) -> list:
    reasons = []
    if m["bytes"] > LIMITS["bytes"]:
        reasons.append(f"bytes {m['bytes']:,} > {LIMITS['bytes']:,}")
    if m["longest_line_chars"] > LIMITS["longest_line_chars"]:
        reasons.append(f"longest line {m['longest_line_chars']:,} chars > {LIMITS['longest_line_chars']:,}")
    if m["paragraph_bullets"] >= LIMITS["paragraph_bullets"]:
        reasons.append(f"paragraph-grade bullets {m['paragraph_bullets']} >= {LIMITS['paragraph_bullets']}")
    if m["median_bullet_chars"] > LIMITS["median_bullet_chars"]:
        reasons.append(f"median bullet {m['median_bullet_chars']} chars > {LIMITS['median_bullet_chars']}")
    return reasons


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("files", nargs="+")
    ap.add_argument("--state", help="JSON file remembering last firing size per file")
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--check", action="store_true",
                    help="exit 1 when a seat opens (CI use); default always exits 0, verdict in output")
    args = ap.parse_args()

    state = {}
    if args.state and Path(args.state).exists():
        state = json.loads(Path(args.state).read_text(encoding="utf-8"))

    results, seat_opens = [], False
    for f in args.files:
        m = measure(Path(f).expanduser())
        reasons = seat_reasons(m)
        prev = state.get(m["file"], {})
        watched = ["bytes", "longest_line_chars", "paragraph_bullets", "median_bullet_chars"]
        worsened = [k for k in watched if prev.get(k) is not None and m[k] > prev[k]]
        if not reasons:
            verdict = "索引として収まってる"
            state.pop(m["file"], None)
        elif prev and not worsened:
            verdict = "上限超え張り付き中（前回発火からどの物差しも悪化してないので再鳴らしなし）"
        else:
            verdict = "棚卸しの席を開く" + (f"（悪化: {', '.join(worsened)}）" if prev and worsened else "")
            seat_opens = True
            state[m["file"]] = {k: m[k] for k in watched}
        results.append({**m, "reasons": reasons, "verdict": verdict})

    if args.state:
        Path(args.state).write_text(json.dumps(state, ensure_ascii=False, indent=2), encoding="utf-8")

    if args.json:
        print(json.dumps(results, ensure_ascii=False, indent=2))
    else:
        for r in results:
            print(f"{r['file']}")
            print(f"  {r['bytes']:,}B / {r['chars']:,}字 / {r['lines']}行"
                  f"（見出し{r['headings']}・箇条書き{r['bullets']}）")
            print(f"  最長行 {r['longest_line_chars']:,}字 / 箇条書き中央値 {r['median_bullet_chars']}字"
                  f" / 300字超 {r['bullets_over_300']}件 / 段落級(600字超) {r['paragraph_bullets']}件")
            print(f"  ポインタを含む箇条書き {r['pointer_bullet_ratio']:.0%} / 日付言及 {r['date_mentions']}件")
            print(f"  判定: {r['verdict']}" + (f"（{'; '.join(r['reasons'])}）" if r["reasons"] else ""))
    return 1 if (seat_opens and args.check) else 0


if __name__ == "__main__":
    sys.exit(main())
