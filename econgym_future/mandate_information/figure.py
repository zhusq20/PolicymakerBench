"""Paired decisions and welfare in the five locked conditions."""
from pathlib import Path
import json,matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
from matplotlib.colors import LinearSegmentedColormap
import numpy as np
HERE=Path(__file__).resolve().parent
stats=json.loads((HERE/'verdict.json').read_text())['stats']
models=['gpt','haiku55','gemini']
arms=['N','D','D+','T','T+']
labels=['No outcomes','Other households, halves','Other households, + mean',
        'Evaluated households, halves','Evaluated households, + mean']
fields=['correct','switch_correct','loss']
titles=['A   Both choices optimal','B   When policies must differ','C   Target gain forgone']
sub=['Pairs passed out of 32','Pairs passed out of '+str(stats['gpt']['T']['switch_n']),
     'Mean percentage points lost']
plt.rcParams.update({'font.family':'DejaVu Sans','pdf.fonttype':42,'text.color':'#172d3c',
                     'xtick.color':'#314b5c','ytick.color':'#314b5c','font.size':9})
fig,axes=plt.subplots(1,3,figsize=(10.55,3.45))
fig.subplots_adjust(left=.243,right=.988,top=.675,bottom=.19,wspace=.14)
for i,ax in enumerate(axes):
    values=np.array([[stats[m][a][fields[i]] for m in models] for a in arms])
    vmax=[32,stats['gpt']['T']['switch_n'],max(1,values.max())][i]
    colors=['#f2f6f7','#aecfce','#075b62'] if i<2 else ['#fbf4ea','#efb188','#9e3820']
    ax.imshow(values,aspect='auto',cmap=LinearSegmentedColormap.from_list('shade',colors),vmin=0,vmax=vmax)
    ax.set_xticks(range(3),['Astra','Haiku','Gemini'])
    ax.set_yticks(range(5),labels if i==0 else ['']*5)
    ax.tick_params(length=0,pad=5)
    ax.xaxis.tick_top()
    ax.text(0,1.47,titles[i],transform=ax.transAxes,fontsize=10.5,weight='bold')
    ax.text(0,1.31,sub[i],transform=ax.transAxes,color='#4c6272')
    for (y,x),v in np.ndenumerate(values):
        label=str(int(v)) if i<2 else ('<0.01' if 0<v<.005 else f'{v:.2f}')
        ax.text(x,y,label,ha='center',va='center',weight='bold' if v==vmax else 'normal',
                color='white' if v/vmax>.77 else '#172d3c',fontsize=10)
    for y in range(4):ax.axhline(y+.5,c='white',lw=3 if y in [0,2] else 1)
    for x in range(2):ax.axvline(x+.5,c='white',lw=1)
    for s in ax.spines.values():s.set_visible(False)
fig.text(.013,.043,'Halves show periods 1–30 and 31–60. The + mean rows also show their arithmetic mean. Darker teal marks more pairs solved. Darker orange marks larger losses.',fontsize=8.5,color='#425b68')
for ext in ['pdf','png']:
    fig.savefig(HERE/('information.'+ext),dpi=180,bbox_inches='tight',pad_inches=.09)
