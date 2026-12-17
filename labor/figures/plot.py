from pathlib import Path
from datetime import datetime
import csv
import matplotlib as mpl
mpl.use("Agg")
import matplotlib.pyplot as plt
import matplotlib.dates as dates

here = Path(__file__).resolve().parent
with (here.parent / 'results/duration_test.csv').open() as f:
    rows = list(csv.DictReader(f))
x = [datetime.strptime(r['month'],'%Y-%m') for r in rows]
mpl.rcParams.update({'font.size':9, 'pdf.fonttype':42, 'axes.spines.right':False,
                     'axes.spines.top':False, 'axes.spines.left':False,
                     'axes.spines.bottom':False, 'font.family':'DejaVu Sans'})
fig, ax = plt.subplots(figsize=(6.55,2.65))
fig.subplots_adjust(left=.095, bottom=.21,right=.99,top=.85)
for key,label,color,style,lw in [('reported','CPS, 27+ weeks','#152b42','-',1.4),
        ('duration','Duration-dependent','#c35412','-',1.35),
        ('homogeneous','Equal exit rates','#187d74','--',1.4)]:
    ax.plot(x,[float(r[key]) for r in rows],label=label, color=color,ls=style,lw=lw)
ax.set_ylabel('Long-term share of\nunemployment (%)')
ax.set_xlabel('Target month')
ax.set_yticks(range(0,51,10))
ax.set_ylim(0,52)
ax.set_xlim(datetime(2007,10,1),datetime(2025,12,1))
ax.xaxis.set_major_locator(dates.YearLocator(2))
ax.xaxis.set_major_formatter(dates.DateFormatter('%Y'))
ax.tick_params(length=0,pad=4)
ax.grid(axis='y',color='#d5dde3',lw=.6)
ax.set_axisbelow(True)
ax.legend(loc='lower center',bbox_to_anchor=(.5,1.0),ncol=3,frameon=False,
          columnspacing=1.4,handlelength=2.4,handletextpad=.5,borderaxespad=0)
for suffix in ['pdf','png']:
    fig.savefig(here / ('duration.'+suffix),dpi=180)
