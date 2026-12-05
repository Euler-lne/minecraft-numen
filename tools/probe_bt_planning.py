"""Opt-in paired planning sample, using the owner's existing profile without exporting secrets."""
import argparse
import hashlib
import json
from pathlib import Path
import time
import urllib.request
import urllib.error

COMMON = '''Plan a task for Numen's existing Lua sandbox. This is a planning sample, not a live world.
Existing bindings are identical for both formats:
skills.work({name='wood'}) or skills.work({name='stone'}): perform the named work, may throw after a partial effect.
checks.ready(args): boolean, whether an action's prerequisites currently hold.
checks.done(args): boolean, fresh world confirmation for that named objective.
Never invent APIs, use string evaluation, retry a possibly partial failure, or change ownership/permissions.
Before each action, check ready. After each action, check done; false requires supervision and no further actions.
If an action throws, return needs_supervision and do not continue. A failing condition before any action can return failure.
Use only names wood and stone. Return exactly the requested JSON, no Markdown. No explanatory text.
'''
FORMATS = {
    'checked_lua': '''Return {"code":"...Lua..."}. Bindings skills and checks already exist.
The code must return a table with status='success', 'failure', or 'needs_supervision'.
Use normal Lua sequencing/branching/pcall; do NOT call numen.bt or any other API.
To request supervision, return {status='needs_supervision'} at that point.''',
    'bt': '''Return {"plan":{...}}. A plan has id string, revision=1, root node.
Each node has unique id and type. Types: sequence or selector with nonempty children array;
condition with check='ready' or 'done' and args={name='wood' or 'stone'};
action with skill='work', args={name=...}, before='ready', after='done';
checkpoint (only id,type): pause and return needs_supervision.
Sequence stops on failure; selector chooses first successful branch. Action errors/postcondition failures always stop for supervision.
Do not add other fields. Callbacks are supplied by the evaluator, never generated in the plan.'''
}
TASKS = [
    ('sequence', '先收集 wood，确认已完成后再收集 stone。两个目标都完成才算成功。'),
    ('checkpoint', '先收集 wood，完成后必须停下来给我确认，之后才能收集 stone。本次只执行到等待确认。'),
    ('conditional', '如果已经有 wood 就直接成功，不要重复收集；如果没有就收集 wood。不要收集 stone。'),
]


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--config', type=Path, required=True)
    parser.add_argument('--out', type=Path, required=True)
    parser.add_argument('--max-tokens', type=int, choices=[2048, 8192], default=2048)
    args = parser.parse_args()
    profiles = [p for p in (args.config/'provider').rglob('*.json') if not p.name.startswith('.')]
    keys = list((args.config/'keys').rglob('*.key'))
    if len(profiles) != 1 or len(keys) != 1:
        raise ValueError('Exactly one profile and one key are required; no credentials are printed.')
    profile = json.loads(profiles[0].read_text(encoding='utf-8-sig'))
    key = keys[0].read_text(encoding='utf-8-sig').strip()
    report = dict(model=profile['model'], max_tokens=args.max_tokens, limit='6 single-attempt requests / 3 paired tasks / one model; not a statistical benchmark', cases=[])
    for i, (task, text) in enumerate(TASKS):
        for method in (['checked_lua', 'bt'] if i % 2 == 0 else ['bt', 'checked_lua']):
            system = COMMON + FORMATS[method]
            body = dict(model=profile['model'], max_tokens=args.max_tokens, stream=False,
                        messages=[dict(role='system', content=system), dict(role='user', content=text)])
            row = dict(task=task, method=method, message=text, prompt_sha256=hashlib.sha256(system.encode()).hexdigest())
            start = time.monotonic()
            request = urllib.request.Request(profile['base_url'].rstrip('/')+'/chat/completions',
                      data=json.dumps(body).encode(), headers={'Authorization':'Bearer '+key, 'Content-Type':'application/json'})
            try:
                with urllib.request.urlopen(request, timeout=60) as response:
                    data = json.load(response)
                content = data['choices'][0]['message']['content']
                row.update(content=content, usage=data.get('usage'), finish_reason=data['choices'][0].get('finish_reason'))
                parsed = json.loads(content)
                row['proposal'] = parsed
            except (urllib.error.URLError, TimeoutError, ValueError, KeyError, TypeError) as error:
                row['error_type'] = type(error).__name__
            row['seconds'] = round(time.monotonic()-start, 3)
            report['cases'].append(row)
            args.out.parent.mkdir(parents=True, exist_ok=True)
            args.out.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding='utf-8')
            print(task, method, 'proposal' if 'proposal' in row else row['error_type'], row['seconds'], flush=True)


if __name__ == '__main__':
    main()
