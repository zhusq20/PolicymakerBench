"""Post-lock reporting corrections. Keep the pre-data scorer and all raw data intact."""
import evaluate as frozen

def summary(rows):
    result=frozen_summary(rows)
    # The category loop reused 'correct', losing successful overrides and hits without forecasts.
    result['correct_and_agree']=result['correct']
    result['correct']=sum(x['hit'] for x in rows)
    assert result['correct_and_agree']==sum(x['hit'] and x['agree'] for x in rows)
    return result

def out(name,rows):
    if name=='items.csv':
        # Only skipped rows in the collection record have this key.
        rows=[dict({'skipped':False},**r) for r in rows]
    frozen_out(name,rows)

frozen_summary=frozen.summary
frozen_out=frozen.out

if __name__=='__main__':
    frozen.summary=summary
    frozen.out=out
    frozen.evaluate()
