"""Post-lock output-only correction: an unprobed first row lacks two order fields."""
import csv,sys
import scoring
from scoring import D

def write_rows(name,rows):
    columns=list(dict.fromkeys(k for row in rows for k in row))
    with (D/name).open('w') as f:
        writer=csv.DictWriter(f,fieldnames=columns)
        writer.writeheader()
        writer.writerows(rows)

if __name__=='__main__':
    scoring.csvout=write_rows
    if '--full' in sys.argv:
        import full_sample
        full_sample.load_full=scoring.load('full/answers.json')
        full_sample.score()
    else:scoring.main()
