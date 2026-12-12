import pathlib

E = pathlib.Path('.')
TARGET = E / 'assets/app/lets-auth.css'
assert TARGET.exists(), 'target missing'
size = TARGET.stat().st_size
assert 20000 <= size <= 80000, size

refs = []
for p in E.rglob('*'):
    if not p.is_file() or p == TARGET or '.git' in p.parts:
        continue
    if str(p) in {'scripts/_ds_transform.py', '.github/workflows/_ds-transform.yml', 'assets/app/lets-auth.js', 'assets/app/lets-extras.css'}:
        continue
    if p.suffix.lower() not in {'.html', '.js', '.css', '.json', '.md', '.py', '.yml', '.yaml', '.txt'}:
        continue
    try:
        if 'lets-auth.css' in p.read_text(errors='ignore'):
            refs.append(str(p))
    except OSError:
        pass
assert not refs, f'still referenced: {refs}'
TARGET.unlink()
assert pathlib.Path('assets/app/lets-auth.js').exists(), 'js copy missing'
pathlib.Path('assets/app/lets-auth.js').unlink()
print('deleted assets/app/lets-auth.css', size, 'bytes; references 0')
