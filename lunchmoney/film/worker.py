"""Render worker: takes the chunks of the film that are not in the repository yet, renders them, pushes each one. When nothing of its
own share is missing it repairs older chunks (fix.py: lips of the new dub, size of the hats) and at last helps with what is left.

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


def push(c, kind="render", src=None, note=None):
    """One commit with the new piece on top of the newest state of the branch; the piece is always taken from a copy, so nothing can conflict."""
    f = f"{OUT}/{name(c)}"
    keep = os.path.join(WORK, name(c))
    if (src or os.path.join(REPO, f)) != keep:
        shutil.copy(src or os.path.join(REPO, f), keep)
    for k in range(14):
        sh("git", "rebase", "--abort")
        if sh("git", "fetch", "-q", "origin", BRANCH).returncode == 0 and \
                sh("git", "checkout", "-q", "-f", "-B", BRANCH, "FETCH_HEAD").returncode == 0:
            os.makedirs(os.path.join(REPO, OUT), exist_ok=True)
            shutil.copy(keep, os.path.join(REPO, f))
            sh("git", "add", "-f", f)
            if note:                 # this piece is repaired: the note stays next to it
                m = os.path.join(REPO, "lunchmoney/film/fixed", name(c)[:-4])
                os.makedirs(os.path.dirname(m), exist_ok=True)
                open(m, "w").write(note + "\n")
                sh("git", "add", "-f", m)
            if sh("git", "diff", "--cached", "--quiet").returncode == 0:
                return True
            sh("git", "commit", "-q", "-m", f"Film {kind} {name(c)[:-4]}\n\nCo-Authored-By: Claude Opus 5.6 <noreply@anthropic.com>\n"
               "Claude-Session: https://claude.ai/code/session_01FNaUNeXTh1QKL3fRXAdQDn")
            r = sh("git", "push", "-q", "origin", f"HEAD:{BRANCH}")
            if r.returncode == 0:
                return True
            print("push again:", r.stderr[-160:], flush=True)
        time.sleep(random.uniform(1.5, 6) * (1 + k / 3))
    print("push failed", flush=True)
    return False


def broken():
    """{chunk: lips too?} of the pieces that still need a repair (data/repairs.json minus film/fixed/). Call after have(): FETCH_HEAD is fresh."""
    r = sh("git", "show", "FETCH_HEAD:lunchmoney/data/repairs.json")
    want = json.loads(r.stdout) if r.returncode == 0 else {}
    fixed = {os.path.basename(x) for x in sh("git", "ls-tree", "-r", "--name-only", "FETCH_HEAD", "lunchmoney/film/fixed/").stdout.split()}
    return {n: bool(v) for n, v in want.items() if n not in fixed}


def repair(jobs, end):
    """Several pieces at the same time, one process each."""
    ps = []
    for c, lips in jobs:
        n = name(c)[:-4]
        env = dict(os.environ, PYTHONHASHSEED="0", LM_THREADS=str(max(1, (os.cpu_count() or 4) // len(jobs))))
        os.makedirs(f"{WORK}/fix", exist_ok=True)
        if os.path.exists(f"{WORK}/fix/{n}.mp4"):
            os.remove(f"{WORK}/fix/{n}.mp4")
        src = f"{WORK}/old_{n}"
        os.makedirs(src, exist_ok=True)
        open(f"{src}/{n}.mp4", "wb").write(subprocess.run(["git", "show", f"FETCH_HEAD:{OUT}/{n}.mp4"], cwd=REPO, capture_output=True, check=True).stdout)
        log = open(f"{WORK}/log_fix_{n}.txt", "w")
        ps.append((c, n, subprocess.Popen([PY, os.path.join(HERE, "fix.py"), src, f"{WORK}/fix", n, "1" if lips else "0"], stdout=log, stderr=subprocess.STDOUT, env=env)))
    for c, n, p in ps:
        try:
            p.wait(timeout=max(60, end - time.time()))
        except subprocess.TimeoutExpired:
            p.kill()
            print("FIX TOOK TOO LONG", n, flush=True)
            continue
        said = [x for x in open(f"{WORK}/log_fix_{n}.txt").read().splitlines() if x.startswith(("FIXED", "FINE"))]
        if p.returncode or not said:
            print("FIX FAILED", n, open(f"{WORK}/log_fix_{n}.txt").read()[-500:], flush=True)
            continue
        print(said[-1], flush=True)
        push(c, "fix", f"{WORK}/fix/{n}.mp4" if said[-1].startswith("FIXED") else f"{src_of(n)}", said[-1])


def src_of(n):
    return f"{WORK}/old_{n}/{n}.mp4"


def main():
    idx, total, minutes = int(sys.argv[1]), int(sys.argv[2]), float(sys.argv[3])
    end = time.time() + minutes * 60
    os.makedirs(WORK, exist_ok=True)
    allc = chunks()
    done, seen, avg, n = set(), set(), 0.0, 0
    order = random.Random(7).sample(range(len(allc)), len(allc))
    while True:
        only = [x for x in os.environ.get("LM_ONLY", "").split(",") if x]
        if only:                     # exactly these pieces, also when an older version of them is already there
            miss = [c for x in only for c in allc if name(c).startswith(x) and name(c) not in done]
        else:
            h = have() | done
            miss = [allc[i] for i in order if name(allc[i]) not in h]
        rank = lambda c: order.index(allc.index(c))
        # nine machines render (0-8), the shares of the missing ones are divided among them; number 9 only repairs
        mine = miss if only else [c for c in miss if (rank(c) % 11 if rank(c) % 11 < 9 else rank(c) // 11 % 9) == idx]
        if not mine:
            bad = {} if only else broken()
            todo = [c for c in allc if name(c)[:-4] in bad and name(c) not in seen]
            own = [c for c in todo if rank(c) % 10 == idx % 10]
            if own or todo:
                if time.time() + 420 > end:
                    print("TIME IS OVER, chunks left:", len(miss), "repairs left:", len(todo), flush=True)
                    break
                jobs = own[:2] or random.Random(idx * 977 + n).sample(todo, min(2, len(todo)))
                seen |= {name(c) for c in jobs}
                n += 1
                repair([(c, bad[name(c)[:-4]]) for c in jobs], min(end, time.time() + 1500))
                continue
        if not miss:
            print("ALL CHUNKS ARE READY", flush=True)
            break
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


if __name__ == "__main__":
    main()
