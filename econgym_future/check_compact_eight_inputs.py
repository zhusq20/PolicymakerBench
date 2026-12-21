"""Compare every saved opening message across models and audit provider settings."""
from concurrent.futures import ThreadPoolExecutor
from collections import defaultdict
from pathlib import Path
import gzip
import hashlib
import json

OUT = Path(__file__).resolve().parent/'compact_eight_results'


def load(path):
    return json.loads(path.read_bytes())


def check(job):
    model = job['model']
    path = OUT/'runs'/model/job['case']
    config = design['models'][model]
    ids = []
    first = None
    for q in range(1, 7):
        folder = path/f'q{q:02d}'
        req = json.loads(gzip.decompress((folder/'request.json.gz').read_bytes()))
        answer = load(folder/'answer.json')
        assert req['config'] == config and answer['served'] == config['model']
        ids.append(answer['response_id'])
        messages = req['messages']
        assert len(messages) == 2 and [m['role'] for m in messages] == ['system','user']
        if q == 1:
            first = hashlib.sha256(json.dumps(messages,sort_keys=True).encode()).hexdigest()
        body = req['native_body']
        assert body['tools'] == [] and not {'temperature','top_p','topP'}.intersection(body)
        provider = config['provider']
        if provider == 'antigravity':
            generation = body['generationConfig']
            assert generation['maxOutputTokens'] == 4096
            assert generation['thinkingConfig']['thinkingLevel'] == 'MEDIUM'
            assert not {'temperature','topP'}.intersection(generation)
        else:
            assert body['model'] == answer['served']
            if provider == 'codex':
                assert body['max_output_tokens'] == 4096 and body['reasoning']['effort'] == 'medium'
                assert body['prompt_cache_key'] == answer['returned_prompt_cache_key']
            else:
                assert body['max_tokens'] == 4096 and body['output_config']['effort'] == 'medium'
    return job['case'], first, ids


if __name__ == '__main__':
    design = load(OUT/'design.json')
    assert load(OUT/'status.json')['status'] == 'complete'
    openings = defaultdict(list)
    responses = set()
    with ThreadPoolExecutor(8) as pool:
        for i,(case, first, ids) in enumerate(pool.map(check,design['jobs']),1):
            openings[case].append(first)
            responses.update(ids)
            if i%40 == 0:
                print('Checked',i,'trajectories',flush=True)
    assert len(responses) == 1920 and len(openings) == 40
    assert all(len(v) == 8 and len(set(v)) == 1 for v in openings.values())
    summary = dict(status='pass', distinct_responses=len(responses), matched_first_messages=40,
                   models_per_case=8, tools_enabled=False, effort='medium', max_output_tokens=4096,
                   opening_message_sha256={case:v[0] for case,v in sorted(openings.items())})
    (OUT/'input_check.json').write_text(json.dumps(summary,indent=2)+'\n')
