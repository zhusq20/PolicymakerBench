"""Plot observed, matched cases only. Never plot a fallback as an actual decision."""
from evaluate import load,D
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
from matplotlib.ticker import PercentFormatter,MaxNLocator
from matplotlib.lines import Line2D
import numpy as np

data=load('comparison.json')['expanded']['matched']
models=['gpt','haiku55','gemini']
stats=[data[m]['both']['stats'] for m in models]
labels=['Astra','Haiku','Gemini']
ink,muted,grid='#152c3e','#516577','#d8e0e6'
teal,rust,blue,gold='#00776f','#b74524','#356193','#946014'
plt.rcParams.update({'font.family':'DejaVu Sans','pdf.fonttype':42,'text.color':ink,
    'xtick.color':muted,'ytick.color':ink,'font.size':9,'axes.spines.top':False,
    'axes.spines.right':False,'axes.spines.left':False,'axes.spines.bottom':False})
fig,(ax,bx)=plt.subplots(1,2,figsize=(10,3.55),gridspec_kw={'width_ratios':[1,1.1]})
fig.subplots_adjust(left=.135,right=.968,bottom=.24,top=.73,wspace=.23)
for i,(a,title) in enumerate([(ax,'A   Free choice with own forecasts'),(bx,'B   Consumption gain forgone')]):
    a.text(0,1.28,title,fontsize=11,weight='bold',transform=a.transAxes)
    a.set_axisbelow(True)
    a.grid(axis='x',color=grid,linewidth=.65)
    a.set_ylim(-.45,2.48)
    a.set_yticks([2,1,0],[f"{labels[j]}   {s['S']['n']}/64" for j,s in enumerate(stats)] if i==0 else ['', '', ''])
    a.tick_params(axis='both',length=0,pad=6)
ax.set_xlim(0,1.12)
ax.set_xticks([0,.25,.5,.75,1])
ax.xaxis.set_major_formatter(PercentFormatter(1))
for j,s in enumerate(stats):
    for name,metric,color,dy in [('Matches forecast','agree',teal,.145),('Actually optimal','correct',rust,-.145)]:
        x,y=s['S'][metric]/s['S']['n'],2-j+dy
        ax.barh(y,x,height=.218,color=color,label=name if j==0 else None)
        ax.text(x+.018,y,str(s['S'][metric]),fontsize=9,va='center',color=color,weight='bold')
ax.legend(frameon=False,loc='lower left',bbox_to_anchor=(-.025,1.015),ncol=2,
          handlelength=1.3,handletextpad=.45,columnspacing=1.2,borderaxespad=0)
maximum=max(s[a]['loss'] for s in stats for a in 'BSFO')
bx.set_xlim(0,maximum*1.18)
bx.xaxis.set_major_locator(MaxNLocator(5))
for j,s in enumerate(stats):
    for a,label,color,dy in zip('BSFO',['No table','Own, free','Own, fixed','True, fixed'],[blue,rust,gold,teal],[.30,.1,-.1,-.30]):
        x,y=s[a]['loss'],2-j+dy
        bx.barh(y,x,height=.145,color=color,label=label if j==0 else None)
        bx.text(x+maximum*.019,y,(f'{x:.3f}' if 0<x<.01 else f'{x:.2f}'),va='center',color=color,fontsize=8.3)
bx.legend(frameon=False,loc='lower left',bbox_to_anchor=(-.02,1.015),ncol=4,
          handlelength=.9,handletextpad=.36,columnspacing=.92,borderaxespad=0,fontsize=8.3)
fig.text(.135,.094,'Labels give counts. Row totals show usable decisions out of 64.',fontsize=8.3,color=muted)
fig.text(.565,.094,'Mean percentage points lost relative to the best policy.',fontsize=8.3,color=muted)
fig.text(.135,.023,'Forecast limit of 16,384 tokens. Each row uses the same economies across conditions. Fixed means the displayed numbers must be used as given.',fontsize=8.3,color=muted)
for ext in ('png','pdf'):
    fig.savefig(D/('forecast.'+ext),dpi=180,bbox_inches='tight',pad_inches=.08)
