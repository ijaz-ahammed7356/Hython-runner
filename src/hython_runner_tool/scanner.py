"""Scan the Shots folder structure and return sequences, shots, characters (optional), and versions."""
from pathlib import Path
from typing import Dict, List, Optional


def scan_shots_root(shots_root: str) -> Dict[str, Dict]:
    """Scan root like Q:/METAL/projects/Kantara/Production/Shots

    Returns a dict:
    { sequence: { 'shots': { shot: { 'characters': [..] or None, 'versions': [..] } } } }
    """
    root = Path(shots_root)
    results = {}
    if not root.exists():
        return results

    for seq_dir in sorted([p for p in root.iterdir() if p.is_dir()]):
        seq_name = seq_dir.name
        results[seq_name] = {'shots': {}}
        for shot_dir in sorted([p for p in seq_dir.iterdir() if p.is_dir()]):
            shot_name = shot_dir.name
            # Expected publish/animation inside shot_dir
            anim_dir = shot_dir / 'publish' / 'animation'
            shot_info = {'characters': None, 'versions': []}
            if not anim_dir.exists():
                results[seq_name]['shots'][shot_name] = shot_info
                continue

            # Look for subfolders inside animation
            entries = [p for p in anim_dir.iterdir() if p.is_dir()]
            if not entries:
                results[seq_name]['shots'][shot_name] = shot_info
                continue

            # If entries contain folders with names like v001, treat as no-character case
            version_dirs = [p for p in entries if p.name.lower().startswith('v')]
            if version_dirs:
                shot_info['versions'] = sorted([p.name for p in version_dirs])
                shot_info['characters'] = None
            else:
                # Character folders expected
                char_map = {}
                for char_dir in sorted(entries):
                    versions = sorted([p.name for p in char_dir.iterdir() if p.is_dir() and p.name.lower().startswith('v')])
                    char_map[char_dir.name] = versions
                shot_info['characters'] = char_map
            results[seq_name]['shots'][shot_name] = shot_info

    return results
