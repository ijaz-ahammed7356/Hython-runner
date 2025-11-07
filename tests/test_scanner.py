import tempfile
import os
from pathlib import Path

from hython_runner_tool.scanner import scan_shots_root


def create_structure(root: Path):
    # seq/shot/publish/animation/Character/v001
    seq = root / 'SQ001'
    shot = seq / 'sh010'
    v = shot / 'publish' / 'animation' / 'Bird' / 'v001'
    v.mkdir(parents=True)


def test_scan(tmp_path):
    create_structure(tmp_path)
    res = scan_shots_root(str(tmp_path))
    assert 'SQ001' in res
    assert 'sh010' in res['SQ001']['shots']
    info = res['SQ001']['shots']['sh010']
    assert 'characters' in info and 'Bird' in info['characters']
