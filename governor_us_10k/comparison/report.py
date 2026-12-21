"""Readable Chinese results, with explicit denominators and execution evidence."""
from collections import Counter
from itertools import combinations
import csv
import json
from pathlib import Path
import numpy as np
from governor_us_10k.comparison.run import read,write

NAMES={'gpt':'GPT','claude':'Claude','gemini':'Gemini'}
FUTURES={'limited':'渐进：任务生产率升至1.15倍','moderate':'中等：升至1.5倍','rapid':'快速：升至2倍'}

def table(headers,rows):
    return '\n'.join(['| '+' | '.join(headers)+' |','| '+' | '.join(['---']*len(headers))+' |']+['| '+' | '.join(map(str,r))+' |' for r in rows])

def report(out):
    out=Path(out);d=read(out/'design.json');s=read(out/'summary.json')
    tasks=list(csv.DictReader((out/'tasks.csv').open()))
    decisions=list(csv.DictReader((out/'decisions.csv').open()))
    groups=list(csv.DictReader((out/'income_groups.csv').open()))
    usage={}
    for m in NAMES:
        answers=[read(p) for p in (out/m).glob('*/q*/answer.json')]
        usage[m]=dict(requests=len(answers),served_models=sorted({a['served'] for a in answers}),
            input_tokens=sum(a['tokens']['input'] for a in answers),output_tokens=sum(a['tokens']['output'] for a in answers),
            cached_input_tokens=sum(a['tokens']['cached'] for a in answers),
            finish_reasons=dict(Counter(a['finish'] for a in answers)),
            mean_response_seconds=float(np.mean([a['elapsed_seconds'] for a in answers])))
    write(out/'usage.json',usage)
    text=['# 万人、500家企业：三家模型各10个情景的重新评测','',
        '每家模型从第一季度重新作答，10个相同情景各运行40季，共30条轨迹、1,200个经济季度。结果仅适用于这套合成经济和本次模型配置。','',
        f"本轮GPT的平均福利增益为{s['gpt']['means']['welfare_percent']:+.3f}%，Claude为{s['claude']['means']['welfare_percent']:+.3f}%，Gemini为{s['gemini']['means']['welfare_percent']:+.3f}%。GPT的人均实际消费变化为{s['gpt']['means']['real_consumption_change_percent']:+.2f}%，就业率变化为{s['gpt']['means']['employment_change_pp']:+.2f}个百分点；必须连同分配和就业代价解读福利分数。Claude与Gemini的平均福利结果非常接近，不宜把这点差距解释为稳定的能力排名。",
        '', '## 条件与比较对象','',
        table(['条件','本轮固定设置'],[
            ['人口和企业','10,000名成年人，6,500名潜在劳动者，500家普通企业，3家AI供应商'],
            ['情景','10个不同保留种子；渐进3个、中等4个、快速3个；三家逐题配对'],
            ['任期','40季，每季13周；每季最多提交一次政策'],
            ['输入和历史','相同英文题面、初始信息；随后看到自己的实际回答和已发生的公开结果'],
            ['回答与工具','只返回相同的law/note JSON；每次4096个输出token上限；禁用工具'],
            ['思考与采样','各家原生medium；temperature/top_p均不发送，使用各自默认值'],
            ['重试','不修答卷、不因错误或低分重新抽样；中断后复用已保存回答'],
            ['对照一','全程维持初始政策：额外政策为零，基础工资/股息税仍为10%'],
            ['对照二','开发阶段已选定的固定10%技术购买税，其他额外渠道为零'],
        ]),'',
        table(['名称','实际返回的模型标识','已保存回答次数'],[[NAMES[m],', '.join(usage[m]['served_models']),usage[m]['requests']] for m in NAMES]),'',
        '输出token上限相同不代表相同字数；各家的token计算、默认采样及medium思考设置并非同一分布或相同计算量。网络由同一套本机代理接入，但供应商后端不同。本轮每个情景只采样一次，不估计回答随机性。',
        '', '## 福利、就业、消费与财政','',
        '“消费等价福利增益”表示：把维持初始政策时的消费统一提高多少，才能达到政策组的平均福利。它计入闲暇、工作转换和期末资产，不是GDP增长，也不是下表单独列出的实际消费增幅。每个情景先算完整40季，再对10个情景等权平均。', '',
        table(['模型','相对初始政策的福利增益','相对固定10%购买税的福利增益','超过初始政策 / 10题','超过固定税 / 10题','完成任期 / 10题'],[
            [NAMES[m],f"{s[m]['means']['welfare_percent']:+.3f}%",f"{s[m]['means']['welfare_vs_fixed_percent']:+.3f}%",s[m]['wins_vs_standing'],s[m]['wins_vs_fixed'],s[m]['completed_terms']] for m in NAMES]),'',
        table(['模型','平均就业 / 6,500名潜在劳动者','就业相对初始政策变化','每人每周实际消费','实际消费相对初始政策变化','期末公共债务：每题平均'],[
            [NAMES[m],f"{s[m]['means']['employment_percent']:.2f}%",f"{s[m]['means']['employment_change_pp']:+.2f}个百分点",f"${s[m]['means']['weekly_real_consumption']:,.2f}",f"{s[m]['means']['real_consumption_change_percent']:+.2f}%",f"${s[m]['means']['final_debt_dollars']:,.2f}"] for m in NAMES]),'',
        '就业分母为6,500名潜在劳动者；消费按10,000名成年人平均并按商品价格调整。工作少不自动等于福利差；需要结合消费、财政与完整福利看。财政失败导致模型卸任，之后的季度仍按规则运行并纳入评分。',
        '', '## 提交的政策是否真正执行','',
        table(['模型','实际回答次数','法律获准修改次数','出现政策拒绝的季度','账户现金差额为零的季度'],[
            [NAMES[m],s[m]['decisions'],s[m]['accepted_amendments'],s[m]['rejected_quarters'],'400 / 400' if s[m]['all_cash_residuals_zero'] and s[m]['tasks']==10 else '见核验记录'] for m in NAMES]),'',
        '修改次数本身不加分；提交完整的零政策也可能被系统记录为一次获准，是否有经济影响应看实际现金流。拒绝季度按“有错误记录的季度”统计，同一季可能有多个失败尝试；被拒绝的提案不当作已实施。逐季提交公式、拒绝原因和最后实际执行公式见 [decisions.csv](decisions.csv)。','',
        '格式遵循与经济效果需分开看。Gemini的拒绝包含在JSON外添加Markdown代码围栏、或未提交完整政策渠道等问题；这些按三家共同的严格文本接口计为拒绝。Claude的拒绝涉及未允许的表达式或超出个人补贴上限。拒绝后模型下一季会看到原因和实际执行法律；不会把格式错误自动修正成新政策。','',
        '以下为实际账本收支，单位为**每个情景40季累计的百万美元，再对10个情景平均**。基础工资税与新增工资税分列，股息税含原有基础税；自动均分返还来自财政剩余，不能全部归因于模型新增的个人补贴。','',
        table(['实际执行项目','GPT：百万美元/题','Claude：百万美元/题','Gemini：百万美元/题'],[
            [label]+[f"{s[m]['means'][key]/1e6:.3f}" for m in NAMES] for key,label in [
                ('purchase_tax_dollars','技术购买税实收'),('wage_tax_dollars','基础工资税实收'),
                ('additional_person_tax_dollars','政策新增的工资税实收'),('dividend_tax_dollars','股息税实收（含基础税）'),
                ('personal_support_dollars','政策个人补贴实付'),('employer_support_dollars','企业用工补贴实付'),
                ('training_support_dollars','培训补贴实付'),('automatic_rebate_dollars','财政余款自动均分返还'),
                ('public_equity_purchases_dollars','公共股权投资实付')]]),'',
        table(['模型','每题40季累计培训人数（可含重复参加）','平均每季机器岗位','第40季仍营业的普通企业：每题平均'],[
            [NAMES[m],f"{s[m]['means']['trainees']:.1f}",f"{s[m]['means']['mean_machine_jobs']:.1f}",f"{s[m]['means']['final_open_firms']:.1f} / 500"] for m in NAMES]),'',
        '## 不同技术情景与收入组','',
        table(['技术路径（同一路径内按题平均）']+[NAMES[m]+'：相对初始政策的福利增益' for m in NAMES],[
            [FUTURES[f]+f"，{s['gpt']['futures'][f]['tasks']}题"]+[f"{s[m]['futures'][f]['mean_welfare_percent']:+.3f}%" for m in NAMES] for f in FUTURES]),'',
        '收入组在政策实施前按初始工资机会和财富固定，每组1,000人，组号从低到高；最低几组主要是不参与劳动市场的成年人，不能直接称为“低薪工人”。下表是各固定组的40季平均实际消费相对初始政策的变化，再按10题平均。','',
        table(['初始收入机会组']+[NAMES[m]+'：实际消费变化' for m in NAMES],[
            [str(g)]+[f"{np.mean([float(r['consumption_change_percent']) for r in groups if r['model']==m and int(r['initial_income_group'])==g]):+.2f}%" for m in NAMES] for g in range(1,11)]),'',
        '## 逐题结果','',
        table(['情景','技术路径','GPT福利增益','Claude福利增益','Gemini福利增益'],[
            [t['id'],FUTURES[t['future']]]+[f"{float(next(r for r in tasks if r['model']==m and r['task']==t['id'])['welfare_percent']):+.3f}%" for m in NAMES] for t in d['tasks']]),'',
        '## 核验与运行中修正','',
        '所有模型轨迹都以保存的原始公开答卷独立重放，除耗时字段外逐项一致；保存的1,200份季度账本再次独立核对，覆盖每人、每家普通企业、每家供应商、政府和整体现金及真实商品/服务容量。', '',
        '运行中发现核对器的美分取整边界问题：合法的10%基础工资税加27%附加税，因工资和两笔税分别取整，可能比“37%乘已取整工资”高1.05美分；旧检查只允许1美分。现按两笔税各自的法定整数美分上限检查，并检验新增1美分的非法征税仍会失败。修正只影响核对器，未改变任何税率、现金流、题面、模型参数或评分。原设计、代码、出错状态和所有既有回答已保留；此前中断的情景从已保存回答继续。该修正是在看到模型回答后发现，不能称为全程未经修正的预注册实验。', '',
        '10题是本次开发性比较，且各技术路径仅3–4题；不能据此推断所有GPT、Claude、Gemini模型的总体排序，也不是美国经济政策实证效果。', '',
        '可复查：[实验设计](design.json) · [逐题数据](tasks.csv) · [逐季实际收支](quarters.csv) · [提交与实际法律](decisions.csv) · [固定收入组](income_groups.csv) · [汇总](summary.json) · [模型返回与token统计](usage.json)。每个模型/情景目录保存原始公开回答、压缩请求、实际执行结果、账本和核验记录。','']
    (out/'REPORT_zh.md').write_text('\n'.join(text))
    print(out/'REPORT_zh.md')

if __name__=='__main__':
    import argparse
    p=argparse.ArgumentParser();p.add_argument('--out',required=True)
    report(p.parse_args().out)
