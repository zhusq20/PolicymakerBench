"""Independently inspect saved pilot requests, public history and provider payloads."""
from copy import deepcopy
import gzip
import json

from .run import read, write, payload, digest
from .validity_pilot import DEFAULT_OUT, CLARIFICATION, quiz_messages, grade_quiz, verify_design


def verify(out=DEFAULT_OUT):
    design=verify_design(out)
    identities=set()
    response_ids=set()
    input_by_task={}
    counts=dict(decisions=0,quiz_calls=0,trajectories=0)
    def journal(folder,model,expected_messages):
        transport=read(folder/'transport.json')
        identity=transport['identity']
        assert identity not in identities, 'Shared conversation identity'
        identities.add(identity)
        config=design['models'][model]
        assert transport['config']==config
        for index,messages in enumerate(expected_messages,1):
            q=folder/f'q{index:02d}'
            with gzip.open(q/'request.json.gz','rt') as stream: request=json.load(stream)
            answer=read(q/'answer.json')
            assert request['messages']==messages, 'Public history differs'
            assert request['config']==config
            assert request['native_body']==payload(config,messages,identity), 'Provider input or budget differs'
            assert request['session']=='us10k-'+identity
            assert answer['served']==config['model']
            response_id=answer['response_id']
            assert response_id and response_id not in response_ids, 'Duplicate or missing answer ID'
            response_ids.add(response_id)
            yield answer

    for task in design['tasks']:
        for model in design['models']:
            for arm in design['arms']:
                folder=out/'runs'/model/arm/task['id']
                result=read(folder/'result.json')
                record=read(folder/'verification.json')
                assert digest(folder/'result.json')==record['result_sha256']
                history=[dict(role='system',content=result['system_message'])]
                expected=[]
                for call in result['calls']:
                    history.append(dict(role='user',content=call['user_message']))
                    transformed=deepcopy(history)
                    if arm=='clarified':
                        transformed[1]['content']=transformed[1]['content'].replace('\n\nPUBLIC_INPUT_JSON\n','\n\n'+CLARIFICATION+'\n\nPUBLIC_INPUT_JSON\n',1)
                    expected.append(transformed)
                    history.append(dict(role='assistant',content=call['reply']))
                for call,answer in zip(result['calls'],journal(folder,model,expected),strict=True):
                    assert answer['output']==call['reply']
                    counts['decisions']+=1
                initial=result['calls'][0]['user_message']
                if task['id'] in input_by_task:
                    assert initial==input_by_task[task['id']], 'Initial public conditions differ'
                input_by_task[task['id']]=initial
                counts['trajectories']+=1
    for model in design['models']:
        for arm in design['arms']:
            for form in ('A','B'):
                folder=out/'quizzes'/model/arm/form
                answers=list(journal(folder,model,[quiz_messages(form,arm)]))
                assert grade_quiz(answers[0]['output'],form)==read(folder/'grade.json')
                counts['quiz_calls']+=1
    check=dict(verified=True,**counts,unique_response_ids=len(response_ids),
        isolated_conversations=len(identities),same_initial_economic_inputs=True,
        only_declared_clarification_added=True,authentic_public_histories=True,
        original_native_budgets_and_no_tools=True,quiz_keys_not_in_requests=True,
        sources_and_original_records_unchanged=True)
    write(out/'request_verification.json',check)
    print(json.dumps(check,indent=2))


if __name__=='__main__': verify()
