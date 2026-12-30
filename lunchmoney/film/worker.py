"""Render worker: takes the chunks of the film that are not in the repository yet, renders them, pushes each one.

    python worker.py <index> <total> <minutes>      (run from anywhere; uses env LM_PY for the Blender python)
Every worker takes its own share of the missing chunks; when it is done it helps with what is left. It stops by itself
before the time is over."""
import json
import os
import random
import shutil
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(os.path.dirname(HERE))
BRANCH = "ccr-a2ac529e-wryozu"
OUT = "lunchmoney/film/out3"
PY = os.environ.get("LM_PY", sys.executable)
WORK = os.environ.get("LM_FRAMES", "/tmp/lm_frames")
CH = int(os.environ.get("LM_CHUNK", "30"))
PROCS = int(os.environ.get("LM_PROCS", "2"))


def sh(*c, check=False, t=600):
    r = subprocess.run(c, cwd=REPO, capture_output=True, text=True, timeout=t)
    if check and r.returncode:
        raise RuntimeError(f"{c}: {r.stderr[-400:]}")
    return r


def chunks():
    d = json.load(open(os.path.join(HERE, "shots.json")))
    out = []
    for sc, shots in d.items():
        for sid, a, b in shots:
            n = max(1, round((b - a + 1) / CH))
            e = [a + round((b - a + 1) * k / n) for k in range(n + 1)]
            out += [(sc, x, y - 1) for x, y in zip(e, e[1:])]
    # spread the film over the workers: first every 3rd chunk, so a partial result is evenly covered
    return out


def name(c):
    return f"{c[0]}_{c[1]:05d}_{c[2]:05d}.mp4"


def have():
    for k in range(5):
        if sh("git", "fetch", "-q", "origin", BRANCH).returncode == 0:
            break
        time.sleep(4 * (k + 1))
    r = sh("git", "ls-tree", "-r", "--name-only", "FETCH_HEAD", OUT + "/")
    return {os.path.basename(x) for x in r.stdout.split()}


def render(c):
    sc, a, b = c
    d = f"{WORK}/{sc}_{a:05d}"
    env = dict(os.environ, PYTHONHASHSEED="0")
    fr = list(range(a, b + 1))
    n = min(PROCS, len(fr))
    cut = [a + round(len(fr) * k / n) for k in range(n + 1)]
    env["OMP_NUM_THREADS"] = str(max(1, (os.cpu_count() or 4) // n))
    env["LM_THREADS"] = env["OMP_NUM_THREADS"]
    if os.path.isdir(d):             # this piece was asked for again: never reuse its old frames
        shutil.rmtree(d)
    ps = []
    for x, y in zip(cut, cut[1:]):
        log = open(f"{WORK}/log_{sc}_{x}.txt", "w")
        ps.append(subprocess.Popen([PY, os.path.join(HERE, "render.py"), sc, str(x), str(y - 1), d], stdout=log, stderr=subprocess.STDOUT, env=env))
    for p in ps:
        p.wait()
    miss = [f for f in fr if not os.path.exists(f"{d}/{sc}_{f:05d}.png")]
    if miss:
        print("MISSING FRAMES", miss, flush=True)
        for x in cut[:-1]:
            print(open(f"{WORK}/log_{sc}_{x}.txt").read()[-600:], flush=True)
        return False
    p = os.path.join(REPO, OUT, name(c))
    os.makedirs(os.path.dirname(p), exist_ok=True)
    r = subprocess.run(["ffmpeg", "-v", "error", "-y", "-framerate", "24", "-start_number", str(a), "-i", f"{d}/{sc}_%05d.png", "-c:v", "libx264",
                        "-preset", "slow", "-crf", "13", "-pix_fmt", "yuv420p", "-g", "24", p], capture_output=True, text=True)
    if r.returncode:
        print("ffmpeg", r.stderr[-300:], flush=True)
        return False
    return True


def push(c):
    """One commit with the new piece on top of the newest state of the branch; the piece is always taken from a copy, so nothing can conflict."""
    f = f"{OUT}/{name(c)}"
    keep = os.path.join(WORK, name(c))
    shutil.copy(os.path.join(REPO, f), keep)
    for k in range(14):
        sh("git", "rebase", "--abort")
        if sh("git", "fetch", "-q", "origin", BRANCH).returncode == 0 and \
                sh("git", "checkout", "-q", "-f", "-B", BRANCH, "FETCH_HEAD").returncode == 0:
            os.makedirs(os.path.join(REPO, OUT), exist_ok=True)
            shutil.copy(keep, os.path.join(REPO, f))
            sh("git", "add", "-f", f)
            if sh("git", "diff", "--cached", "--quiet").returncode == 0:
                return True
            sh("git", "commit", "-q", "-m", f"Film render {name(c)[:-4]}\n\nCo-Authored-By: Claude Opus 5.6 <noreply@anthropic.com>\n"
               "Claude-Session: https://claude.ai/code/session_01FNaUNeXTh1QKL3fRXAdQDn")
            r = sh("git", "push", "-q", "origin", f"HEAD:{BRANCH}")
            if r.returncode == 0:
                return True
            print("push again:", r.stderr[-160:], flush=True)
        time.sleep(random.uniform(1.5, 6) * (1 + k / 3))
    print("push failed", flush=True)
    return False


def main():
    idx, total, minutes = int(sys.argv[1]), int(sys.argv[2]), float(sys.argv[3])
    end = time.time() + minutes * 60
    os.makedirs(WORK, exist_ok=True)
    allc = chunks()
    done, avg, n = set(), 0.0, 0
    order = random.Random(7).sample(range(len(allc)), len(allc))
    while True:
        only = [x for x in os.environ.get("LM_ONLY", "").split(",") if x]
        if only:                     # exactly these pieces, also when an older version of them is already there
            miss = [c for x in only for c in allc if name(c).startswith(x) and name(c) not in done]
        else:
            h = have() | done
            miss = [allc[i] for i in order if name(allc[i]) not in h]
        if not miss:
            print("ALL CHUNKS ARE READY", flush=True)
            break
        mine = miss if only else [c for c in miss if order.index(allc.index(c)) % total == idx % total]
        if not mine:                 # help the others: ten machines are really running, numbers 0-8 and 20
            mine = [c for c in miss if order.index(allc.index(c)) % 10 == min(idx, 9)]
        c = mine[0] if mine else random.Random(idx * 977 + n).choice(miss)
        if time.time() + max(avg * 1.35, 240) > end:
            print("TIME IS OVER, chunks left:", len(miss), flush=True)
            break
        t = time.time()
        ok = render(c)
        done.add(name(c))
        if ok:
            push(c)
        dt = time.time() - t
        n += 1
        avg = max(avg * 0.8, dt)
        print(f"{'ok' if ok else 'FAILED'} {name(c)} {dt / 60:.1f} min, left {len(miss) - 1}", flush=True)


main()
