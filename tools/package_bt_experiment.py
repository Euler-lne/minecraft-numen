"""Package the optional BT experiment separately from the stable LAN/voice releases."""
from pathlib import Path
import io
import hashlib
import json
import shutil
import subprocess
import zipfile

from package_numen_lan import sha

REPO = Path(__file__).resolve().parents[1]
OUT = REPO.parent / 'Numen-voice' / 'releases'
FOLDER = OUT / 'experimental-bt'


def main():
    if subprocess.check_output(['git', 'status', '--porcelain', '--untracked-files=no'], cwd=REPO).strip():
        raise RuntimeError('Commit the source and report before packaging; the source archive must match HEAD.')
    source_commit = subprocess.check_output(['git', 'rev-parse', 'HEAD'], cwd=REPO, text=True).strip()
    FOLDER.mkdir(parents=True, exist_ok=True)
    mods = []
    for loader in ['forge', 'fabric']:
        jars = list((REPO / 'build/release' / loader).glob('*.jar'))
        if len(jars) != 1:
            raise RuntimeError('Expected one production JAR per loader.')
        jar = jars[0]
        with zipfile.ZipFile(jar) as archive:
            assert archive.testzip() is None
            assert archive.read('numen/modules/numen/bt.lua') == (REPO/'numen/common/src/main/resources/numen/modules/numen/bt.lua').read_bytes()
            assert archive.read('numen/skills/numen/behavior_planning/SKILL.md') == (REPO/'numen/common/src/main/resources/numen/skills/numen/behavior_planning/SKILL.md').read_bytes()
        target = FOLDER / loader / jar.name
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(jar, target)
        mods.append(dict(loader=loader, file=target.relative_to(FOLDER).as_posix(), sha256=sha(target)))
    for name in ['bt-verification.html', 'bt-verification-results.json', 'behavior-tree-experiment.md']:
        target = FOLDER / 'docs' / name
        target.parent.mkdir(exist_ok=True)
        shutil.copy2(REPO/'docs'/name, target)
    shutil.copytree(REPO/'assets/diagrams/bt', FOLDER/'assets/diagrams/bt', dirs_exist_ok=True)
    sources = FOLDER / 'source'
    sources.mkdir(exist_ok=True)
    source = sources / 'minecraft-numen-source.zip'
    subprocess.run(['git', 'archive', '--format=zip', '--prefix=minecraft-numen/', '--output='+str(source), 'HEAD'], cwd=REPO, check=True)
    for name in ['LICENSE', 'licenses/GPL-3.0.txt', 'licenses/ASSETS.txt']:
        shutil.copy2(REPO/name, sources/Path(name).name)
    evidence = FOLDER/'evidence'
    evidence.mkdir(exist_ok=True)
    with zipfile.ZipFile(evidence/'software-evidence.zip', 'w', zipfile.ZIP_DEFLATED, compresslevel=6) as archive:
        for path in sorted((REPO/'build/bt-verification').glob('*.log')):
            archive.write(path, 'logs/'+path.name)
        for module in ['ai','script','agent','numen-api/common','numen/common']:
            for path in sorted((REPO/module/'build/test-results/test').glob('TEST-*.xml')):
                archive.write(path, 'unit-xml/'+module+'/'+path.name)
        for name in ['layout-checks.json','artifacts.json']:
            archive.write(REPO/'build/bt-verification'/name, name)
    report = json.loads((REPO/'docs/bt-verification-results.json').read_text(encoding='utf-8'))
    manifest = dict(flavor='optional-bt-experiment', minecraft='1.20.1', numen_version='0.1.5', protocol=10,
                    branch='codex/bt-orchestration-1.20.1', source_commit=source_commit,
                    runtime_source_commit=report['source'], baseline_commit=report['baseline'],
                    mods=mods, source_sha256=sha(source), contains_voice_runtime=False)
    (FOLDER/'release.json').write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding='utf-8')
    (FOLDER/'README.md').write_text('''# Numen BT experiment / 1.20.1

这是任务级 BT 编排实验包。稳定共享版继续作为默认对照，未自动替换游戏中的模组。

## 安装与试用

1. 保存并完全退出游戏，备份当前 Numen JAR。
2. Forge 用户取 forge/ 中的一份 JAR；Fabric 用户取 fabric/ 中的一份 JAR（Fabric Loader 至少 0.15.11）。不要把两个加载器的包都装进去，也不要同时放两份 Numen。
3. 房主和参加测试的朋友使用同一份对应加载器的实验版，原有模型/共享/语音配置继续使用。此包不含语音工具，NumenVoice 无需为本实验重装或重新填写房主 Key。
4. 在游戏中让 AI 读取 behavior_planning 技能，再用 numen.bt.run 组织一个带结果检查和监督点的小任务；它是可选能力，没有强制把每个任务改成 BT，也没有新增 BT 编辑界面。
5. 使用 docs/bt-verification.html 查看对照数据与边界。要恢复稳定版，退出游戏后换回备份 JAR。

## 结论与限制

同等检查的 Lua 与 BT 均满足此次确定性执行约束；BT 在小任务上还有沙箱开销，未证明普遍更快或更可靠。真实模型只是小样本、世界替身测试，不是完整游戏任务对照。

长技能仍沿用原有异步执行、危险反射和停止通道。任务中需要更频繁监督时应拆分技能；本实验不自动持久化运行中的树，也不盲目重放中断的世界动作。访客行动仍须主人批准，journal 不提供授权。

新写的临时 Lua 不会自动成为持久技能。需要复用时通过 numen.module.save 显式保存，语法检查通过也不代表行为正确。

文档中的架构图是目标方案；本包实现的是有界子集。详细限制与论文依据见 docs/behavior-tree-experiment.md。source/ 内含对应源码与许可证，evidence/software-evidence.zip 保留单测 XML、原始测试日志及失败记录，release.json 和 checksums.sha256 用于核对身份。
''', encoding='utf-8')
    files = sorted(p for p in FOLDER.rglob('*') if p.is_file() and p.name != 'checksums.sha256')
    forbidden = {'.git', 'keys', 'settings.json', 'credentials.dpapi', 'runtime', 'backups', '__pycache__'}
    for path in files:
        if forbidden.intersection(part.lower() for part in path.relative_to(FOLDER).parts) or path.suffix in ['.key', '.dpapi', '.log']:
            raise RuntimeError('Private or generated runtime file in experiment package.')
    (FOLDER/'checksums.sha256').write_text(''.join(sha(p)+'  '+p.relative_to(FOLDER).as_posix()+'\n' for p in files), encoding='utf-8')
    package = OUT / 'Numen-BT-Experiment-1.20.1.zip'
    with zipfile.ZipFile(package, 'w', zipfile.ZIP_DEFLATED, compresslevel=6) as archive:
        for path in sorted(p for p in FOLDER.rglob('*') if p.is_file()):
            archive.write(path, 'Numen-BT-Experiment/'+path.relative_to(FOLDER).as_posix())
    with zipfile.ZipFile(package) as archive:
        assert archive.testzip() is None
        for line in archive.read('Numen-BT-Experiment/checksums.sha256').decode('utf-8').splitlines():
            digest, name = line.split('  ', 1)
            assert hashlib.sha256(archive.read('Numen-BT-Experiment/'+name)).hexdigest() == digest, name
        with zipfile.ZipFile(io.BytesIO(archive.read('Numen-BT-Experiment/source/minecraft-numen-source.zip'))) as code:
            assert code.testzip() is None
            assert code.read('minecraft-numen/docs/bt-verification.html') == (REPO/'docs/bt-verification.html').read_bytes()
            for path in (REPO/'assets/diagrams/bt').iterdir():
                assert code.read('minecraft-numen/'+path.relative_to(REPO).as_posix()) == path.read_bytes(), path.name
            module='numen/common/src/main/resources/numen/modules/numen/bt.lua'
            assert code.read('minecraft-numen/'+module) == (REPO/module).read_bytes()
    package.with_suffix('.sha256.txt').write_text(sha(package)+'  '+package.name+'\n', encoding='ascii')
    print(json.dumps(dict(package=str(package), MiB=round(package.stat().st_size/1048576, 2), source_commit=source_commit,
                          sha256=sha(package), files_verified=len(files)), ensure_ascii=False))


if __name__ == '__main__':
    main()
