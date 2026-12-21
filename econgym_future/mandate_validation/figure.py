"""Paper figure. The two right-hand panels show matched changes for eight populations each."""
import csv, math
from pathlib import Path
from statistics import mean
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
from matplotlib.lines import Line2D
HERE=Path(__file__).resolve().parent
DARK='#182F42'
GRID='#DCE4E9'
SUB='#475D70'
OCEAN='#17627B'
BRICK='#AA451C'
GREEN='#047867'
PLUM='#734B9B'
MODELS={'gpt':'GPT-6.3 Astra','haiku55':'Claude Haiku 5.5','gemini':'Gemini 3 Flash'}

def draw(rows,output):
    plt.rcParams.update({'font.family':'DejaVu Sans','font.size':9,'axes.labelcolor':SUB,
        'text.color':DARK,'xtick.color':SUB,'ytick.color':DARK,'pdf.fonttype':42})
    fig,axes=plt.subplots(1,3,figsize=(10.8,3.7),gridspec_kw={'width_ratios':[.98,1.06,1.06]})
    fig.subplots_adjust(left=.135,right=.978,bottom=.27,top=.76,wspace=.17)
    titles=['A   Both mandates solved','B   Lower equipment costs','C   Higher equipment costs']
    subtitles=['Optimal fixed choices, out of 64 pairs','Lower-half gain difference (pp)','Lower-half gain difference (pp)']
    maxval=max(abs(float(r['D_lower'])) for r in rows)
    scale=max(30,math.ceil((maxval+5)/25)*25)
    for j,ax in enumerate(axes):
        ax.text(0,1.30,titles[j],transform=ax.transAxes,fontsize=10.8,weight='bold')
        ax.text(0,1.13,subtitles[j],transform=ax.transAxes,color=SUB,fontsize=9)
        ax.set_ylim(-.55,2.55)
        ax.set_yticks([2,1,0],list(MODELS.values()) if j==0 else ['']*3)
        for s in ax.spines.values():s.set_visible(False)
        ax.tick_params(length=0,pad=5)
        ax.grid(axis='x',color=GRID,lw=.65)
        ax.set_axisbelow(True)
        if j==0:
            ax.set_xlim(-3,68)
            ax.set_xticks([0,16,32,48,64])
        else:
            ax.set_xlim(-scale,scale)
            ax.set_xticks([-100,-50,0,50,100])
            ax.axvline(0,color='#637784',lw=1)
        for y,m in zip([2,1,0],MODELS):
            group=[r for r in rows if r['model']==m]
            if j==0:
                scores=[sum(int(r[arm+w]) for r in group for w in 'AB') for arm in ['hide','show']]
                ax.plot(scores,[y,y],lw=2.1,color='#B5C2CD')
                for x,col,mk,off in zip(scores,[PLUM,GREEN],['o','s'],[-.24,.24]):
                    ax.scatter(x,y,marker=mk,s=45,c=col,edgecolors='white',linewidths=.7,zorder=3)
                    ax.text(x,y+off,str(x),va='center',ha='center',weight='bold',color=col)
            else:
                for owner,col,mk,dy in [('concentrated',OCEAN,'o',.18),('broad',BRICK,'s',-.18)]:
                    vals=[float(r['D_lower']) for r in group if r['tier']==['','near','far'][j] and r['owner']==owner]
                    assert len(vals)==8
                    a=mean(vals)
                    ax.plot([0,a],[y+dy]*2,color=col,lw=1.6,zorder=1)
                    ax.scatter(vals,[y+dy+t for t in [-.066,.04,-.025,.064,.01,-.05,.024,.05]],
                               alpha=.43,c=col,marker=mk,s=14,linewidths=0,zorder=2)
                    ax.scatter(a,y+dy,marker=mk,s=44,c=col,edgecolors='white',linewidths=.7,zorder=4)
                    ax.text(a,y+dy+math.copysign(.22,dy),f'{a:+.2f}',ha='center',va='center',weight='bold',color=col,fontsize=8.8)
    def legend(labels,x):
        fig.legend(handles=[Line2D([],[],marker=mk,linestyle='None',color=col,markersize=6,label=txt)
            for txt,col,mk in labels],loc='lower center',bbox_to_anchor=(x,.064),ncol=2,frameon=False,
            fontsize=8.6,columnspacing=1,handletextpad=.28)
    legend([('Shown',GREEN,'s'),('Hidden',PLUM,'o')],.255)
    legend([('Ownership by wealth',OCEAN,'o'),('Equal ownership',BRICK,'s')],.696)
    fig.text(.691,.026,'Lower-half mandate minus all-household mandate, in percentage points',
             color=SUB,fontsize=8.3,ha='center')
    fig.text(.255,.026,'Two phrasings per economy',color=SUB,fontsize=8.3,ha='center')
    for ext in ['pdf','png']:
        fig.savefig(output.with_suffix('.'+ext),bbox_inches='tight',pad_inches=.08,dpi=205)
    plt.close(fig)

if __name__=='__main__':
    with (HERE/'pairs.csv').open() as f: draw(list(csv.DictReader(f)),HERE/'validation')
