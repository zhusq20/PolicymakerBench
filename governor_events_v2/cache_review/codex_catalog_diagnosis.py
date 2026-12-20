"""Read-only audit of the Codex proxy's model catalog and startup policy."""

from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
from pathlib import Path
import urllib.request
import yaml

from .. import cli_proxy_client as client
from . import append_probe as p
from . import claude_proxy_layout_continue as previous

OUT = p.HERE / "codex_catalog_diagnosis"
CONFIG = Path('/mnt/disk2_from_server2/siqizhu4/offpolicy-exp/config/codex-cpa.yaml')
TARGET = 'gpt-6.3-astra'
URLS = [
    'https://raw.githubusercontent.com/router-for-me/models/refs/heads/main/models.json',
    'https://raw.githubusercontent.com/router-for-me/models/refs/heads/main/codex_client_models.json',
]


def fetch_catalog(url):
    result = dict(url=url)
    try:
        with urllib.request.urlopen(url, timeout=25) as response:
            data = response.read(8 * 1024 * 1024 + 1)
            assert len(data) <= 8 * 1024 * 1024
            result.update(http_status=response.status, bytes=len(data), sha256=hashlib.sha256(data).hexdigest())
        body = json.loads(data)
        if url.endswith('/codex_client_models.json'):
            result['target_present'] = any(m.get('slug') == TARGET for m in body['models'])
            result['model_count'] = len(body['models'])
        else:
            result['target_in_codex_tiers'] = {k:any(m.get('id') == TARGET for m in v) for k,v in body.items() if k.startswith('codex-')}
    except Exception as exc:
        result.update(error_type=type(exc).__name__, http_status=getattr(exc, 'code', None))
    return result


def main():
    previous.check()
    assert not (OUT/'observations.json').exists(), 'Preserve the recorded diagnosis'
    config_hash=p.fingerprint(CONFIG)
    config=yaml.safe_load(CONFIG.read_text())
    process=None
    for cmdline in Path('/proc').glob('[0-9]*/cmdline'):
        try:
            args=[part.decode() for part in cmdline.read_bytes().split(b'\0') if part]
            if not args or 'cli-proxy' not in args[0] or str(CONFIG) not in args:continue
            process=dict(pid=int(cmdline.parent.name),executable=str((cmdline.parent/'exe').readlink()),
                         local_model_flag=any(a in ('-local-model','--local-model') for a in args),
                         config=str(CONFIG))
        except (OSError,UnicodeError):continue
    assert process and process['local_model_flag']
    available=[m['id'] for m in client.models('codex')]
    with ThreadPoolExecutor(max_workers=2) as pool:
        remote=list(pool.map(fetch_catalog,URLS))
    logs=Path('/home/siqizhu4/.apiopt/codex-oauth/logs')
    matching=[]
    for path in sorted(logs.glob('*responses*.log'),key=lambda f:f.stat().st_mtime,reverse=True)[:15]:
        text=path.read_text(errors='replace')
        if TARGET in text and 'model_not_found' in text:
            matching.append(dict(path=str(path),sha256=p.fingerprint(path),upstream_attempts=text.count('=== API REQUEST ')))
    assert matching and all(item['upstream_attempts']==0 for item in matching)
    assert TARGET not in available
    assert not config.get('models') and not config.get('oauth-model-alias') and not config.get('oauth-excluded-models')
    assert not config.get('oauth',{}).get('providers')
    prior=p.read(p.HERE/'proxy_route_checks/codex/request.json')
    assert prior['body']['model']==TARGET
    result=dict(checked=p.now(),target=TARGET,process=process,
                model_catalog_override=config.get('models'),oauth_provider_override=config.get('oauth',{}).get('providers'),
                route_model_aliases=config.get('oauth-model-alias'),excluded_models=config.get('oauth-excluded-models'),
                live_advertised_models=available,target_advertised=False,
                remote_catalogs_from_proxy_host=remote,previous_rejected_requests=matching,
                config_sha256=config_hash,config_changed=False,proxy_restarted=False,
                inference_calls_this_check=0,requested_model_changed=False,
                formal_files_and_previous_results_unchanged=True,excluded_from_governance=True)
    assert p.fingerprint(CONFIG)==config_hash
    previous.check()
    p.write(OUT/'observations.json',result)
    print(json.dumps(result,ensure_ascii=False,indent=2))


if __name__=='__main__':main()
