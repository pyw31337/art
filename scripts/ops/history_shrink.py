#!/usr/bin/env python3
"""히스토리에서 지정한 경로(빌드 산출물)를 없애는 일회성 정리 도구.

저장소가 너무 커져 GitHub 5GB 한도에 닿았을 때(2026-12-15 렛츠아트) 썼다.
빌드할 때마다 다시 만드는 산출물(`w/`, `data/v2/`)은 git 에 쌓아 둘 이유가 없어
모든 커밋의 트리에서 그 경로만 떼어 낸다. 코드·원장·보강 자료의 커밋 히스토리는 그대로 남는다.

  python3 scripts/ops/history_shrink.py --drop w --drop data/v2 --branch main --push

- 각 커밋의 **최상위 트리에서만** 경로를 떼고, 나머지 트리·blob 객체는 원래 sha 를 그대로 가리킨다
  (내용을 다시 쓰지 않으므로 빠르고, 저장소에도 새로 쌓이는 것이 거의 없다).
- 기본은 미리보기(--push 없이) — 새 커밋 수와 바뀐 최상위 트리만 확인한다.
- 푸시는 `--push` 로 직접 한다(force). 되돌리려면 푸시 전 sha 를 백업해 두고 그 ref 로 다시 force 하면 된다.
- 커밋 서명(gpgsig)은 다시 쓸 수 없으므로 빠진다.
"""
from __future__ import annotations

import argparse
import subprocess
import sys


def git(*args, inp=None, check=True):
    r = subprocess.run(["git", *args], input=inp, capture_output=True)
    if check and r.returncode != 0:
        sys.exit(f"git {' '.join(args)} 실패: {r.stderr.decode()[:400]}")
    return r.stdout


def tree_lines(sha: str) -> list[bytes]:
    return [ln for ln in git("cat-file", "-p", sha).split(b"\n") if ln]


def name_of(line: bytes) -> str:
    return line.split(b"\t", 1)[1].decode()


def mktree(lines: list[bytes]) -> str:
    return git("mktree", "--missing", inp=b"\n".join(lines) + b"\n").decode().strip()


def drop_from_tree(tree_sha: str, drops: list[str]) -> str:
    """drops: 최상위 이름 또는 '상위/하위' 경로 목록."""
    top = sorted({d.split("/")[0] for d in drops})
    nested: dict[str, list[str]] = {}
    for d in drops:
        if "/" in d:
            a, b = d.split("/", 1)
            nested.setdefault(a, []).append(b)

    lines = tree_lines(tree_sha)
    out = []
    for ln in lines:
        nm = name_of(ln)
        if nm in top and nm not in nested:
            continue  # 통째로 뺀다
        if nm in nested:
            sub = ln.split()[2].decode()
            fixed = drop_from_tree(sub, nested[nm])
            ln = ln.replace(sub.encode(), fixed.encode())
        out.append(ln)
    return mktree(out)


def parse_commit(raw: bytes):
    head, _, msg = raw.partition(b"\n\n")
    tree, parents, keep = None, [], []
    for ln in head.split(b"\n"):
        if ln.startswith(b" "):
            continue  # 이어지는 줄(gpgsig 등)은 버린다
        if ln.startswith(b"tree "):
            tree = ln[5:].decode()
        elif ln.startswith(b"parent "):
            parents.append(ln[7:].decode())
        elif ln.startswith((b"author ", b"committer ", b"encoding ")):
            keep.append(ln)
    return tree, parents, keep, msg


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--drop", action="append", required=True, help="없앨 경로 (예: w, data/v2)")
    ap.add_argument("--branch", default="main")
    ap.add_argument("--push", action="store_true", help="실제로 force push 한다")
    a = ap.parse_args()

    tip = git("rev-parse", a.branch).decode().strip()
    commits = git("rev-list", "--topo-order", "--reverse", a.branch).decode().split()
    print(f"커밋 {len(commits)}개 · 없앨 경로 {a.drop}", file=sys.stderr)
    mapping: dict[str, str] = {}
    for i, sha in enumerate(commits, 1):
        tree, parents, keep, msg = parse_commit(git("cat-file", "-p", sha))
        new_tree = drop_from_tree(tree, a.drop)
        body = [b"tree " + new_tree.encode()]
        body += [b"parent " + mapping.get(p, p).encode() for p in parents]
        body += keep
        text = b"\n".join(body) + b"\n\n" + msg
        mapping[sha] = git("hash-object", "-t", "commit", "-w", "--stdin", inp=text).decode().strip()
        if i % 200 == 0:
            print(f"  {i}/{len(commits)}", file=sys.stderr)

    new_tip = mapping[commits[-1]]
    git("update-ref", f"refs/heads/rewritten-{a.branch}", new_tip)
    print(f"rewritten {a.branch}: {tip[:8]} → {new_tip[:8]}  (백업 ref: refs/heads/rewritten-{a.branch})")
    print(f"(원래 sha 는 refs/heads/backup-{a.branch} 로 남겨 두세요: git update-ref refs/heads/backup-{a.branch} {tip})")
    if not a.push:
        print("미리보기만 했습니다. 실제로 바꾸려면 --push")
        return 0
    git("update-ref", f"refs/heads/backup-{a.branch}", tip)
    git("update-ref", f"refs/heads/{a.branch}", new_tip)
    out = git("push", "--force", "origin", f"refs/heads/{a.branch}:refs/heads/{a.branch}", check=False)
    print(out.decode()[-800:])
    return 0


if __name__ == "__main__":
    sys.exit(main())
