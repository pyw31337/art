#!/usr/bin/env python3
"""고장 난 외장하드 볼트를 건너뛰는지 확인 — python3 tests/test_vault_health.py"""
import os
import sys
import tempfile
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from lib import vault  # noqa: E402

with tempfile.TemporaryDirectory() as t:
    home, ok, bad = Path(t) / "home", Path(t) / "ok", Path(t) / "bad"
    for d in (home, ok, bad):
        d.mkdir()
    real = vault._missing_entries
    env = {k: v for k, v in os.environ.items() if not k.startswith("LETSART")}
    with mock.patch.object(vault.platform, "system", return_value="Darwin"), \
         mock.patch.object(vault, "ensure_vault_image", return_value=None), \
         mock.patch.object(vault.Path, "home", return_value=home), \
         mock.patch.object(vault, "_missing_entries", side_effect=lambda d: 36 if d == bad else 0), \
         mock.patch.dict(os.environ, env, clear=True):
        assert vault.find_vault(str(ok), node="imac") == ok
        assert (ok / "thumbs").is_dir() and not vault.PROBLEMS

        got = vault.find_vault(str(bad), node="imac")
        assert got != bad and home in got.parents, "고장 난 볼트 대신 로컬 스테이징을 써야 한다"
        assert not any(bad.iterdir()), "고장 난 볼트에는 아무것도 쓰지 않는다"
        assert len(vault.PROBLEMS) == 1 and "36개" in vault.PROBLEMS[0]

    # 폴더를 만들 수 없는 경우(집 아이맥에서 실제로 난 오류)도 예외로 죽지 않고 이유를 돌려준다
    with mock.patch.object(vault.Path, "mkdir", side_effect=FileNotFoundError(2, "No such file")):
        assert "읽기·쓰기 오류" in vault.vault_problem(ok)

    class St:  # 링크 수를 세지 않는 파일시스템(exFAT)은 판단하지 않는다
        st_nlink = 1
    with mock.patch.object(vault.Path, "stat", return_value=St()):
        assert real(ok) == 0
print("고장 난 볼트 감지 테스트 통과")
