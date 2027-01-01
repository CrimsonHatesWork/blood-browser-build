"""Audit public source dependency surface of Chromium's adapter, no CDM binary."""
import argparse, collections, pathlib, re
p=argparse.ArgumentParser();p.add_argument('directory',type=pathlib.Path);p.add_argument('revision');a=p.parse_args()
assert re.fullmatch('[0-9a-f]{40}',a.revision)
files=['cdm_adapter.h','cdm_adapter.cc','cdm_module.h','cdm_module.cc','cdm_wrapper.h','supported_cdm_versions.h','supported_cdm_versions.cc']
print('Chromium source revision:',a.revision)
all_headers=set()
for name in files:
    path=a.directory/name
    code=path.read_text()
    assert 'Chromium Authors' in code, f'not expected upstream source: {name}'
    includes=set(re.findall(r'^\s*#\s*include\s*[<"]([^>"]+)[>"]',code,re.M))
    project={i for i in includes if '/' in i}
    all_headers |= project
    print(f'{name}: {len(project)} direct project includes')
counts=collections.Counter(v.split('/')[0] for v in all_headers)
for prefix,n in sorted(counts.items()):print(f'  {prefix}: {n} distinct headers')
assert 'base' in counts and 'media' in counts
print(f'PASS audited {len(all_headers)} distinct direct project dependencies; not a transitive closure or build estimate')
