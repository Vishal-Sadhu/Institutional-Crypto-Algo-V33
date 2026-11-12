"""Read-only recovery inventory; never copy session messages or credentials to Git."""
from __future__ import annotations
import hashlib
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / 'tmp' / 'recovery'

def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()

def main():
    OUT.mkdir(parents=True, exist_ok=True)
    checkpoints = []
    for manifest in Path('D:/V33_Phase5_Recovery_Copies').glob('*/sha256.json'):
        for rel, expected in json.loads(manifest.read_text(encoding='utf-8-sig')).items():
            p = manifest.parent / rel
            checkpoints.append(dict(source=str(p), relative=rel, expected=expected,
                                    actual=sha(p), verified=sha(p) == expected,
                                    current=sha(ROOT / rel) if (ROOT / rel).is_file() else None))
    patches = []
    for session in Path('D:/V33_Codex_Old_Home_Backup/sessions').rglob('*.jsonl'):
        for line_no, line in enumerate(session.open(encoding='utf-8'), 1):
            record = json.loads(line)
            p = record.get('payload', {})
            args = p.get('arguments', p.get('input', ''))
            if not isinstance(args, str):
                continue
            # Extract tool patch payloads only; no raw transcript is retained.
            if '*** Begin Patch' in args:
                try:
                    decoded = json.loads(args)
                    if isinstance(decoded, dict):
                        args = decoded.get('patch', decoded.get('input', args))
                except (ValueError, TypeError):
                    pass
                match = re.search(r'apply_patch\(("(?:[^"\\]|\\.)*")\)', args)
                if match:
                    args = json.loads(match.group(1))
                if not args.startswith('*** Begin Patch'):
                    continue
                targets = re.findall(r'\*\*\* (?:Add|Update|Delete) File: (.+)', args)
                name = f'patch_{line_no}.txt'
                (OUT / name).write_text(args, encoding='utf-8')
                patches.append(dict(line=line_no, name=p.get('name'), targets=targets, patch=name))
    (OUT / 'inventory.json').write_text(json.dumps(dict(checkpoints=checkpoints, patches=patches), indent=2), encoding='utf-8')
    print(json.dumps(dict(checkpoint_files=len(checkpoints), verified=sum(x['verified'] for x in checkpoints), patches=patches), indent=2))

if __name__ == '__main__':
    main()
