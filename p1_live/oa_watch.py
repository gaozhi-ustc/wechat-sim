"""oa_watch: daily check of an official account; favorite its newest article and push it to the recorded groups.

User instruction 2026-12-01: every day at 17:00 look at the official account (default '心术通识AI Lab', formerly '高志创业笔记'); if its newest
*article* (the 文章 tab -- image posts / 贴图 do not count) is not in Favorites yet, add it to Favorites and send it
to all recorded groups (send_groups.py --roster, link only).
User instruction 2026-12-06: after favoriting, send it to every starred friend instead (starred_supervise.py ->
send_starred.py), no group send.
User instruction 2026-12-07: back to groups only (the daily run does not send to starred friends);
WX_OA_TARGET=starred selects the starred send. A one-day follow-up text goes in oa_text_YYYYMMDD.txt (git-ignored):
when the file for today exists, every link is followed by that text in the same chat.

Flow (all OCR, no LLM):
  1. Favorites tab: read the visible favorite titles; together with every campaign title in the send ledger this is
     the "already favorited" set.
  2. Chats search -> 'Official Accounts' result -> the account's chat window -> profile icon -> the in-app browser
     opens the profile page -> 文章 tab -> click the newest article -> read its full title from the article page.
  3. Title already known -> close the windows, done (NO_NEW).
  4. Otherwise Ctrl+D in the article (menu: Favorites Ctrl+D), close the windows, and re-read Favorites: the first
     favorite must now be that article (else stop, nothing is sent).
  5. starred_supervise.py (send_starred.py --send, restarted until the Starred section is done; ~2.5 h) or, with
     WX_OA_TARGET=groups (default), send_groups.py --send --roster ROSTER. Both do their own campaign/ledger/do-not-send
     checks and re-read the first favorite, which is the article just added.

Usage: python3 -I oa_watch.py [--check-only | --retry]    (--check-only: steps 1-3 only, never favorites or sends)
--retry (cron 17:10..17:50): do nothing if today already finished (NO_NEW, or FAVORITED and sent); if today's last
run favorited the article but the send failed, only re-run the send (it dedupes by campaign); otherwise
(17:00 run STOPped: WeChat not running/logged out, lock busy, OCR miss...) run the full flow again. A retry exits
at once while an earlier oa_watch run is still going (OA_LOCK; the starred send takes hours).
Env: as send_groups (WX_SITE, WX_ACCOUNT, WX_LEDGER, WX_LOCK); WX_OA_NAME (account), WX_OA_TARGET (groups |
starred, default groups), WX_OA_ROSTER (groups only, default roster_1119.json), WX_OA_TEXT_FILE (optional follow-up text, sent right after each
link; default oa_text_YYYYMMDD.txt for today when it exists).
Every run appends one line to evidence/oa_watch.jsonl.
"""
import ctypes
import difflib
import fcntl
import json
import os
import re
import sqlite3
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import wxio  # noqa: E402
import batch_v2 as bv  # noqa: E402
import send_groups as sg  # noqa: E402

OA_NAME = os.environ.get('WX_OA_NAME', '心术通识AI Lab')  # renamed from 高志创业笔记 (2026-12-05)
ROSTER = os.environ.get('WX_OA_ROSTER', 'roster_1119.json')
TEXT_FILE = os.environ.get('WX_OA_TEXT_FILE')
if not TEXT_FILE and os.path.exists(os.path.join(HERE, time.strftime('oa_text_%Y%m%d.txt'))):
    TEXT_FILE = time.strftime('oa_text_%Y%m%d.txt')
TARGET = os.environ.get('WX_OA_TARGET', 'groups')
OA_LOCK = os.path.join(os.path.dirname(os.environ.get('WX_LOCK', '/tmp/x')), 'oa_watch.lock')
LOG = os.path.join(HERE, 'evidence', 'oa_watch.jsonl')
FAV_LIST = (61, 33, 1027, 700)          # Favorites tab: search box, header and the first few cards
OA_PROFILE_ICON = 33                    # account chat window: profile icon at (w - 33, 56)
OA_CLOSE = (24, 17)                     # account chat window: close button at (w - 24, 17)
BROWSER_CLOSE = (29, 21)                # in-app browser: close button at (w - 29, 21)


def canon(s):
    return re.sub(r'[\s"“”\'‘’()（）<>《》:：,，.。!！?？、|·…\-—_【】\[\]]+', '', s or '').lower()


def same_name(a, b):
    """Account names compare after canon(); OCR reads 'AI' as 'Al', so l and i count as the same letter."""
    return canon(a).replace('l', 'i') == canon(b).replace('l', 'i')


def same_title(a, b):
    """OCR-tolerant: equal, a truncated prefix ('...') of the other, or nearly equal."""
    a, b = canon(a), canon(b)
    if not a or not b:
        return False
    if a == b:
        return True
    n = min(len(a), len(b))
    if n >= 10 and difflib.SequenceMatcher(None, a[:n], b[:n]).ratio() >= 0.85:
        return True
    return difflib.SequenceMatcher(None, a, b).ratio() >= 0.85


class Watch:
    def __init__(self):
        self.x = wxio.X()
        xx = self.x.x      # x_activate needs these, or the Display* is truncated to an int -> segfault
        xx.XRaiseWindow.argtypes = [ctypes.c_void_p, ctypes.c_ulong]
        xx.XSetInputFocus.argtypes = [ctypes.c_void_p, ctypes.c_ulong, ctypes.c_int, ctypes.c_ulong]
        xx.XFlush.argtypes = [ctypes.c_void_p]
        xx.XResizeWindow.argtypes = [ctypes.c_void_p, ctypes.c_ulong, ctypes.c_uint, ctypes.c_uint]
        self.rec = dict(t=time.time(), account=OA_NAME)

    def fix_size(self):
        """the main window can come back a few dozen px narrower after the OA/browser windows (seen 12-01:
        1066 vs 1088) and send_groups then refuses to start; put it back to the calibrated size."""
        o = wxio.observe()
        g = o['main']['geom']
        if (g['w'], g['h']) != tuple(bv.MAIN_SIZE):
            self.x.x.XResizeWindow(self.x.d, o['main']['id'], bv.MAIN_SIZE[0], bv.MAIN_SIZE[1])
            self.x.x.XFlush(self.x.d)
            time.sleep(1.0)
            self.rec['resized'] = [g['w'], g['h']]

    # ------------------------------------------------------------------ low level
    def key(self, name, mods=()):
        sg.GroupSendEngine.key(self, name, mods)

    def set_clipboard(self, text):
        sg.GroupSendEngine.set_clipboard(self, text)

    def paste(self, text):
        sg.GroupSendEngine.paste(self, text)

    def grab(self):
        return wxio.ImageGrab.grab(xdisplay=':1').convert('RGB')

    def ocr(self, box, im=None):
        """box is screen-absolute [x, y, w, h]; -> [(text, x, y)] relative to the box, top-down."""
        im = im or self.grab()
        out = sorted([(t.strip(), b[0] - box[0], b[1] - box[1]) for t, s, b in wxio.ocr(im, box)],
                     key=lambda r: r[2])
        # boxes on one visual line can differ by a few px in y ('【高通NPU03】' + rest, 12-02): group them into
        # rows first, then left to right, or a title is reassembled out of order
        keyed, row_y = [], None
        for r in out:
            if row_y is None or r[2] - row_y > 10:
                row_y = r[2]
            keyed.append((row_y, r[1], r))
        return [r for _, _, r in sorted(keyed, key=lambda k: (k[0], k[1]))]

    def poll(self, what, fn, timeout=12.0, every=0.6):
        t0, err = time.time(), None
        while time.time() - t0 < timeout:
            try:
                r = fn()
                if r is not None:
                    return r
            except wxio.Stop:
                raise
            except Exception as e:      # noqa: BLE001 -- not ready yet
                err = e
            time.sleep(every)
        raise wxio.Stop('%s not ready within %.0fs (%s)' % (what, timeout, err))

    def main(self):
        o = wxio.observe()
        g = o['main']['geom']
        if o['active'] != o['main']['id']:
            sg.GroupSendEngine.x_activate(self, o['main']['id'])
            time.sleep(0.4)
        return o, g

    def click_rel(self, g, pt):
        self.x.click(g['x'] + pt[0], g['y'] + pt[1])

    def browser(self):
        """the in-app browser (WeChatAppEx process, WM_NAME 'WeChat'), or None."""
        pid = wxio.wechat_pid()
        _, stack = wxio.root_context()
        for w in reversed(stack):
            p = wxio.wid_props(w)
            m = re.search(r'_NET_WM_PID\(CARDINAL\) = (\d+)', p)
            if not m or int(m.group(1)) == pid:
                continue
            if not re.search(r'_NET_WM_NAME\(UTF8_STRING\) = "WeChat"', p):
                continue
            g = wxio.geometry(w)
            if g['viewable'] and g['w'] > 500:
                return dict(id=w, geom=g)
        return None

    def oa_window(self):
        o = wxio.observe()
        ws = [w for w in o['wechat'] if w['name'] == OA_NAME and w['id'] != o['main']['id']]
        return ws[0] if ws else None

    def close_all(self):
        """close the browser and the account chat window (whichever are open)."""
        for _ in range(3):
            b = self.browser()
            if not b:
                break
            g = b['geom']
            self.x.click(g['x'] + g['w'] - BROWSER_CLOSE[0], g['y'] + BROWSER_CLOSE[1])
            time.sleep(1.2)
        for _ in range(3):
            w = self.oa_window()
            if not w:
                break
            g = w['geom']
            self.x.click(g['x'] + g['w'] - OA_CLOSE[0], g['y'] + OA_CLOSE[1])
            time.sleep(1.0)
        wxio.need(not self.browser() and not self.oa_window(), 'could not close the account/browser windows')

    # ------------------------------------------------------------------ favorites
    def favorite_titles(self):
        o, g = self.main()
        self.click_rel(g, bv.W_FAV_TAB)

        def ready():
            im = self.grab()
            if not bv.close(im.getpixel(bv.abspt(g, bv.W_FAV_ALL_PX)), bv.GREEN_ROW, 12):
                raise ValueError('All Favorites not selected')
            texts = self.ocr([g['x'] + FAV_LIST[0], g['y'] + FAV_LIST[1], FAV_LIST[2], FAV_LIST[3]], im)
            if not any('searchfavorites' in canon(t) for t, x, y in texts):
                raise ValueError('favorites view not shown')
            # card title lines start at window x ~345-375 (FAV_LIST starts at 61)
            titles = [t for t, x, y in texts if 340 - FAV_LIST[0] <= x <= 430 - FAV_LIST[0] and y >= 60
                      and not re.fullmatch(r'\d+篇内容', t.replace(' ', ''))]
            if not titles:
                raise ValueError('no favorite card read')
            return titles
        return self.poll('favorites', ready)

    def ledger_titles(self):
        db = sqlite3.connect(os.environ['WX_LEDGER'])
        return [t for (t,) in db.execute('SELECT title FROM campaigns')]

    # ------------------------------------------------------------------ official account -> newest article
    def open_account(self):
        o, g = self.main()
        self.click_rel(g, sg.W_CHATS_TAB)
        time.sleep(0.8)
        self.click_rel(g, sg.SEARCH_BOX)
        time.sleep(0.3)
        self.key('a', ('Control_L',)); self.key('BackSpace')
        time.sleep(0.3)
        self.paste(OA_NAME)
        lb = [g['x'] + sg.LIST[0], g['y'] + sg.LIST[1], sg.LIST[2], sg.LIST[3]]

        def result():
            texts = self.ocr(lb)
            hdr = [y for t, x, y in texts if canon(t) == 'officialaccounts']
            if not hdr:
                raise ValueError('"Official Accounts" section not shown')
            hit = [(x, y) for t, x, y in texts if hdr[0] < y <= hdr[0] + 70 and same_name(t, OA_NAME)]
            if not hit:
                raise ValueError('account not listed under "Official Accounts"')
            return hit[0]
        x, y = self.poll('search result', result)
        self.x.click(lb[0] + x + 40, lb[1] + y + 8)
        w = self.poll('account window', self.oa_window, timeout=10)
        g = w['geom']
        time.sleep(1.0)
        self.x.click(g['x'] + g['w'] - OA_PROFILE_ICON, g['y'] + 56)
        return self.poll('profile page', self.browser, timeout=15)

    def newest_article(self, b):
        g = b['geom']
        box = [g['x'], g['y'], g['w'], g['h']]

        def tabs():
            texts = self.ocr(box)
            row = [(t, x, y) for t, x, y in texts if t in ('全部', '贴图', '文章') and y < 400]
            arts = [r for r in row if r[0] == '文章']
            if not arts or not any(r[0] == '全部' and abs(r[2] - arts[0][2]) < 10 for r in row):
                raise ValueError('profile tabs not shown')
            return arts[0]
        _, x, y = self.poll('profile tabs', tabs, timeout=20)
        self.x.click(box[0] + x + 16, box[1] + y + 10)
        tab_y = y
        time.sleep(2.0)

        def first_card():
            texts = self.ocr(box)
            # the 全部 view has a '贴图' section header under the tabs; the 文章 view does not
            if any(t == '贴图' and y > tab_y + 25 for t, x, y in texts):
                raise ValueError('still on the 全部 view')
            reads = [y for t, x, y in texts if t.startswith('阅读') and y > tab_y]
            if not reads:
                raise ValueError('no article card yet')
            above = [(t, x, y) for t, x, y in texts if reads[0] - 45 < y < reads[0] - 8 and len(canon(t)) >= 6]
            if not above:
                raise ValueError('card title not read')
            return max(above, key=lambda r: r[2])
        card, cx, cy = self.poll('newest article card', first_card, timeout=15)
        self.rec['card_title'] = card
        self.x.click(box[0] + cx + 60, box[1] + cy + 8)
        time.sleep(3.0)

        def title():
            texts = self.ocr([g['x'] + 80, g['y'] + 48, g['w'] - 160, 120])     # below the tab strip
            lines = []
            for t, x, y in texts:
                if re.search(r'原创|20\d\d年|' + re.escape(OA_NAME), t):
                    break
                lines.append(t)
            full = ''.join(lines).strip()
            if not same_title(card.rstrip('.…'), full):
                raise ValueError('article title %r does not match card %r' % (full, card))
            return full
        return self.poll('article title', title, timeout=15)

    # ------------------------------------------------------------------ run
    def run(self, check_only):
        known = self.favorite_titles()
        self.rec['favorites_seen'] = known
        known = known + self.ledger_titles()
        try:
            b = self.open_account()
            art = self.newest_article(b)
            self.rec['article'] = art
            if any(same_title(art, k) for k in known):
                self.rec['outcome'] = 'NO_NEW'
                return self.rec
            if check_only:
                self.rec['outcome'] = 'NEW_CHECK_ONLY'
                return self.rec
            b = self.browser()
            sg.GroupSendEngine.x_activate(self, b['id'])
            time.sleep(0.4)
            self.key('d', ('Control_L',))
            time.sleep(2.0)
        finally:
            self.close_all()
        # 12-12: right after Ctrl+D the first card's title line was missed for ~40 min (only its summary line read),
        # so re-read a few times before giving up
        for _ in range(4):
            first = self.favorite_titles()[0]
            if same_title(first, art):
                break
            self.x.move(self.main()[1]['x'] + 700, self.main()[1]['y'] + 740)
            time.sleep(3.0)
        self.rec['first_favorite'] = first
        wxio.need(same_title(first, art), 'first favorite %r is not the new article %r' % (first, art))
        self.rec['outcome'] = 'FAVORITED'
        return self.rec


def send_groups():
    args = ['python3', '-I', 'send_groups.py', '--send', '--roster', ROSTER]
    if TEXT_FILE:
        args += ['--text-file', TEXT_FILE]
    env = dict(os.environ, WX_INFO_WAIT=os.environ.get('WX_INFO_WAIT', '10'))
    log = os.path.join(HERE, 'evidence', 'oa_watch_send_%s.log' % time.strftime('%Y%m%dT%H%M%S'))
    with open(log, 'w') as lf:
        rc = subprocess.call(args, cwd=HERE, env=env, stdout=lf, stderr=subprocess.STDOUT)
    return rc, log


def send_starred():
    args = ['python3', '-I', 'starred_supervise.py']
    stamp = time.strftime('%Y%m%dT%H%M%S')
    log = os.path.join(HERE, 'evidence', 'oa_watch_starred_%s.log' % stamp)
    args += [log, '--status', os.path.join(HERE, 'evidence', 'oa_watch_starred_%s.jsonl' % stamp)]
    if TEXT_FILE:
        args += ['--text-file', TEXT_FILE]
    rc = subprocess.call(args, cwd=HERE, env=dict(os.environ))
    return rc, log


def send():
    return send_groups() if TARGET == 'groups' else send_starred()


def today_state():
    """'done' / 'resend' / 'run' from today's lines in oa_watch.jsonl (check-only lines do not count)."""
    today, last = time.strftime('%Y-%m-%d'), None
    try:
        with open(LOG) as f:
            for line in f:
                try:
                    r = json.loads(line)
                except ValueError:
                    continue
                if time.strftime('%Y-%m-%d', time.localtime(r.get('t', 0))) != today:
                    continue
                if r.get('outcome') == 'NO_NEW' or (r.get('outcome') in ('FAVORITED', 'RESEND')
                                                    and r.get('send_rc') == 0):
                    return 'done'
                if r.get('outcome') in ('FAVORITED', 'RESEND'):     # favorited today, send not finished
                    last = r
    except FileNotFoundError:
        pass
    if last:
        return 'resend'
    return 'run'


def main():
    check_only = '--check-only' in sys.argv
    oafd = os.open(OA_LOCK, os.O_RDWR | os.O_CREAT, 0o644)
    try:
        fcntl.flock(oafd, fcntl.LOCK_EX | fcntl.LOCK_NB)    # held until exit
    except BlockingIOError:
        print('oa_watch: an earlier run is still going')
        return 0
    if '--retry' in sys.argv:
        state = today_state()
        if state == 'done':
            print('oa_watch --retry: today already done')
            return 0
        if state == 'resend':
            rc, log = send()
            rec = dict(t=time.time(), account=OA_NAME, outcome='RESEND', target=TARGET, send_rc=rc, send_log=log, t_end=time.time())
            with open(LOG, 'a') as f:
                f.write(json.dumps(rec, ensure_ascii=False) + '\n')
            print(json.dumps(rec, ensure_ascii=False, indent=1))
            return 0 if rc == 0 else 2
    w = Watch()
    lockfd = os.open(bv.PROD_LOCK, os.O_RDWR)
    try:
        try:
            fcntl.flock(lockfd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise wxio.Stop('another WeChat automation holds %s' % bv.PROD_LOCK)
        try:
            rec = w.run(check_only)
            if rec['outcome'] == 'FAVORITED':
                w.fix_size()
        finally:
            fcntl.flock(lockfd, fcntl.LOCK_UN)      # the send scripts take the lock themselves
        if rec['outcome'] == 'FAVORITED':
            rc, log = send()
            rec.update(target=TARGET, send_rc=rc, send_log=log)
    except Exception as e:      # noqa: BLE001
        w.rec.update(outcome='STOP', reason='%s: %s' % (type(e).__name__, e))
        rec = w.rec
    finally:
        os.close(lockfd)
    rec['t_end'] = time.time()
    with open(LOG, 'a') as f:
        f.write(json.dumps(rec, ensure_ascii=False) + '\n')
    print(json.dumps(rec, ensure_ascii=False, indent=1))
    return 0 if rec['outcome'] in ('NO_NEW', 'NEW_CHECK_ONLY') or rec.get('send_rc') == 0 else 2


if __name__ == '__main__':
    sys.exit(main())
