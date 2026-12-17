from pathlib import Path
import csv
import matplotlib as mpl
mpl.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.ticker import MultipleLocator

here = Path(__file__).resolve().parent
with (here.parent/"results"/"scores.csv").open() as f:
    rows = [r for r in csv.DictReader(f) if r["year"]=="all" and
            r["method"]=="model" and r["subset"].startswith("pay")]
assert len(rows)==4
mpl.rcParams.update({"font.size":9,"pdf.fonttype":42,"font.family":"DejaVu Sans",
                     "axes.spines.top":False,"axes.spines.right":False,
                     "axes.spines.left":False,"axes.spines.bottom":False})
fig,axes=plt.subplots(1,2,figsize=(6.7,2.85),sharey=True)
fig.subplots_adjust(left=.091,right=.99,bottom=.30,top=.84,wspace=.31)
for ax,k,label in zip(axes,("move","loss"),("Changed occupation (%)","Real weekly pay loss\n≥20% (% of workers)")):
    for suffix,legend,clr,symbol,ls in (("obs","Survey","#132f48","o","-"),
                                        ("pred","Model","#b64e13","s","--")):
        ax.plot(range(4),[100*float(r[k+"_"+suffix]) for r in rows],label=legend,
                color=clr,linestyle=ls,marker=symbol,markersize=4.5,lw=1.65)
    ax.set_xticks(range(4),["<600","600 to\n<900","900 to\n<1,400","≥1,400"])
    ax.set_ylabel(label)
    ax.set_xlim(-.3,3.3)
    ax.set_ylim(10,70)
    ax.yaxis.set_major_locator(MultipleLocator(10))
    ax.tick_params(length=0,pad=3,labelleft=True)
    ax.set_axisbelow(True)
    ax.grid(axis="y",color="#d9dfe4",lw=.65)
fig.supxlabel("Weekly pay before displacement (January 2018 USD)",y=.035,fontsize=9)
fig.legend(*axes[0].get_legend_handles_labels(),loc="upper center",ncol=2,frameon=False)
for suffix in ("pdf","png"):
    fig.savefig(here/("pay."+suffix),dpi=180)
