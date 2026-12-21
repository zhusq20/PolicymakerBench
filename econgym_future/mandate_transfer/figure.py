"""Two-column ACL figure. Each small dot averages the two speeds within a population."""
from pathlib import Path
from statistics import mean
import csv
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
from matplotlib.lines import Line2D

ROOT=Path(__file__).resolve().parent
NAMES={'gpt':'GPT-6.3 Astra','haiku55':'Haiku 5.5','gemini':'Gemini 3 Flash'}
NAVY='#162E44'
TEAL='#006F70'
RUST='#A9441B'
PLUM='#62459A'
GREY='#526579'
LIGHT='#D6E0E6'

def draw(rows,path):
    plt.rcParams.update({'font.size':9,'text.color':NAVY,'axes.labelcolor':NAVY,
                         'xtick.color':GREY,'ytick.color':NAVY,'pdf.fonttype':42,'font.family':'DejaVu Sans'})
    fig,(left,right)=plt.subplots(1,2,figsize=(8.0,3.13),gridspec_kw={'width_ratios':[1,1.12]})
    fig.subplots_adjust(left=.143,right=.976,top=.71,bottom=.235,wspace=.20)
    fig.text(.012,.925,'A   Both mandates solved',fontsize=11,weight='bold')
    fig.text(.012,.835,'Best fixed policy for each group, out of 24 pairs',fontsize=8.6,color=GREY)
    fig.text(.539,.925,'B   Did the lower half benefit?',fontsize=11,weight='bold')
    fig.text(.539,.835,'Six decisions, lower-half mandate minus all-household mandate',fontsize=7.5,color=GREY)
    for ax in (left,right):
        for spine in ax.spines.values():spine.set_visible(False)
        ax.set_ylim(-.52,2.52)
        ax.tick_params(length=0,pad=4)
        ax.grid(axis='x',color=LIGHT,lw=.6)
        ax.set_axisbelow(True)
    left.set_yticks([2,1,0],list(NAMES.values()))
    left.set_xlim(-1,26)
    left.set_xticks(range(0,25,6))
    right.set_yticks([])
    right.set_xlim(-106,72)
    right.set_xticks([-100,-75,-50,-25,0,25,50])
    right.axvline(0,color=GREY,lw=.9)
    for (m,name),y in zip(NAMES.items(),[2,1,0]):
        part=[r for r in rows if r['model']==m]
        assert len(part)==24
        scores=[sum(int(r[k]) for r in part) for k in ['blind','table']]
        left.plot(scores,[y,y],color='#A8BCC8',lw=2,zorder=1)
        for x,color,marker in zip(scores,[PLUM,TEAL],['o','s']):
            left.scatter(x,y,color=color,marker=marker,s=40,zorder=2)
            left.text(x,y+.235,str(x),color=color,ha='center',va='center',fontsize=8.4,weight='bold')
        for switch,offset,color,marker in [('1',.17,TEAL,'o'),('0',-.17,RUST,'s')]:
            group=[r for r in part if str(r['switch'])==switch]
            vals=[mean(float(r['swap_lower']) for r in group if int(r['seed'])==s) for s in range(861,867)]
            avg=mean(vals)
            right.plot([0,avg],[y+offset]*2,color=color,lw=1.5,zorder=1)
            right.scatter(vals,[y+offset+v for v in (-.06,.04,-.03,.07,0,.02)],color=color,
                          marker=marker,s=13,alpha=.44,linewidths=0,zorder=2)
            right.scatter(avg,y+offset,color=color,marker=marker,s=36,edgecolors='white',lw=.6,zorder=3)
            right.text(avg,y+offset+(.225 if offset>0 else -.225),f'{avg:+.1f}',color=color,
                       fontsize=8,ha='center',va='center',weight='bold')
    def handles(labels):
        return [Line2D([],[],color=c,marker=marker,linestyle='None',markersize=5.5,label=l)
                for l,c,marker in labels]
    fig.legend(handles=handles([('Outcomes shown',TEAL,'s'),('Hidden',PLUM,'o')]),loc='lower center',
               bbox_to_anchor=(.278,.007),frameon=False,ncol=2,fontsize=8.5,handletextpad=.2,columnspacing=1.3)
    fig.legend(handles=handles([('By wealth',TEAL,'o'),('Equal shares',RUST,'s')]),loc='lower center',
               bbox_to_anchor=(.757,.007),frameon=False,ncol=2,fontsize=8.5,handletextpad=.2,columnspacing=1.3)
    right.set_xlabel('Change in lower-half consumption gain (pp)',fontsize=8.2,labelpad=4)
    left.set_xlabel('Economies with both choices correct',fontsize=8.2,labelpad=4)
    for ext in ('png','pdf'):
        fig.savefig(path.with_suffix('.'+ext),dpi=240,bbox_inches='tight',pad_inches=.05)
    plt.close(fig)

if __name__=='__main__':
    with (ROOT/'pairs.csv').open() as f: draw(list(csv.DictReader(f)),ROOT/'mandates')
