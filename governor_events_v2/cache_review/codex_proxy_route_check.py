"""One isolated availability check for the unchanged benchmark Codex model."""

import json

from .. import cli_proxy_client as client
from . import append_probe as p


def main():
    out=p.HERE/'proxy_route_checks/codex'
    assert not (out/'request.json').exists(), 'Do not replay this one-call check'
    body=dict(model='gpt-6.3-astra', instructions='You are a helpful assistant.',
              input=[{'role':'user','content':[{'type':'input_text','text':'Reply with exactly OK.'}]}],
              reasoning={'effort':'medium'},max_output_tokens=64,store=False,stream=False)
    p.write(out/'request.json',dict(started=p.now(),body=body,excluded_from_governance=True))
    try:
        raw=client.request_native('codex',body,session_id='policymaker-codex-route-check')
        visible=client.visible_response('codex',raw)
        assert visible['model']=='gpt-6.3-astra'
        result=dict(completed=p.now(),success=True,**visible,excluded_from_governance=True)
    except Exception as exc:
        result=dict(completed=p.now(),success=False,error_type=type(exc).__name__,
                    status=getattr(exc,'status',None),detail=getattr(exc,'detail',str(exc)),excluded_from_governance=True)
    p.write(out/'result.json',result)
    print(json.dumps(result,ensure_ascii=False,indent=2))


if __name__=='__main__':main()
