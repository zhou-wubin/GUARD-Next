"""Deploy the validated V3.3 candidate with a code rollback on health failure.

Run on the existing server with its Python environment. Requires the independently
created, verified backup. Does not change the database, secrets, firewall, TLS,
Nginx configuration, worker service or account entitlements.
"""
from datetime import datetime, timezone
from pathlib import Path
import hashlib
import http.client
import json
import os
import re
import stat
import subprocess
import tarfile
import tempfile
import time

RELEASE='89a21b5bfc2d506e53a433412b6456fbc9c9a1ca'
live=Path('/home/admin/guard-release-20261207/GUARD-Next-main')
candidate=Path('/home/admin/guard-v33-candidate-20261213')
backup=Path('/home/admin/guard-backup-v33-20261213')
archive=Path('/home/admin/guard-v33-source-89a21b5.tar.gz')
receipt=live/'data/v33-deployment.json'
assert not receipt.exists(), 'A release receipt already exists; inspect it before another deployment.'
assert (backup/'RESTORE_VERIFIED').is_file(), 'Verified backup is required.'
validation=json.loads((candidate/'v33-validation.json').read_text())
assert validation['commit']==RELEASE and validation['tests_passed'] is True
test_result=Path('/home/admin/guard-v33-final-tests-20261213.txt').read_text()
assert re.search(r'214 passed, 2 skipped',test_result) and 'FAILED ' not in test_result

manifest=json.loads((backup/'source-manifest.json').read_text())
for name,digest in manifest.items():
    assert hashlib.sha256((live/name).read_bytes()).hexdigest()==digest, 'Live source changed: '+name

files={}
with tarfile.open(archive) as bundle:
    for member in bundle.getmembers():
        parts=member.name.split('/',1)
        if len(parts)!=2 or not member.isfile():continue
        name=parts[1]
        if name=='web/assets/views/radar-v33.js':continue
        if not name.startswith(('web/','qianshao/')) or Path(name).suffix not in {'.py','.js','.css','.html'}:continue
        path=candidate/name
        expected=bundle.extractfile(member).read()
        assert path.is_file() and path.read_bytes()==expected, 'Candidate differs from tested source: '+name
        target=live/name
        if not target.is_file() or target.read_bytes()!=expected:files[name]=expected
assert len(files)==19, f'Unexpected change count: {len(files)}'


def install(name,body):
    target=live/name
    original=target.stat() if target.exists() else target.parent.stat()
    mode=stat.S_IMODE(original.st_mode) if target.exists() else 0o644
    fd,temp=tempfile.mkstemp(prefix='.guard-v33-',dir=target.parent)
    try:
        with os.fdopen(fd,'wb') as handle:
            handle.write(body);handle.flush();os.fsync(handle.fileno())
        os.chmod(temp,mode);os.chown(temp,original.st_uid,original.st_gid)
        os.replace(temp,target)
    finally:
        if os.path.exists(temp):os.unlink(temp)


def get(path):
    connection=http.client.HTTPConnection('127.0.0.1',8765,timeout=5)
    try:
        connection.request('GET',path)
        response=connection.getresponse()
        return response.status,response.read()
    finally:connection.close()


def restart_and_check():
    subprocess.run(['systemctl','restart','guard-web'],check=True,timeout=30)
    for _ in range(25):
        try:
            status,body=get('/healthz')
            if status==200 and json.loads(body).get('ok') is True:break
        except (OSError,ValueError):pass
        time.sleep(0.4)
    else:raise RuntimeError('Application health check failed')


changed=[]
try:
    for name,body in files.items():install(name,body);changed.append(name)
    restart_and_check()
    checks={}
    for path in ['/about','/member','/assets/v33.css','/assets/v33-theme.js']:
        status,body=get(path);assert status==200,(path,status)
        if path in {'/about','/member'}:assert b'/assets/v33.css' in body and b'/assets/v33-theme.js' in body
        checks[path]=status
    for path in ['/api/member/overview','/api/radar','/api/admin/overview']:
        status,_=get(path);assert status==401,(path,status);checks[path]=status
    data={'release_commit':RELEASE,'deployed_at':datetime.now(timezone.utc).isoformat(),
          'changed_files':list(files),'tests':'214 passed, 2 skipped','smoke':checks,
          'database_migration':False,'browser_visual_verified':False}
    receipt.write_text(json.dumps(data,ensure_ascii=False,indent=2))
    os.chmod(receipt,0o600)
    (backup/'deployment-receipt.json').write_text(receipt.read_text())
    print(json.dumps(data,ensure_ascii=False))
except Exception:
    for name in reversed(changed):
        previous=backup/name
        if previous.is_file():install(name,previous.read_bytes())
    restart_and_check()
    print('Previous application code restored; the database was not replaced.')
    raise
