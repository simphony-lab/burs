"""New foley for the third version of the film (ElevenLabs sound generation). Key only from the environment.

    ELEVENLABS_API_KEY=... python sfx_gen.py [name ...]"""
import json
import os
import sys
import urllib.request
from concurrent.futures import ThreadPoolExecutor

OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "audio", "sfx")
DRY = ", very close microphone, dry studio foley recording, no music, no voices"
SFX = {
    "pocket1": ("A hand slowly rummaging in the pocket of cotton trousers, soft cloth rustle" + DRY, 1.8),
    "pocket2": ("A hand going into a jacket pocket and out again, short synthetic cloth rustle" + DRY, 1.3),
    "coins_dig": ("Fingers searching among a few loose coins in a trouser pocket, soft muffled jingle" + DRY, 1.8),
    "coins_drop": ("Five small coins poured from one hand into another palm, one light clink" + DRY, 1.0),
    "lighter": ("Metal flip lighter: lid opens with a click, one strike of the flint wheel, small flame, lid snaps shut" + DRY, 2.2),
    "smoke_in": ("A man draws on a cigarette, faint crackle of burning tobacco, then a slow relaxed exhale of smoke" + DRY, 3.2),
    "chair1": ("One school chair with metal legs is pushed back once, short scrape on a tile floor" + DRY, 1.0),
    "chair2": ("Somebody stands up from a metal chair, a short squeaky scrape on tiles" + DRY, 1.2),
    "chair3": ("A light plastic chair with steel legs slides back half a metre on a stone floor, one time" + DRY, 1.0),
    "struggle": ("Two people wrestle: jackets grabbed and pulled, shoes scuff and squeak on linoleum, heavy breath through the nose, bodies bump against thin metal lockers, no words", 5.0),
    "locker_open": ("The door of a thin metal school locker opens, latch click and a short creak" + DRY, 1.4),
    "locker_bounce": ("A thin metal locker door is slammed but hits something soft and bounces back rattling" + DRY, 1.2),
    "plank_take": ("A wooden plank is picked up, knocks once on the floor and scrapes a metal locker" + DRY, 1.4),
    "plank_wedge": ("A wooden plank is jammed hard against a metal door, dull wooden thud and creak" + DRY, 1.2),
    "plank_kick": ("One kick of a boot against a wooden plank wedged against a metal door, dull thud, metal rattles" + DRY, 0.9),
    "knock_in": ("Somebody locked inside a metal locker hits the door from inside with a fist two times, muffled boom of thin sheet metal", 1.6),
    "napkin": ("Hands rubbed with a paper napkin, soft paper sound" + DRY, 1.6),
    "tray": ("A plastic canteen tray with plates and a glass is lifted from a table, light rattle of dishes" + DRY, 1.4),
    "leaving": ("School canteen right after the bell: many chairs scrape one after another, trays, dozens of steps, murmur of teenagers getting up and walking out, wide room", 11.0),
    "bar": ("A steel pull-up bar outdoors creaks slightly under the weight of a person, winter air, distant" , 2.0),
}


def one(n):
    p = os.path.join(OUT, n + ".mp3")
    if os.path.exists(p):
        return n, "exists"
    text, dur = SFX[n]
    r = urllib.request.Request("https://api.elevenlabs.io/v1/sound-generation", data=json.dumps(dict(text=text, duration_seconds=dur, prompt_influence=0.55)).encode(),
                               headers={"xi-api-key": os.environ["ELEVENLABS_API_KEY"], "Content-Type": "application/json", "Accept": "audio/mpeg"})
    try:
        d = urllib.request.urlopen(r, timeout=90).read()
    except Exception as e:
        return n, f"FAILED {e} {getattr(e, 'read', lambda: b'')()[:200]}"
    open(p, "wb").write(d)
    return n, len(d)


if __name__ == "__main__":
    with ThreadPoolExecutor(4) as ex:
        for r in ex.map(one, sys.argv[1:] or SFX):
            print(*r, flush=True)
