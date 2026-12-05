"""Publish task-tree execution and opt-in paired planning evidence; never export credentials."""
from pathlib import Path
import hashlib
import html
import json
import math
import re
import statistics
import subprocess
import xml.etree.ElementTree as ET
from datetime import datetime

ROOT = Path(__file__).resolve().parents[1]
EVIDENCE = ROOT / 'build' / 'bt-verification'
OUT = ROOT / 'docs'


def h(value):
    return html.escape(str(value))


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main():
    comparison = json.loads((ROOT / 'numen/common/build/reports/bt/comparison.json').read_text(encoding='utf-8'))
    units = []
    for module in ['agent', 'script', 'ai', 'numen-api/common', 'numen/common']:
        totals = dict(tests=0, failures=0, errors=0, skipped=0)
        for path in (ROOT / module / 'build/test-results/test').glob('TEST-*.xml'):
            suite = ET.parse(path).getroot()
            for key in totals:
                totals[key] += int(suite.attrib.get(key, '0'))
        units.append(dict(module=module, **totals))
    logs = []
    for path in sorted(EVIDENCE.glob('*.log')):
        text = path.read_text(encoding='utf-8', errors='replace')
        passed = re.findall(r'All (\d+) required tests passed', text)
        logs.append(dict(file=path.name, sha256=digest(path), required=sum(map(int, passed)) if passed else None,
                         requiredRuns=list(map(int, passed)),
                         buildSucceeded='BUILD SUCCESSFUL' in text))
    artifacts = []
    for path in sorted((EVIDENCE / 'jars').glob('*/*.jar')):
        artifacts.append(dict(file=path.relative_to(EVIDENCE).as_posix(), size=path.stat().st_size, sha256=digest(path)))
    planning = []
    for path in sorted(EVIDENCE.glob('model-evaluations*.json')):
        planning.append(dict(budget=8192 if '8192' in path.name else 2048,
                             evidence=json.loads(path.read_text(encoding='utf-8'))))
    layout = json.loads((EVIDENCE/'layout-checks.json').read_text()) if (EVIDENCE/'layout-checks.json').exists() else []
    production = json.loads((EVIDENCE/'artifacts.json').read_text()) if (EVIDENCE/'artifacts.json').exists() else []
    results = dict(generated=datetime.now().astimezone().isoformat(), baseline='27b6376afbb0428cb88a56edc152b4cf87a7702c',
                   source=subprocess.check_output(['git', 'rev-parse', 'HEAD'], cwd=ROOT, text=True).strip(),
                   units=units, logs=logs, artifacts=artifacts, comparison=comparison, planning=planning,
                   layoutChecks=layout, productionChecks=production)
    (OUT / 'bt-verification-results.json').write_text(json.dumps(results, ensure_ascii=False, indent=2), encoding='utf-8', newline='\n')
    names = {'minimal_lua': '最简顺序 Lua', 'checked_lua': '同等检查 Lua', 'bt': 'BT 模块'}
    scenarios = {'normal': '正常完成', 'missing_before': '启动前缺条件', 'partial_error': '动作部分失败',
                 'postcondition_failed': '效果未达到目标', 'checkpoint': '要求中途监督'}
    aggregates = []
    for method, label in names.items():
        rows = [r for r in comparison['trials'] if r['method'] == method]
        normal = sorted(r['executionNs'] / 1e6 for r in rows if r['scenario'] == 'normal')
        aggregates.append(dict(method=method, label=label, satisfied=sum(r['contractSatisfied'] for r in rows),
                               total=len(rows), p50=statistics.median(normal), p95=normal[math.ceil(.95 * len(normal))-1],
                               calls=sum(r['actual']['calls'] for r in rows)))
    def rows_for(method):
        return [r for r in comparison['trials'] if r['method'] == method]
    summary_rows = ''.join(f'<tr><td>{h(a["label"])}</td><td>{a["satisfied"]} / {a["total"]}</td>'
                           f'<td>{a["calls"]}</td><td>{a["p50"]:.3f} ms</td><td>{a["p95"]:.3f} ms</td></tr>' for a in aggregates)
    scenario_rows = ''
    for scenario, label in scenarios.items():
        cells = []
        for method in names:
            rows = [r for r in rows_for(method) if r['scenario'] == scenario]
            n = sum(r['contractSatisfied'] for r in rows)
            cells.append(f'<td><span class="pill {"ok" if n == len(rows) else "warn"}">{n}/{len(rows)}</span></td>')
        scenario_rows += f'<tr><td>{h(label)}</td>{"".join(cells)}</tr>'
    unit_rows = ''.join(f'<tr><td>{h(u["module"])}</td><td>{u["tests"]}</td><td>{u["failures"]+u["errors"]}</td><td>{u["skipped"]}</td></tr>' for u in units)
    log_rows = ''.join(f'<tr><td>{h(l["file"])}</td><td>{l["required"] if l["required"] is not None else "—"}</td>'
                       f'<td>{"构建成功" if l["buildSucceeded"] else "见原始日志"}</td><td><code>{l["sha256"][:16]}…</code></td></tr>' for l in logs)
    jar_rows = ''.join(f'<tr><td>{h(a["file"])}</td><td>{a["size"]:,}</td><td><code>{a["sha256"]}</code></td></tr>' for a in artifacts)
    raw_rows = ''.join(f'<tr><td>{r["seed"]}</td><td>{h(names[r["method"]])}</td><td>{h(scenarios[r["scenario"]])}</td>'
                       f'<td>{h(r["actual"]["status"])}</td><td>{r["actual"]["calls"]}</td><td>{r["executionNs"]/1e6:.3f}</td></tr>' for r in comparison['trials'])
    planning_rows = ''
    for stage in planning:
        data = stage['evidence']
        for method in ['checked_lua', 'bt']:
            samples = [s for s in data['samples'] if s['method'] == method]
            evaluations = [e for e in data['evaluations'] if e['method'] == method]
            seconds = ' / '.join(str(s['seconds']) for s in samples)
            planning_rows += (f'<tr><td>{stage["budget"]}</td><td>{names[method]}</td>'
                              f'<td>{sum("proposal" in s for s in samples)} / {len(samples)}</td>'
                              f'<td>{sum(e["passed"] for e in evaluations)} / {len(evaluations)}</td><td>{seconds} s</td></tr>')
    planning_html = '''<h3>真实模型的配对规划抽样</h3><p>相同工作函数与条件，三个中文任务分别生成“同等检查 Lua”或“BT 数据树”。每预算六次单次请求，随后用同一个生产沙箱检查各方案的五类确定性世界替身。请求顺序在任务间交替；没有挑成功输出或自动重试。</p>
<div class="scroll"><table><tr><th>输出令牌上限</th><th>方式</th><th>生成最终 JSON</th><th>约束检验</th><th>三个请求各自耗时</th></tr>__PLANNING__</table></div>
<p class="muted">模型 qwen3.8-27b。第一阶段 2048 预算出现 length 截断，故另开固定 8192 预算的完整配对阶段，而非覆盖失败。约束检验的五种情境复用同一个生成方案，不是五个独立模型样本。不是完整 Numen 系统提示、真实游戏规划测试或可靠的速度排名；单个请求的思考长度、服务负载与输出格式均影响耗时。提示、输出、用量和失败均在 JSON 中保留。</p>'''.replace('__PLANNING__', planning_rows)
    total = sum(u['tests'] for u in units)
    document = '''<!doctype html><html lang="zh-CN"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Numen × BT · 任务编排实验</title><style>
:root{--ink:#203345;--muted:#60758a;--line:#dae4ed;--blue:#2459ad;--green:#08795e}*{box-sizing:border-box}body{margin:0;color:var(--ink);background:#f1f5f9;font:15px/1.8 "Segoe UI","Microsoft YaHei",sans-serif}header{padding:52px max(5vw,24px);background:linear-gradient(120deg,#142b43,#22536c);color:white}header small{color:#9de5d1;letter-spacing:2px}h1{font-size:40px;line-height:1.3;margin:16px 0}header p{max-width:950px;color:#d9e7ef}main{max-width:1200px;margin:auto;padding:24px 22px 60px}nav{display:flex;gap:22px;flex-wrap:wrap}a{color:#2562bb}section{background:white;border:1px solid var(--line);border-radius:18px;padding:28px;margin-top:24px;box-shadow:0 8px 25px #13324a08}h2{font-size:23px;margin:0 0 16px}h3{font-size:17px}p{margin:10px 0}.muted{color:var(--muted)}.grid{display:grid;grid-template-columns:repeat(3,1fr);gap:16px}.card{padding:22px;border:1px solid var(--line);border-radius:14px;background:white}.card strong{display:block;font-size:30px}.card span{font-size:13px;color:var(--muted)}.callout{border-left:4px solid #27967d;background:#ecf8f3;padding:16px 20px;border-radius:0 10px 10px 0}.warning{border-color:#d28c2b;background:#fff7e9}.figure{display:block;width:100%;height:auto;border-radius:12px}table{width:100%;border-collapse:collapse;font-size:14px}th{background:#eef4fa;color:#526c86;text-align:left}td,th{padding:12px;border-bottom:1px solid var(--line);vertical-align:top}.scroll{overflow:auto}code{font-family:Consolas,monospace;overflow-wrap:anywhere}.pill{border-radius:20px;padding:3px 10px;white-space:nowrap;font-size:12px}.ok{background:#dff5eb;color:#06745a}.warn{background:#ffebcf;color:#925c05}details{margin-top:20px}summary{cursor:pointer;font-weight:bold}.foot{font-size:12px;color:var(--muted)}@media(max-width:700px){.grid{grid-template-columns:1fr}h1{font-size:29px}section{padding:18px}}@media print{nav{display:none}body{background:white}section{box-shadow:none}header{background:white;color:#203345}header p{color:#60758a}}
</style><header><small>NUMEN / BEHAVIOR TREE EXPERIMENT</small><h1>任务更有结构，是否真的更好？</h1><p>在 Numen 的 Lua 组合层加入可选 BT 模块，用同等检查的 Lua 对照，分别衡量执行约束、监督边界与额外开销。</p><p>实验分支 <code>codex/bt-orchestration-1.20.1</code> · 不替换稳定包 · 不是完整的新大脑或持久工作流系统</p></header><main>
<nav><a href="#estimate">预先估计</a><a href="#diagram">架构图</a><a href="#compare">三组对照</a><a href="#tests">软件验证</a><a href="#research">论文判断</a><a href="#release">实验包</a></nav>
<div class="grid" style="margin-top:24px"><div class="card"><strong>180</strong><span>真实沙箱中的确定性执行试次</span></div><div class="card"><strong>__TOTAL__</strong><span>本次 XML 汇总单元用例</span></div><div class="card"><strong>3</strong><span>最简 Lua / 同等检查 Lua / BT</span></div></div>
<section id="estimate"><h2>01 / 实现前的估计与选择</h2><p class="callout"><b>先验判断：</b>BT 更可能改善任务组织和可检查性；不会天然加快模型响应。已有 Lua 已经能本地循环、等待动作结果与复用模块。只有新增检查才带来的改善，不算 BT 独有收益。</p>
<table><tr><th>希望改善</th><th>预期及代价</th></tr><tr><td>组合与监督</td><td>节点、条件、监督点统一；需要额外描述、状态查询和计划版本维护。</td></tr><tr><td>复杂任务恢复</td><td>完成动作需重新确认，不盲目重放。仅有建议性 journal，不自动跨重启恢复。</td></tr><tr><td>聊天、模型延迟</td><td>沿用现有监督优先的共享调度；没有测游戏内聊天响应，规划抽样耗时不能代表聊天体验。</td></tr><tr><td>危险反应</td><td>保留原生反射，不把已有逃跑/换气能力当作 BT 新收益。</td></tr></table></section>
<section id="diagram"><h2>02 / 目标架构与本次落地范围</h2><img class="figure" src="../assets/diagrams/bt/numen-bt-proposal-zh.svg" alt="Numen 行为树任务编排目标方案"><p class="muted">图中虚线是目标方案。本次落地其有界子集：Lua 任务树、结构检查、前后条件、监督点与版本匹配。未实现通用实时有效性监控、独立异步模型节点、持久树编辑器或逐 tick 第二调度器。</p><p><a href="../assets/diagrams/bt/numen-bt-proposal-zh.svg">可编辑中文 SVG</a> · <a href="../assets/diagrams/bt/numen-bt-proposal-en.svg">英文 SVG</a> · <a href="../assets/diagrams/bt/numen-bt-proposal-en.pdf">英文 PDF</a> · <a href="behavior-tree-experiment.md">实现与复现说明</a></p></section>
<section id="compare"><h2>03 / 三组执行对照</h2><p>5 类预先定义情境 × 12 组目标参数 × 3 方法。使用相同工作函数、相同故障注入，直接跑生产 Lua 沙箱。参数变体不是 12 个独立随机 Minecraft 世界。</p><div class="scroll"><table><tr><th>方法</th><th>满足情境约束</th><th>工作函数进入次数</th><th>正常情境 P50</th><th>正常情境 P95*</th></tr>__SUMMARY__</table></div><p class="muted">* 每方法正常情境只有 12 个样本；P95 使用最近秩，不是稳定性能估计。时间包括编译、启动与线程调度，只描述这次本机执行，不包含模型、网络或游戏任务时长。</p><div class="scroll"><table><tr><th>情境</th><th>最简 Lua</th><th>同等检查 Lua</th><th>BT</th></tr>__SCENARIOS__</table></div>
<p class="callout warning"><b>怎样解释：</b>最简 Lua 没有额外的任务后置检查和监督点，不能代表 Numen 的能力上限。补齐相同检查的 Lua 是强对照；如果它与 BT 表现相同，就没有证明 BT 更可靠。额外树描述和校验还可能更慢。本实验不把结构换一种写法包装成性能突破。</p>
<p><b>当前使用选择：</b>稳定流程继续用现有 Lua。BT 作为复杂组合任务的可选实验模块；没有足够证据把它强制用于每个任务。要评估自动规划质量，后续必须加入真实模型生成与更广的配对任务。</p>
__PLANNING_SECTION__<details><summary>全部 180 次原始执行结果</summary><div class="scroll"><table><tr><th>参数组</th><th>方法</th><th>情境</th><th>实际状态</th><th>工作次数</th><th>本次 ms</th></tr>__RAW__</table></div></details></section>
<section id="tests"><h2>04 / 软件测试与实际游戏服务器</h2><p>新增 BT/执行对照单元用例 30 项，其余为既有回归，不把 2081 项全部算作新功能测试。覆盖：完整树预检、无效引用、非法类型、条件真假、API 延续、权限错误、部分失败不自动改走别的动作、监督点、版本变化、世界变化后拒绝盲目续跑。GameTest：真实世界动作、效果确认、监督边界、避免重复执行、原有停止路径和原生 Lua 对照。</p><p class="muted">服务器平台：Minecraft 1.20.1、Forge 47.4.10 / Fabric Loader 0.15.11；日常游戏环境仍需实机验收。完整双平台日志的通过数为两个平台之和，结构化数据保留各次原始计数；阶段性日志之间有重叠，不累加冒充独立用例。</p><div class="scroll"><table><tr><th>模块</th><th>用例</th><th>失败/错误</th><th>跳过</th></tr>__UNITS__</table></div><h3>本次构建与服务器证据</h3><div class="scroll"><table><tr><th>日志</th><th>服务器必需项通过数</th><th>构建状态</th><th>SHA-256 前缀</th></tr>__LOGS__</table></div>
<h3>失败与修正记录（保留原始失败）</h3><ul><li><b>首轮单测 2 项失败：</b>参数化测试把破坏计划的语句与下一句直接拼接，形成 truelocal / planlocal 标识符。补上换行，测试断言不变。</li><li><b>首轮真实服务器 12 个实例失败：</b>三条新用例各四份误读 Java 字段 isAir，实际 Lua 字段为 is_air，条件返回 nil。BT 拒绝了非布尔检查并停止；按已有接口契约修正用例后验证。</li><li><b>控制流审查：</b>恢复 selector 时，如果之前的分支条件变化，不能悄悄转到另一个世界动作。保存已选分支，失效返回 branch_invalidated，并新增断言后重新验证最终实现。</li><li><b>构建环境：</b>首次使用了缺少依赖的默认 Gradle 缓存；改用项目已有离线缓存，并固定 UTF-8。未更改依赖版本或跳过测试。</li><li><b>模型输出预算：</b>2048 阶段的截断保留为失败；8192 为另一完整实验，不能混挑两轮的成功样本。</li><li><b>源码包字节校验失败：</b>Windows 报告输出换行与 Git 归档不同；仓库全文件文本规则还影响了未声明为二进制的中文 PDF。统一生成文本为 LF，对图中 PDF 单独声明二进制，再核对归档与工作文件；未放松一致性断言。</li></ul>
<p class="callout warning"><b>边界：</b>真实模型只有小规模规划抽样，没有模型驱动的完整 Minecraft 任务对照，没有两个图形客户端联机截图验收，也没有独立统计显著性或跨硬件测量。本报告是工程证据，不是论文级算法优越性证明。</p></section>
<section id="research"><h2>05 / 这是新框架吗？能发论文吗？</h2><p>这是 Numen 上的任务编排扩展。形成框架不等于形成新方法，BT 与 LLM 的结合已有工作。当前结果支持继续探索，但不足以宣称新颖或优于现有方法。</p><ul><li><a href="https://ijcai.org/proceedings/2024/755">LLM + OBTEA · IJCAI 2024</a>：语言意图、形式目标与行为树规划。</li><li><a href="https://ijcai.org/proceedings/2025/980">Code-BT · IJCAI 2025</a>：API 选择、代码生成与 BT 构建。</li><li><a href="https://arxiv.org/abs/2603.01113">From Dialogue to Execution · 2026 预印本</a>：对话规划、BT 长任务与恢复已有相近研究。</li><li><a href="https://www.behaviortree.dev/docs/guides/asynchronous_nodes/">BehaviorTree.CPP 官方文档</a>：长动作必须非阻塞，树结构本身不能防止阻塞。</li></ul><p>更具体的研究方向：多人授权约束下，结合监督需求、计划有效性与执行回执安排对话和重规划。需要同等技能/检查的 Lua 强基线、多模型、多世界种子、真实生成任务，并测成功率、P95 对话/监督延迟、令牌、恢复成本、重复与未授权动作。</p><p><b>Lua 学习说明：</b>Numen 已有临时 Lua 编程和 <code>numen.module.save</code> 持久模块；临时脚本不是自动保存，编译通过也不是技能可靠性的证明。详见实现说明。</p></section>
<section id="release"><h2>06 / 实验包与可复现数据</h2><div class="scroll"><table><tr><th>文件</th><th>字节</th><th>SHA-256</th></tr>__JARS__</table></div><p>实验包保持项目版本号 0.1.5，通过分支、目录与校验值区分；不要与稳定 JAR 同时装入 mods。没有自动替换正在使用的客户端或稳定发布包。</p><p><a href="bt-verification-results.json">完整结构化数据</a> · <a href="behavior-tree-experiment.md">复现步骤 / 使用限制 / 技能保存</a></p><p class="foot">生成：__DATE__<br>基线：__BASELINE__<br>报告生成时 HEAD：__SOURCE__。报告文档可在后续提交单独更新，不宣称所有证据来自尚不存在的最终提交。原始日志保留在本地 build/bt-verification。</p></section></main></html>'''
    replacements = {'__TOTAL__': str(total), '__SUMMARY__': summary_rows, '__SCENARIOS__': scenario_rows,
                    '__RAW__': raw_rows, '__UNITS__': unit_rows, '__LOGS__': log_rows, '__JARS__': jar_rows,
                    '__PLANNING_SECTION__': planning_html,
                    '__DATE__': h(results['generated']), '__BASELINE__': results['baseline'], '__SOURCE__': results['source']}
    for key, value in replacements.items():
        document = document.replace(key, value)
    (OUT / 'bt-verification.html').write_text(document, encoding='utf-8', newline='\n')
    print(json.dumps(dict(units=total, comparison=aggregates, logs=logs, artifacts=artifacts), ensure_ascii=False))


if __name__ == '__main__':
    main()
