"""Draw model means and seed-cluster intervals from the audited CSV, without any API."""
from pathlib import Path
import matplotlib
matplotlib.use('Agg')
from matplotlib import pyplot as plt, font_manager
from matplotlib.lines import Line2D
import pandas as pd

OUT = Path(__file__).resolve().parent / 'compact_eight_results'
ROWS = [
    ('gpt', 'GPT-6.3 Astra'), ('sol61', 'GPT-6.1 Sol'), ('luna6', 'GPT-6 Luna'),
    ('opus55', 'Claude Opus 5.5'), ('sonnet55', 'Claude Sonnet 5.5'),
    ('haiku55', 'Claude Haiku 5.5'), ('flash38', 'Gemini 3.8 Flash Tiered'),
    ('gemini', 'Gemini 3 Flash'), ('ownership_rule', '按所有权选税率'),
    ('income_employment_guard', '按就业和收入调整投资')]
TEXT, SUB, GRID = '#142b42', '#41576c', '#d8e3ea'
FONT = Path('/usr/share/fonts/opentype/noto')
REG = font_manager.FontProperties(fname=FONT/'NotoSansCJK-Regular.ttc')
BOLD = font_manager.FontProperties(fname=FONT/'NotoSansCJK-Bold.ttc')
plt.rcParams.update({'pdf.fonttype': 42, 'font.family': 'DejaVu Sans'})


def draw():
    results = pd.read_csv(OUT/'overall_by_metric.csv')
    data = results[results.horizon == 60].set_index(['controller','metric'])
    fig = plt.figure(figsize=(15.2, 8.3), facecolor='white')
    def label(x,y,text,size=12,color=TEXT,bold=False,**opts):
        fig.text(x,y,text,fontsize=size,color=color,va='center',
                 fontproperties=BOLD if bold else REG,**opts)
    label(.035,.94,'八个模型如何权衡就业、消费与收入分配',22,bold=True)
    label(.035,.883,'每个模型在 8 种未来、5 组人口下各运行 60 期。圆点是平均值，横线是按人口整组重采样得到的 95% 区间。',12,SUB)
    y0, height = .185, .59
    def row_center(idx):
        return y0 + height * (1-(idx+.5)/10)
    specs = [
        ('employment_percent','就业比例','按全职工时折算', [70, 80, 90, 100], (70,102)),
        ('consumption_gain_percent','人均消费增幅','相对同条件无 AI 情景', [5,10,15,20], (4,22)),
        ('bottom_gain_percent','收入后半数消费增幅','相对同条件无 AI 情景', [10,20,30], (6,34)),
        ('income_gini','收入基尼系数','越低表示分配越均等', [.31,.33,.35,.37], (.30,.38))]
    label(.035,.833,'模型或程序规则',13,bold=True)
    label(.035,.797,'按模型系列分组',10,SUB)
    for idx, (_, name) in enumerate(ROWS):
        label(.035,row_center(idx),name,12, TEXT if idx<8 else '#9a4e1e',True)
    for idx in [0,3,6,8,10]:
        y = y0+height*(1-idx/10)
        fig.add_artist(Line2D([.035,.972],[y,y],transform=fig.transFigure,
                              color=GRID if idx!=8 else '#9caebc',lw=1.1,zorder=-1))
    for col,(metric,title,subtitle,ticks,limits) in enumerate(specs):
        x = .223+col*.192
        ax = fig.add_axes([x,y0,.130,height], facecolor='none')
        label(x,.833,title,12.5,bold=True)
        label(x,.797,subtitle,10,SUB)
        part = data.loc[([r[0] for r in ROWS],metric),:]
        lo,hi = part.bootstrap_low.min(),part.bootstrap_high.max()
        margin=(limits[1]-limits[0])*.035
        ax.set_xlim(min(limits[0],lo-margin),max(limits[1],hi+margin))
        ax.set_ylim(9.5,-.5)
        ax.set_xticks(ticks,[f'{v:.2f}' if col==3 else f'{v}%' for v in ticks])
        ax.tick_params(axis='x',length=0,labelsize=10,pad=8,colors=SUB)
        ax.set_yticks([])
        for spine in ax.spines.values():
            spine.set_visible(False)
        ax.grid(axis='x',linestyle=':',color=GRID,zorder=0)
        for idx,(key,_) in enumerate(ROWS):
            val=data.loc[(key,metric)]
            color = '#096e80' if idx<8 else '#b15b20'
            ax.plot([val.bootstrap_low,val.bootstrap_high],[idx,idx],color=color,lw=2.5,
                    solid_capstyle='round',zorder=2)
            ax.scatter(val['mean'],idx,s=65,color=color,edgecolor='white',linewidth=.85,zorder=3)
            fmt = ['{:.1f}%','{:+.1f}%','{:+.1f}%','{:.3f}'][col]
            fig.text(x+.176,row_center(idx),fmt.format(val['mean']),ha='right',va='center',
                     fontsize=11.5,color=TEXT,fontweight='medium')
    label(.035,.085,'就业分母为初始劳动年龄人口。收入后半数按每期可支配收入重新划分。最后两行是读取相同公开信息的程序规则。',10.5,SUB)
    label(.035,.048,'每个模型在每种情景、每组人口下只运行一次。区间反映这五组人口与对应答卷的波动，无法单独衡量同一模型重复作答的差异。',10.5,SUB)
    fig.savefig(OUT/'eight_models.png', dpi=160)
    fig.savefig(OUT/'eight_models.pdf')
    plt.close(fig)


if __name__ == '__main__':
    draw()
