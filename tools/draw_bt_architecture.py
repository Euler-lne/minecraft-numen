"""Draw the proposed Numen task-orchestration extension; no runtime code is changed."""
from pathlib import Path
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
from matplotlib.patches import FancyBboxPatch, FancyArrowPatch
from matplotlib.path import Path as MPath
from matplotlib.font_manager import FontProperties

OUT = Path(__file__).resolve().parents[1] / 'assets' / 'diagrams' / 'bt'
OUT.mkdir(parents=True, exist_ok=True)
ZH = FontProperties(fname=r'C:\Windows\Fonts\msyh.ttc')
EN = FontProperties(family='DejaVu Sans')
plt.rcParams.update({'svg.fonttype':'none', 'pdf.fonttype':42})


def draw(lang):
    zh = lang == 'zh'
    font = ZH if zh else EN
    fig, ax = plt.subplots(figsize=(13, 11.4), dpi=180)
    fig.patch.set_facecolor('white')
    ax.set(xlim=(0,1200), ylim=(1080,0))
    ax.axis('off')
    fig.subplots_adjust(left=.015,right=.995,top=.99,bottom=.01)
    ink, muted, line = '#26303a','#58616b','#4b525a'
    def text(x,y,s,size=12,weight='normal',ha='center',color=ink,rotation=0):
        return ax.text(x,y,s,fontproperties=font,fontsize=size,fontweight=weight,
                       ha=ha,va='center',color=color,linespacing=1.6,rotation=rotation)
    def box(x,y,w,h,fill,edge,dash=False):
        ax.add_patch(FancyBboxPatch((x,y),w,h,boxstyle='round,pad=0,rounding_size=10',
                                  facecolor=fill,edgecolor=edge,linewidth=1.2,
                                  linestyle=(0,(5,3)) if dash else '-'))
    def arrow(points,dash=False):
        path=MPath(points,[MPath.MOVETO]+[MPath.LINETO]*(len(points)-1))
        ax.add_patch(FancyArrowPatch(path=path,arrowstyle='-|>',mutation_scale=13,
                                    linewidth=1.3,color=line,fill=True,
                                    linestyle=(0,(4,3)) if dash else '-'))
    title='Numen + 行为树任务编排扩展' if zh else 'Numen + Behavior Tree Task Orchestration'
    text(585,27,title,19,'bold')
    text(585,62,'方案图 · 实线：保留已有能力　虚线：拟新增　性能尚待实验验证' if zh else
         'Proposed design  |  Solid: retained components  |  Dashed: proposed additions',10,color=muted)

    box(70,100,1030,96,'#eee8f5','#8d6ab9')
    text(585,130,'大语言模型（LLM）｜已有' if zh else 'Large Language Model (LLM) | existing',15,'bold')
    text(585,166,'理解自然语言 · 生成／修补计划 · 监督与解释' if zh else
         'Interpret language · generate / repair plans · supervise and explain',11,color=muted)
    arrow([(585,196),(585,263)])
    text(603,232,'结构化目标与子计划' if zh else 'Structured goals and subplans',10,ha='left',color=muted)

    box(70,267,1030,268,'#eff8f5','#41947e',True)
    text(93,301,'拟新增：任务编排层（BT + 执行契约）' if zh else
         'Proposed: task orchestration (BT + execution contracts)',14,'bold',ha='left')
    text(93,334,'基于结构化状态检查可执行性；自然语言语义仍由 LLM 判断' if zh else
         'Check structured state; natural-language interpretation stays with the LLM',10,ha='left',color=muted)
    blocks=[(94,292,'技能与契约检查' if zh else 'Skill / contract checks',
             '能力匹配 · 前置条件\n目标与参数有效性' if zh else 'Capability fit · preconditions\nValid goals and arguments'),
            (406,336,'行为树执行器' if zh else 'Behavior tree executor',
             '顺序 · 分支 · 超时 · 恢复\n异步节点，不阻塞游戏 tick' if zh else 'Sequence · fallback · timeout\nNon-blocking action nodes'),
            (762,314,'计划有效性监控' if zh else 'Plan validity monitor',
             '进度回执 · 计划版本\n失效或需监督时请求模型' if zh else 'Receipts · plan version\nRequest repair / supervision')]
    for x,w,heading,body in blocks:
        box(x,367,w,115,'white','#a1cbbc',True)
        text(x+w/2,394,heading,12,'bold')
        text(x+w/2,440,body,10,color=muted)
    arrow([(386,425),(406,425)])
    arrow([(742,425),(762,425)])
    text(585,508,'条件满足且到达监督点之前：本地持续执行，不逐动作请求模型' if zh else
         'Run locally while valid; consult the model at required supervision checkpoints',10,color=muted)

    arrow([(485,535),(485,615)])
    text(465,575,'复用模块／受约束脚本' if zh else 'Modules / constrained scripts',10,ha='right',color=muted)
    arrow([(969,535),(969,615)])
    text(985,575,'工具叶节点' if zh else 'Tool leaves',10,ha='left',color=muted)
    box(70,620,758,140,'#e6eff9','#4383c3')
    text(91,650,'Lua API + 可复用模块｜已有' if zh else 'Lua API + reusable modules | existing',13,'bold',ha='left')
    text(91,680,'在沙箱内组合原子操作；脚本可循环执行并等待任务回执' if zh else
         'Compose atomic APIs in a sandbox; resume scripts on task results',10,ha='left',color=muted)
    for x,w,label in [(92,160,'numen.scan'),(264,160,'numen.move'),(436,160,'numen.work'),(608,194,'Lua modules / …')]:
        box(x,707,w,32,'white','#a6c2e5')
        text(x+w/2,723,label,10)
    box(844,620,256,140,'#fff0e0','#d48b45')
    text(972,653,'Java API｜已有' if zh else 'Java API | existing',13,'bold')
    text(972,689,'原有工具／插件接口' if zh else 'Tools / plugin interfaces',10,color=muted)
    box(865,707,214,32,'white','#e8bb90')
    text(972,723,'skill / tools / …',10)
    arrow([(449,760),(449,820)])
    arrow([(972,760),(972,820)])
    box(70,824,1030,100,'#f1f3f5','#8d969e')
    text(585,853,'世界动作统一执行入口｜保留原实现' if zh else 'Shared execution path for world actions | retained',13,'bold')
    text(585,889,'共享行动审批／权限检查 → 任务槽 → 身体调度（避险反射优先）' if zh else
         'Owner approval / permissions → task slots → body arbitration (survival reflexes first)',10,color=muted)
    arrow([(585,924),(585,965)])
    box(70,970,1030,76,'#e9f3e5','#659b53')
    text(585,995,'Minecraft 世界与真实同伴实体' if zh else 'Minecraft world and the companion entity',13,'bold')
    text(585,1025,'逐 tick 执行动作；观察结果、错误与环境变化' if zh else
         'Tick-driven actions; observations, errors and world changes',10,color=muted)
    arrow([(1100,1008),(1150,1008),(1150,425),(1076,425)],True)
    text(1171,737,'执行回执 / 当前结构化状态' if zh else
         'Execution receipts / structured state',10,color=muted,rotation=90)
    arrow([(1076,391),(1150,391),(1150,149),(1100,149)],True)
    text(1171,270,'完成 / 修复 / 需监督' if zh else
         'Completion / repair / supervision',10,color=muted,rotation=90)
    for extension in ['png','svg','pdf']:
        path = OUT/f'numen-bt-proposal-{lang}.{extension}'
        fig.savefig(path,dpi=180,facecolor='white')
        if extension == 'svg':
            path.write_text('\n'.join(line.rstrip() for line in path.read_text(encoding='utf-8').splitlines())+'\n',
                            encoding='utf-8',newline='\n')
    plt.close(fig)


if __name__=='__main__':
    draw('zh')
    draw('en')
    print('Created Chinese and English PNG / SVG / PDF proposal diagrams.')
