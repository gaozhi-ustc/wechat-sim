#!/usr/bin/env python3
"""starred_supervise: send the current (first) favorite to every starred friend, restarting send_starred.py until done.

send_starred.py walks the Contacts 'Starred' section; any hiccup (WeChat window rebuilt, a transient dialog, a stale
frame) makes it stop part-way. This supervisor runs it --from-top first, then --from-current after every run that
processed rows (the send ledger dedupes, so nobody gets the link twice). A run that hangs (no new contact for 240 s)
is killed; a transient "Log out?" dialog is dismissed (Cancel). Unresolved ledger rows (PREPARED/DISPATCHING/UNKNOWN)
left by a killed run are marked UNCERTAIN, which send_starred skips. Stops after 5 consecutive runs without a row.

Usage: python3 -I starred_supervise.py LOG [--text-file FILE] [--status STATUS.jsonl] [--from-current]
Env: WX_SITE, WX_ACCOUNT, WX_LEDGER, WX_LOCK, DISPLAY (as for send_starred.py); WX_STAR_LEDGER defaults to
p1_live/ledger_star_assfox.sqlite3. Exit 0 = walked the whole Starred section (or nothing left to do), 4 = gave up.
"""
import argparse
import json
import os
import sqlite3
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
EVIDENCE = os.path.join(HERE, 'evidence')
MAX_ATTEMPTS = 400
STALL_S = 240


def note(status, **kw):
    kw.setdefault('t', time.time())
    with open(status, 'a') as f:
        f.write(json.dumps(kw, ensure_ascii=False, default=str) + '\n')


def batch_dirs(t0):
    out = []
    for n in os.listdir(EVIDENCE):
        d = os.path.join(EVIDENCE, n)
        if n.startswith('batch_') and n.endswith('_send') and os.path.getmtime(d) >= t0 - 5:
            out.append(d)
    return sorted(out, key=os.path.getmtime)


def newest_result(t0):
    rs = [os.path.join(d, 'result.json') for d in batch_dirs(t0)]
    rs = [r for r in rs if os.path.exists(r) and os.path.getmtime(r) >= t0 - 5]
    if not rs:
        return {}
    try:
        return json.load(open(max(rs, key=os.path.getmtime)))
    except ValueError:
        return {}


def last_contact_t(t0):
    ds = batch_dirs(t0)
    if not ds:
        return None
    try:
        with open(os.path.join(ds[-1], 'events.jsonl'), 'rb') as f:
            f.seek(0, 2)
            f.seek(max(0, f.tell() - 20000))
            tail = f.read().decode('utf-8', 'ignore')
    except OSError:
        return None
    for line in reversed(tail.splitlines()):
        if '"kind": "contact"' in line:
            try:
                return json.loads(line).get('t')
            except ValueError:
                continue
    return None


def resolve_unresolved():
    db = sqlite3.connect(os.environ['WX_LEDGER'])
    rows = db.execute("SELECT op_key FROM ops WHERE state IN ('PREPARED','DISPATCHING','UNKNOWN')").fetchall()
    for (k,) in rows:
        db.execute("UPDATE ops SET state='UNCERTAIN', updated=? WHERE op_key=?", (time.time(), k))
    db.commit()
    return len(rows)


DISMISS = r'''
import sys, time
sys.path.insert(0, '.')
import wxio
o = wxio.observe()
for p in [w for w in o['wechat'] if w['id'] != o['main']['id']]:
    b = p['geom']
    im = wxio.ImageGrab.grab(xdisplay=':1').convert('RGB')
    c = [bb for t, s, bb in wxio.ocr(im, (b['x'], b['y'], b['w'], b['h'])) if t.strip().lower() == 'cancel']
    if c:
        wxio.X().click(c[0][0] + c[0][2] // 2, c[0][1] + c[0][3] // 2)
        time.sleep(1.0)
        print('dismissed')
'''


def dismiss():
    """Close a transient WeChat confirm dialog ("Log out?") with Cancel; no-op when there is none."""
    try:
        subprocess.run(['python3', '-I', '-c', DISMISS], cwd=HERE, timeout=60)
    except subprocess.TimeoutExpired:
        pass


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('log')
    ap.add_argument('--text-file')
    ap.add_argument('--status', default=os.path.join(EVIDENCE, 'starred_supervise.jsonl'))
    ap.add_argument('--from-current', action='store_true')
    a = ap.parse_args()
    os.environ.setdefault('WX_STAR_LEDGER', os.path.join(HERE, 'ledger_star_assfox.sqlite3'))
    note(a.status, kind='begin', resolved=resolve_unresolved())
    mode, idle = ('from-current' if a.from_current else 'from-top'), 0
    for attempt in range(1, MAX_ATTEMPTS + 1):
        args = ['python3', '-I', 'send_starred.py', '--send']
        args += ['--text-file', a.text_file] if a.text_file else []
        args += ['--from-current'] if mode == 'from-current' else []
        t0 = time.time()
        note(a.status, kind='attempt', n=attempt, mode=mode)
        with open(a.log, 'a') as lf:
            lf.write('\n===== attempt %d (%s) %s =====\n' % (attempt, mode, time.strftime('%F %T')))
            lf.flush()
            p = subprocess.Popen(args, cwd=HERE, stdout=lf, stderr=subprocess.STDOUT)
            seen = t0
            while p.poll() is None:
                time.sleep(5)
                t = last_contact_t(t0)
                if t and t > seen:
                    seen = t
                if time.time() - seen > STALL_S:
                    note(a.status, kind='stall_kill', attempt=attempt, idle_s=round(time.time() - seen))
                    p.terminate()
                    try:
                        p.wait(timeout=25)
                    except subprocess.TimeoutExpired:
                        p.kill()
                        p.wait()
                    dismiss()
                    break
        res = newest_result(t0)
        rows = res.get('contacts') or []
        tail = res.get('tail') or {}
        sent = sum(1 for c in rows if c.get('outcome') == 'SEND_CLICKED')
        note(a.status, kind='attempt_done', n=attempt, rc=p.returncode, rows=len(rows), sent=sent,
             complete=tail.get('complete'), stopped=str(tail.get('stopped'))[:120])
        # --from-current never reaches header_count occurrences: a clean exit after rows means it hit the end
        if tail.get('complete') is True or (p.returncode == 0 and rows):
            note(a.status, kind='done', attempts=attempt)
            return 0
        if rows:
            idle, mode = 0, 'from-current'
        else:
            idle += 1
            resolve_unresolved()
            dismiss()
            if idle >= 5:
                note(a.status, kind='gave_up', reason='five consecutive runs without a row')
                return 4
        time.sleep(15)
    note(a.status, kind='gave_up', reason='attempt limit')
    return 4


if __name__ == '__main__':
    sys.exit(main())
