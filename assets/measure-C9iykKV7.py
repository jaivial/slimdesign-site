#!/usr/bin/env python3
"""GRSCup landing benchmark. See METHODOLOGY.md before running."""
import argparse
import json
import math
import os
from pathlib import Path
import re
import selectors
import shutil
import subprocess as sp
import tempfile
import threading
import time

HOME = Path.home()
SOURCE = HOME / 'designs/grscup/grscup.sdj'
FIGMA = HOME / 'figma-slimium'
KEY = 'tzKtC31ZXYMlGMh7vAuFTq'
PAGE, FRAME, CHILD = '1:293205', '1:1', '1:2'
ACTIONS = dict(open='Open file', tree='Tree · depth 2', node='Read node', png1='Frame PNG · 1×',
               png2='Frame PNG · 2×', find='Find nodes', edit='Edit opacity',
               separate='20 separate edits', pipeline='20 edits · pipeline')
RAM = [dict(system=system, label=label, mib=mib) for system, label, mib in [
    ('mcp', 'Idle after open', 21.9), ('mcp', '3-page edit workload · peak', 73.9),
    ('mcp', 'Full page walk · peak', 106.9), ('figma', 'One file open', 1264.5),
    ('figma', 'Two files live', 3093.5)]]


def settings(opacity):
    return {'ops': [{'op': 'set', 'id': CHILD, 'props': {'opacity': opacity}}]}


def pipeline(steps):
    return {'steps': [dict(id=f'op{i}', tool=tool, args=args) for i, (tool, args) in enumerate(steps)]}


class Rpc:
    def __init__(self, command, env=None):
        self.proc = sp.Popen(command, env=env, stdin=sp.PIPE, stdout=sp.PIPE)
        self.seq = 0
        self.selector = selectors.DefaultSelector()
        self.selector.register(self.proc.stdout, selectors.EVENT_READ)

    def send(self, method, params=None, notify=False):
        self.seq += 1
        req = dict(jsonrpc='2.0', method=method, params=params or {})
        if not notify:
            req['id'] = self.seq
        self.proc.stdin.write(json.dumps(req).encode() + b'\n')
        self.proc.stdin.flush()
        if notify:
            return None
        if not self.selector.select(timeout=150):
            raise RuntimeError(f'{method}: timed out')
        line = self.proc.stdout.readline()
        if not line:
            raise RuntimeError('MCP exited before replying')
        response = json.loads(line)
        if response.get('id') != self.seq or 'error' in response:
            raise RuntimeError(str(response)[:500])
        return response['result']

    def initialize(self):
        self.send('initialize', dict(protocolVersion='2024-11-05', capabilities={}, clientInfo=dict(name='landing-bench', version='1')))
        self.send('notifications/initialized', notify=True)

    def call(self, name, args=None):
        result = self.send('tools/call', dict(name=name, arguments=args or {}))
        parts = result.get('content', [])
        if result.get('isError'):
            raise RuntimeError(f'{name}: {str(parts)[:500]}')
        texts = [p['text'] for p in parts if p['type'] == 'text']
        value = result.get('structuredContent') or (json.loads(texts[0]) if texts else {})
        if isinstance(value, dict) and ('error' in value or value.get('ok') is False):
            raise RuntimeError(f'{name}: {str(value)[:500]}')
        return value

    def close(self):
        self.selector.close()
        self.proc.stdin.close()
        try:
            self.proc.wait(timeout=20)
        except sp.TimeoutExpired:
            self.proc.kill()
            self.proc.wait()
        self.proc.stdout.close()


def pss_tree(roots):
    total, seen = 0, set()
    while roots:
        pid = roots.pop()
        if pid in seen:
            continue
        seen.add(pid)
        try:
            base = Path('/proc') / str(pid)
            with (base / 'smaps_rollup').open() as rollup:
                total += next(int(line.split()[1]) for line in rollup if line.startswith('Pss:'))
            for task in (base / 'task').iterdir():
                try:
                    roots.extend((task / 'children').read_text().split())
                except FileNotFoundError:
                    pass
        except (OSError, StopIteration):
            pass
    return total / 1024


class Meter:
    def __init__(self):
        self.roots = []
        self.results = {}
        self.tags = None
        self.peak = 0
        self.done = threading.Event()
        self.thread = threading.Thread(target=self.sample, daemon=True)
        self.thread.start()

    def sample(self):
        while not self.done.wait(.02):
            tag = self.tags
            if tag is not None:
                pss = pss_tree([str(pid) for pid in self.roots])
                if tag is self.tags:
                    self.peak = max(self.peak, pss)

    def time(self, action, fn):
        self.peak = 0
        self.tags = object()
        t = time.perf_counter_ns()
        try:
            value = fn()
            ms = (time.perf_counter_ns() - t) / 1e6
        finally:
            self.tags = None
        self.results.setdefault(action, []).append([round(ms, 3), round(self.peak, 2) if self.peak else None])
        return value

    def close(self):
        self.done.set()
        self.thread.join()


def local_mcp(path, rounds, m):
    for i in range(rounds):
        rpc = None
        try:
            def open_file():
                nonlocal rpc
                rpc = Rpc(['slimdesign', 'mcp'])
                m.roots[:] = [rpc.proc.pid]
                rpc.initialize()
                return rpc.call('open_file', dict(path=str(path)))
            m.time('open', open_file)
            queries = [('tree', 'get_metadata', dict(nodeId=PAGE, depth=2)),
                       ('node', 'get_node', dict(nodeIds=[CHILD])),
                       ('png1', 'get_screenshot', dict(nodeIds=[FRAME], scale=1)),
                       ('png2', 'get_screenshot', dict(nodeIds=[FRAME], scale=2)),
                       ('find', 'find_nodes', dict(rootId=PAGE, name='Cover', limit=30)),
                       ('edit', 'update_nodes', settings(.8 if i % 2 == 0 else .9))]
            for action, tool, args in queries:
                m.time(action, lambda: rpc.call(tool, args))
            edits = [('update_nodes', settings(.8 + .1 * (j % 2))) for j in range(20)]
            m.time('separate', lambda: [rpc.call(tool, args) for tool, args in edits])
            m.time('pipeline', lambda: rpc.call('run_pipeline', pipeline(edits)))
            rpc.call('close_file')
        finally:
            if rpc:
                rpc.close()


def local_cli(path, rounds, m):
    def cli(cmd, *args, data=None):
        pro = sp.Popen(['slimdesign', cmd, path, *args], stdin=sp.PIPE if data else None, stdout=sp.PIPE)
        m.roots[:] = [pro.pid]
        try:
            out, _ = pro.communicate(json.dumps(data).encode() if data else None, timeout=150)
        except sp.TimeoutExpired:
            pro.kill()
            pro.communicate()
            raise
        if pro.returncode:
            raise RuntimeError(out[:500].decode(errors='replace'))
        return json.loads(out) if out.strip() else None

    out = str(path.with_suffix('.png'))
    for i in range(rounds):
        m.time('open', lambda: cli('info'))
        m.time('tree', lambda: cli('tree', '--node', PAGE, '--depth', '2'))
        m.time('node', lambda: cli('get', CHILD))
        for d in (1, 2):
            m.time(f'png{d}', lambda: cli('render', '--node', FRAME, '--scale', str(d), '--out', out))
        m.time('find', lambda: cli('pipeline', '--spec', '-', data=pipeline([
            ('find_nodes', dict(rootId=PAGE, name='Cover', limit=30))])))
        m.time('edit', lambda: cli('update', '--spec', '-', data=settings(.8 if i % 2 == 0 else .9)))
        edits = [('update_nodes', settings(.8 + .1 * (j % 2))) for j in range(20)]
        m.time('separate', lambda: [cli('update', '--spec', '-', data=args) for _, args in edits])
        m.time('pipeline', lambda: cli('pipeline', '--spec', '-', data=pipeline(edits)))


def figma_reads(cfg, temp, rounds, m):
    # Use a private copy. No shared editor tabs, selection/page tools or write tools.
    profile = temp / 'profile'
    sp.run(['cp', '-a', '--reflink=auto', cfg.figma_profile, profile], check=True)
    for stale in profile.glob('Singleton*'):
        stale.unlink()
    env = dict(os.environ, SLIM_STATE_DIR=str(temp / 'state'), FIGMA_SESSION=f'landing-bench-{os.getpid()}',
               FIGMA_PROFILE=str(profile), FIGMA_CDP_PORT=str(cfg.port), FIGMA_AUTOSTART='0')
    env.pop('FIGMA_FILE_URL', None)
    (temp / 'state').mkdir()
    slim = ['slimium', '--session', env['FIGMA_SESSION']]
    try:
        # Browser/profile startup is separate from fresh-tab startup; publish both.
        t = time.perf_counter_ns()
        sp.run([FIGMA / 'scripts/start.sh'], env=env, check=True, stdout=sp.DEVNULL)
        startup = round((time.perf_counter_ns() - t) / 1e6, 3)
        browser = json.loads((temp / 'state' / (env['FIGMA_SESSION'] + '.json')).read_text())['pid']
        rpc = Rpc(['node', FIGMA / 'bin/figma-slimium'], env)
        m.roots[:] = [browser, rpc.proc.pid]
        try:
            rpc.initialize()
            if cfg.only == 'figma-edits':
                figma_edits(cfg, rounds, m, rpc)
                return startup
            for _ in range(rounds):
                tab = None
                try:
                    url = f'https://www.figma.com/design/{KEY}' + (f'?node-id={cfg.figma_page.replace(":", "-")}' if cfg.figma_page else '')
                    opened = m.time('open', lambda: rpc.call('open_file', dict(url=url, newTab=True)))
                    tab = opened['tab']
                    if opened['metadata']['currentPageName'] != 'Sistema · Portada':
                        raise RuntimeError('Figma opened on a different page; specify --figma-page 0:1')
                    queries = [('tree', 'get_design_context', dict(depth=2)),
                               ('node', 'get_node', dict(nodeId=cfg.figma_child)),
                               ('png1', 'get_screenshot', dict(nodeIds=[cfg.figma_frame], scale=1, inline=True)),
                               ('png2', 'get_screenshot', dict(nodeIds=[cfg.figma_frame], scale=2, inline=True)),
                               ('find', 'search_nodes', dict(query='Cover', limit=30))]
                    for action, tool, args in queries:
                        value = m.time(action, lambda: rpc.call(tool, dict(file=tab, **args)))
                        if not value:
                            raise RuntimeError(f'{tool}: empty result')
                finally:
                    if tab:
                        rpc.call('close_file', dict(file=tab))
        finally:
            rpc.close()
        return startup
    finally:
        sp.run([*slim, 'stop'], env=env, stdout=sp.DEVNULL, check=False)


def figma_edits(cfg, rounds, m, rpc):
    url = cfg.figma_scratch_url
    key = re.fullmatch(r'https://www\.figma\.com/design/([\w-]+)(?:/[^?#]*)?', url).group(1)
    if key == KEY:
        raise RuntimeError('refusing to edit the original GRSCup file')
    opened = rpc.call('open_file', dict(url=url, newTab=True, select=False))
    tab = opened['tab']
    try:
        if opened['metadata']['fileName'] != 'slimdesign-scratch-bench':
            raise RuntimeError('refusing to edit a file not named slimdesign-scratch-bench')
        def execute(code):
            guard = f"if(figma.fileKey!=={json.dumps(key)} || figma.root.name!=='slimdesign-scratch-bench') throw Error('Wrong scratch file');\n"
            response = rpc.call('execute_code', dict(file=tab, rollback=False, code=guard + code))
            return response['result']

        fixture = execute("""
const cover = figma.currentPage.children.find(n=>n.name==='Cover' && n.type==='FRAME' && n.width===1920 && n.height===1080);
const child = cover?.children.find(n=>n.name==='Fondo · grano' && n.type==='FRAME' && n.width===1920 && n.height===1080);
if (!child) throw Error('Missing GRSCup Cover opacity fixture');
return {id:child.id, opacity:child.opacity};
""")
        def edit(values):
            return execute(f"""
const n=await figma.getNodeByIdAsync({json.dumps(fixture['id'])});
const values={json.dumps(values)};
for(const v of values) n.opacity=v;
if(Math.abs(n.opacity-values.at(-1))>0.00001) throw Error('Opacity did not update');
return {{id:n.id, count:values.length}};
""")

        values = [.9, .8] * 10
        try:
            for _ in range(rounds):
                edit([.9])  # Untimed reset; the first timed opacity must also change.
                m.time('edit', lambda: edit([.8]))
                m.time('separate', lambda: [edit([v]) for v in values])
                m.time('pipeline', lambda: edit(values))
        finally:
            edit([fixture['opacity']])
    finally:
        rpc.call('close_file', dict(file=tab))


def stats(samples):
    times = sorted(ms for ms, _ in samples)
    peaks = [p for _, p in samples if p is not None]
    n = len(times)
    return dict(n=n, median=round((times[(n-1)//2] + times[n//2])/2, 2),
                p95=round(times[math.ceil(.95*n) - 1], 2), peakPss=round(max(peaks), 1) if peaks else None,
                samples=samples)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--rounds', type=int, default=9)
    p.add_argument('--port', type=int, default=31634)
    p.add_argument('--figma-profile', type=Path, help='existing signed-in Chromium profile; copied, never opened in place')
    p.add_argument('--figma-page', default='')
    p.add_argument('--figma-frame', default='171:81225')
    p.add_argument('--figma-child', default='171:81226')
    p.add_argument('--only', choices=['mcp', 'cli', 'figma', 'figma-edits'])
    p.add_argument('--figma-scratch-url', help='dedicated slimdesign-scratch-bench draft containing the exported GRSCup Cover')
    p.add_argument('--output', type=Path, default=Path(__file__).with_name('results.json'))
    cfg = p.parse_args()
    if cfg.rounds < 2 or not 31600 <= cfg.port <= 31799:
        p.error('at least two rounds and an isolated port in 31600–31799 are required')
    if cfg.only == 'figma-edits' and (not cfg.figma_profile or not cfg.figma_scratch_url or
            not re.fullmatch(r'https://www\.figma\.com/design/[\w-]+(?:/[^?#]*)?', cfg.figma_scratch_url)):
        p.error('figma-edits requires a signed-in profile and an explicit scratch Design file URL')
    result = json.loads(cfg.output.read_text()) if cfg.only and cfg.output.exists() else {}
    result.update(ram=RAM, environment=dict(os=os.uname().sysname, kernel=os.uname().release, machine=os.uname().machine),
                  actions=[dict(key=k,label=v) for k,v in ACTIONS.items()])
    result.setdefault('speed', {})
    result.setdefault('unmeasured', {})
    for mode, run in [('mcp', local_mcp), ('cli', local_cli), ('figma', figma_reads)]:
        if cfg.only and cfg.only != mode and not (mode == 'figma' and cfg.only == 'figma-edits'):
            continue
        m = Meter()
        error = None
        try:
            if mode != 'figma' or cfg.figma_profile:
                with tempfile.TemporaryDirectory(prefix='landing-bench-', dir=HOME / '.cache') as d:
                    temp = Path(d)
                    if mode == 'figma':
                        startup = run(cfg, temp, cfg.rounds, m)
                        if cfg.only != 'figma-edits':
                            result['figmaBrowserStartupMs'] = startup
                    else:
                        copy = temp / SOURCE.name
                        sp.run(['cp', '--reflink=auto', SOURCE, copy], check=True)
                        (temp / 'grscup.images').symlink_to(SOURCE.parent / 'grscup.images', target_is_directory=True)
                        run(copy, cfg.rounds, m)
            else:
                error = 'no private signed-in profile supplied'
        except (RuntimeError, ValueError, OSError, sp.SubprocessError) as exc:
            error = str(exc)
        finally:
            m.close()
        fresh = {k:stats(v) for k,v in m.results.items()}
        if cfg.only == 'figma-edits':
            if error or set(fresh) != {'edit', 'separate', 'pipeline'}:
                raise SystemExit(error or 'Incomplete Figma edit observations; results not changed')
            result['speed'].setdefault('figma', {}).update(fresh)
        else:
            result['speed'][mode] = fresh
        if error:
            result['unmeasured'][mode] = error
        else:
            result['unmeasured'].pop(mode, None)
        cli_peaks = [row['peakPss'] for row in result['speed'].get('cli', {}).values() if row['peakPss'] is not None]
        if cli_peaks:
            result['ram'] = [*RAM[:3], dict(system='cli', label='Action runs · sampled peak', mib=max(cli_peaks)), *RAM[3:]]
        cfg.output.write_text(json.dumps(result, indent=2, ensure_ascii=False) + '\n')
        print(mode, {k: v['median'] for k,v in result['speed'][mode].items()}, error or '', flush=True)


if __name__ == '__main__':
    main()
