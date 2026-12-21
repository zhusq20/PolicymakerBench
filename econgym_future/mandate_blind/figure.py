"""Render only measured outcomes, labeling the denominator of each panel."""
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
from matplotlib.ticker import PercentFormatter
from matplotlib.patches import Patch
from scoring import D,load,MODELS
plt.rcParams.update({'font.family':'DejaVu Sans','pdf.fonttype':42,'font.size':9,
    'axes.spines.top':False,'axes.spines.right':False,'axes.spines.left':False,'axes.spines.bottom':False,
    'xtick.color':'#415364','ytick.color':'#19364a','text.color':'#132d3c'})
s=load('full/verdict.json')['stats']
ink='#19364a'
colors=['#1c8077','#b13f28','#3868a1','#e5a344','#9186b5','#c5ced6']
labels=['Wrong forecast','Choice conflict','Two plans help','Choice changed','Forecast unstable','Other or unresolved']
keys=['forecast','decision','recovered','unstable_choice','unstable_forecast']
fig,(left,right)=plt.subplots(1,2,figsize=(11,3.9),gridspec_kw={'width_ratios':[1,1.52]})
fig.subplots_adjust(left=.057,right=.98,top=.765,bottom=.305,wspace=.36)
for ax,title,sub in [(left,'A   When is loss incurred?','Share of total loss by original decision round'),
        (right,'B   What do blind comparisons support?','Share of each row’s total loss, including unresolved cases')]:
    ax.text(0,1.32,title,fontsize=11,weight='bold',transform=ax.transAxes)
    ax.text(0,1.14,sub,color='#475f70',transform=ax.transAxes)
    ax.tick_params(length=0,pad=5)
    ax.set_axisbelow(True)
vals=[s[str(i)]['loss_sum']/s['pool']['loss_sum'] for i in range(1,7)]
left.set_ylim(0,max(vals)*1.22)
left.set_yticks([0,.1,.2,.3])
left.yaxis.set_major_formatter(PercentFormatter(1))
left.grid(axis='y',color='#e2e8ee')
left.set_xticks(range(1,7))
for i,v in enumerate(vals,1):
    left.bar(i,v,width=.72,color=ink if i in (3,4) else '#7998ab')
    left.text(i,v+.012,f'{100*v:.1f}',ha='center',fontsize=9)
right.set_xlim(0,1)
right.set_ylim(-.6,3.6)
right.set_yticks([3,2,1,0],['Astra','Haiku','Gemini','All models'])
right.set_xticks([0,.25,.5,.75,1])
right.xaxis.set_major_formatter(PercentFormatter(1))
for i,m in enumerate(MODELS+['pool']):
    row=s[m]['shares']
    widths=[row[k] for k in keys]
    x=0
    for j,w in enumerate(widths+[1-sum(widths)]):
        right.barh(3-i,w,left=x,height=.67,color=colors[j],edgecolor='white',linewidth=.55)
        if w>=.062:
            right.text(x+w/2,3-i,f'{w*100:.1f}',va='center',ha='center',color='white' if j<3 else '#10232d',fontsize=8.5)
        x+=w
fig.legend(handles=[Patch(facecolor=c,label=l) for c,l in zip(colors,labels)],loc='lower center',
           ncol=6,frameon=False,bbox_to_anchor=(.5,.099),fontsize=8.6,handlelength=1.2,handletextpad=.45,columnspacing=1.5)
fig.text(.02,.044,'All 192 original trajectories. Loss is the decline in the best remaining 60-period score after each action. No decision prompt shows a forecast or future outcome.',fontsize=8.5,color='#425968')
for ext in ['png','pdf']:fig.savefig(D/('blind.'+ext),dpi=170,bbox_inches='tight',pad_inches=.12)
