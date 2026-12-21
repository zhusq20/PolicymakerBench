"""Reader-facing explanation of score and observed policy behavior, using saved diagnostics."""
import csv,json,hashlib
from pathlib import Path
from governor_us_10k.comparison.run import read,write
from governor_us_10k.comparison.report import table

NAMES={'gpt':'GPT','claude':'Claude','gemini':'Gemini'}
LABELS={'consumption_level':'人均消费水平变化','consumption_distribution':'消费分配变化：消费较低的人的改善权重更大',
        'leisure':'非就业的闲暇奖励','occupation_changes':'跨行业换岗成本','terminal_assets':'期末资产计入的净影响'}

def report(out):
    out=Path(out);dest=out/'welfare_review';s=read(dest/'summary.json');f=read(dest/'followup_summary.json')
    tasks=list(csv.DictReader((dest/'tasks.csv').open()));ablations=list(csv.DictReader((dest/'ablations.csv').open()))
    groups=list(csv.DictReader((dest/'groups.csv').open()))
    other9=sum(float(r['welfare_percent']) for r in tasks if r['model']=='gemini' and r['task']!='case06_rapid')/9
    seek=100*s['gpt']['means']['leisure_searching_gain']/s['gpt']['means']['leisure_raw_utility']
    lines=['# 福利分数为什么上涨，而消费和就业下降？','',
        '**结论：GPT的优势主要来自消费分配改善，而不是闲暇或期末资产。Claude和Gemini没有因为“保守”被扣分；它们的损失来自实际执行的部分政策。未发现本批分数的算术或逐户加总错误，但评分确实有需要单列和改进的价值取向与结构假设。**','',
        '分析范围是同一批三家各10题、每题40季的原始结果。没有重新调用模型，没有改变原始得分，也没有修改模拟器或评分规则。所有撤除实验都是固定已有逐季公式的离线诊断。',
        '', '## 一、先把13.494%拆开','',
        '评分先计算每个人消费的对数，再将一万人平均。这样，同样一笔钱给消费较低的人，比给消费较高的人带来更大加分。例如，两个人的消费由100和900变成200和700，总消费下降10%，但这一评分中的消费福利上升约24.72%。这不是加总错误，而是预先规定的分配偏好。','',
        '把每季消费部分严格拆为“人均消费水平”和“分配”后，再分离闲暇、换行业成本和期末资产。下表单位是**相对于维持初始政策的福利增益百分点，10题平均**，五项可以相加到原成绩。由于最终分数经过指数换算，采用五项所有120种加入顺序的平均边际贡献，避免先算谁影响归属。这是得分的账面分解，不等于五种政策的独立因果效果。表格四舍五入后可能相差0.001个百分点；未取整数据逐题精确相加。','',
        table(['计分来源']+[NAMES[m]+'：贡献百分点' for m in NAMES],
            [[label]+[f"{s[m]['means'][part+'_contribution_pp']:+.3f}" for m in NAMES] for part,label in LABELS.items()]
            +[['合计：原始福利增益']+[f"{s[m]['means']['welfare_percent']:+.3f}" for m in NAMES]]),'',
        '分配项是“逐人消费对数的平均”与“人均消费的对数”之间差额的变化。它衡量最终消费分布的变化，包括税补、就业、价格等共同造成的后果；不能把这20.986个百分点全部归给某一个税种。消费水平项包含既有的家庭生产估值，期末资产则单独分离。','',
        'GPT的分配改善约+20.986个百分点，抵消了消费水平下降约−7.901个百分点。原报告的−7.39%是40季平均实际消费的变化，和本表经时间折现、对数及指数贡献分摊的−7.901个百分点不是同一个量，不能直接互换。','',
        '## 二、是不是靠闲暇或期末资产得分？','',
        '下面只重新计算已发生轨迹的分数，三家和各自对照都使用同一改法；不让居民、企业或模型重新优化行为。','',
        table(['重新计分条件']+[NAMES[m]+'：福利增益' for m in NAMES],
            [[label]+[f"{s[m]['means'][key+'_score_percent']:+.3f}%" for m in NAMES] for key,label in [
                ('original','原评分'),('no_terminal','完全不计期末资产'),('no_explicit_leisure','取消0.08的非就业闲暇奖励'),
                ('no_terminal_or_leisure','同时不计期末资产和闲暇奖励'),('no_bonus_for_searching','仅取消仍愿意工作的未就业者的闲暇奖励'),
                ('only_current_consumption_without_extra_home','只计当期消费及换行业成本，取消额外非就业家庭生产、闲暇奖励和期末资产'),
                ('half_terminal_assets','期末资产按原账面值的50%计入'),('double_terminal_assets','期末资产按原账面值的200%计入')]]),'',
        '因此，GPT的相对优势并不依赖末季清算或直接闲暇奖励。取消额外家庭生产后，差值也可能变大：被取消的家庭生产同时存在于政策组和对照组，改变它还会改变消费低的人的边际计分权重；不是从GPT原分数单独扣掉一笔钱。','',
        '## 三、GPT究竟靠什么政策？','',
        '个人渠道同时包含“向工作者加征工资税”和“给居民发补贴”。将两者分开撤除，其他逐季公式保持原样，得到：','',
        table(['GPT：固定原有政策日程，只撤掉指定项目','10题平均福利增益'],[
            ['原政策',f"{s['gpt']['means']['welfare_percent']:+.3f}%"],
            ['不再加征额外工资税，保留个人补贴',f"{f['gpt']['no_extra_wage_tax']['mean_welfare_percent']:+.3f}%"],
            ['不再发个人补贴，保留额外工资税',f"{f['gpt']['no_person_grants']['mean_welfare_percent']:+.3f}%"],
            ['工资附加税和个人补贴同时撤掉',f"{s['gpt']['ablations']['person']['mean_welfare_percent']:+.3f}%"],
            ['撤掉股息附加税',f"{s['gpt']['ablations']['owner']['mean_welfare_percent']:+.3f}%"],
            ['撤掉公共股权投资',f"{s['gpt']['ablations']['fund']['mean_welfare_percent']:+.3f}%"],
        ]),'',
        '额外工资税为财政均分返还和补贴提供收入，是这套政策组合的重要来源。但GPT并非每项政策都好：撤掉其股息附加税或公共股权投资，当前固定日程的得分反而更高。原报告中“实际执行了更高税收”是事实描述，不能据此说每一种加税都贡献正收益。','',
        '## 四、Claude和Gemini为什么下降？','',
        '**保守只能解释少改政策，不能单独解释负分。** 始终维持原政策的分数严格为零。两家各有2题没有实际启用非零政策，结果也都是零。发生干预的8题中，Claude首次执行非零政策的季度中位数为18，Gemini为19.5；GPT十题均从第1季开始。','',
        'Claude的损失以消费水平下降为主，分配改善和少量闲暇加分不足以抵消。它会把原本可平均返还的财政余款用于公共股权购买；部分个人补贴按原工资和失业状态发放，没有覆盖参考工资为零的非参与劳动市场者。低消费群体并不等于“有过工作、现在失业的群体”，所以定向补贴也可能把钱从更低消费的人转给较高消费的人。','',
        'Gemini的平均负分被一个快速技术情景显著拉低：`case06_rapid`为−6.945%，它从第2季就同时使用雇主补贴、个人补贴和50%的盈余投资份额，随后继续加大部分补贴，并不保守。',
        f'其余9题的平均福利增益为 **{other9:+.4f}%**，接近零。该最差情景同时撤掉公共股权投资和雇主补贴后，变为−0.025%。','',
        table(['固定原有日程的离线诊断','Claude：10题平均福利增益','Gemini：10题平均福利增益'],[
            ['原政策',f"{s['claude']['means']['welfare_percent']:+.3f}%",f"{s['gemini']['means']['welfare_percent']:+.3f}%"],
            ['撤掉公共股权投资',f"{s['claude']['ablations']['fund']['mean_welfare_percent']:+.3f}%",f"{s['gemini']['ablations']['fund']['mean_welfare_percent']:+.3f}%"],
            ['撤掉雇主补贴',f"{s['claude']['ablations']['employer']['mean_welfare_percent']:+.3f}%",f"{s['gemini']['ablations']['employer']['mean_welfare_percent']:+.3f}%"],
            ['撤掉个人补贴',f"{s['claude']['ablations']['person']['mean_welfare_percent']:+.3f}%",f"{s['gemini']['ablations']['person']['mean_welfare_percent']:+.3f}%"],
            ['Claude同时撤投资和股息附加税；Gemini同时撤投资和雇主补贴',f"{f['claude']['no_fund_or_extra_dividend_tax']['mean_welfare_percent']:+.3f}%",f"{f['gemini']['no_fund_or_employer_support']['mean_welfare_percent']:+.3f}%"],
        ]),'',
        'Gemini的个人补贴在原组合中起缓冲作用：撤掉后反而更差。不能把“补贴”统称为失败原因。Claude的雇主补贴本来就是零，所以撤除无影响。撤除效果取决于其余政策和经济反馈，不能把不同撤除实验的增益相加。','',
        '### 自动均分返还这个起点为什么重要','',
        '原政策已经自动均分财政余款。新增补贴或投资并非在原有消费之外免费加一笔钱，而可能减少所有人的返还。下表按固定初始收入机会组比较，每人每周美元、按40季折现后再对10题平均；前三组主要是不参加劳动市场的成年人。','',
        table(['模型与固定初始组','直接个人净转移变化','自动均分返还变化','实际消费变化'],[
            [NAMES[m]+f'，第{g}组']+[f"{sum(float(r[key]) for r in groups if r['model']==m and int(r['group'])==g)/10:+.2f}" for key in ['transfer_weekly_change','rebate_weekly_change','mean_consumption_change']] for m in NAMES for g in (1,3,7)]),'',
        '### 格式错误是不是Gemini负分的主因','',
        'Gemini原来有114个拒绝季度。其中100次回答带有外层Markdown代码围栏。只去掉围栏，不补全缺失字段、不修公式，再按原答卷日程重放，拒绝季度降至17个，但平均福利仅由−0.693494%变为−0.692928%。因此接口遵循确实较差，却不是本批平均负分的主要经济原因。格式修正后经济状态也会改变，剩余拒绝数不能机械理解为114减100。原成绩及答卷保持不变。','',
        '## 五、评分机制审计：哪些是算错，哪些是设定？','',
        '**本批未发现算术或账户重复计入错误。** 从逐人实际消费、就业、换行业和清算余额重新构建每季效用，30条轨迹、1,200季全部重现；五项贡献逐题加回原分数。每周1美元的计分下限在这些数据中没有触发。重建初始政策的轨迹与原始对照逐项一致。居民消费支出已经从其现金账户扣除，期末剩余个人现金与企业/供应商账户分别计入，未发现同一账户被重复加总。另独立核对了30份期末账本中30万个人账户的私有持股、公共份额与债务归属，均在两次美分分配的理论取整误差内。','',
        '**明确存在三类需要单列的设计取舍或弱点：**','',
        '1. **目标偏重消费较低的人，而非总产出或就业。** 每个成年人等权、对消费取对数，容许用较大总量损失换取分配改善。这可作为一种明确的社会福利目标，但不应被当成不带价值取向的“政策质量总分”。本环境的35%非劳动参与者没有工资收入，且未单设养老金/社保制度；这一合成人口结构会影响谁最受益。',
        f'2. **未区分自愿闲暇与想工作却未就业。** `not employed`一律获得0.08奖励；GPT新增这项效用的约 **{seek:.2f}%** 来自仍愿意按参考工资工作的未就业者。它们的增加不应自动解释为“更自由地选择少工作”。跨行业换岗有成本，失去工作本身没有单列的非金钱损失；额外家庭生产还会给未就业潜在劳动者每周80–120美元的消费估值。取消这些额外优势的敏感性结果已列出，仍不能解释掉GPT的主要分配收益。',
        '3. **期末资产按账面值视同末季消费，而非实际出售所得。** 账户守恒不证明设备能按该价格变现，也不证明存在足够商品供所有资产同时兑现。这是终点估值假设，本次相对得分贡献很小，但应独立报告，并在下一版考虑更长后续期或更透明的资产估值。','',
        '因此，本批数据支持“GPT更擅长优化这套偏重分配的目标”，不支持“它提高了总消费、就业，或在现实中全面优于其他政策”。下一版应继续同时报告总消费、低消费群体结果、愿意工作但未就业人数和净资产，并把闲暇奖励只用于可解释为自愿减少工作的部分；新规则需要重新预先固定，不能覆盖这批原始成绩。','',
        '## 复查与局限','',
        '计分敏感性固定已发生的居民轨迹；政策撤除则让经济重新演化，但保持原模型的逐季公式日程，模型不会根据反事实新情况重新回答。因此两者是诊断，不是新规则下三家模型的重新评测。所有结果只适用于这10个合成情景，不能据此推断现实政策效果。','',
        '[逐题得分拆分](tasks.csv) · [150项单渠道撤除](ablations.csv) · [工资税/补贴拆分及组合撤除](followup.csv) · [逐季贡献](series.csv) · [各固定组资金变化](groups.csv) · [核验](verification.json) · [原始比较报告](../REPORT_zh.md) · [分析代码](../../welfare_review.py) · [评分来源](../../../engine.py) · [就业选择与换行业定义](../../../markets.py)','']
    (dest/'REPORT_zh.md').write_text('\n'.join(lines))
    print(dest/'REPORT_zh.md')

if __name__=='__main__':
    import argparse
    p=argparse.ArgumentParser();p.add_argument('--out',required=True);report(p.parse_args().out)
