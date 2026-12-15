import json, shutil
from pathlib import Path
arm = Path('data/hddt_render')
probe = arm / '_probe'
plan = json.loads((arm / 'RENDER_PLAN.json').read_text(encoding='utf-8'))
by_name = {Path(e['pdf']).name: e['pdf'] for e in plan['entries']}
n = 0
for pdf in sorted(probe.glob('*.pdf')):
    rel = by_name[pdf.name]
    src = arm / (rel + '.label.json')      # label next to the arm PDF, not the PDF
    dst = probe / (pdf.name + '.label.json')
    shutil.copy2(src, dst)
    obj = json.loads(dst.read_text(encoding='utf-8'))
    assert 'ground_truth' in obj
    n += 1
print('refreshed labels in probe:', n)
print('sample subtotal now:', json.loads((probe / 'C26TMB_12_052182002045_352f6d3d.pdf.label.json').read_text(encoding='utf-8'))['ground_truth']['tong_tien_chua_thue'])
