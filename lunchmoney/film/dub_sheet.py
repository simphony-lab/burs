"""List of all lines with their place in the finished film, for a new dub.

    python dub_sheet.py <out.csv>"""
import csv
import json
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import plan as P  # noqa: E402

TITLE = 3.0
NAMES = {"bob": "Боб", "john": "Джон", "karim": "Карим", "artem": "Артём", "maxim": "Максим", "hoodie": "Парень у шкафчиков"}
TONE = {"annoyed": "раздражённо", "coldly, quietly": "холодно, тихо", "calmly": "спокойно", "reluctantly": "нехотя",
        "louder": "громче", "scared": "испуганно", "shyly": "робко", "unsure": "неуверенно", "whispering": "шёпотом"}


def tc(t):
    return f"{int(t // 60)}:{t % 60:05.2f}"


def main():
    texts = json.load(open(os.path.join(os.path.dirname(HERE), "data", "texts4.json")))
    pos, rows = TITLE, []
    for k, s in enumerate(P.ORDER, 1):
        p = P.SCENES[s]()
        for lid, (a, b) in sorted(p.cues.items(), key=lambda x: x[1]):
            on = next(p.edit(a + d / 50) for d in range(200) if p.edit(a + d / 50) is not None)
            off = next(p.edit(b - d / 50) for d in range(200) if p.edit(b - d / 50) is not None)
            who = P.LINES[lid]["who"]
            who = NAMES.get(who) or "Школьник " + who[3:]
            tone = ", ".join(TONE.get(x, x) for x in re.findall(r"\[(.*?)\]", texts[lid]))
            text = re.sub(r"\[.*?\]\s*", "", texts[lid])
            text = re.sub(r"\+(.)", "\\1\u0301", text)          # the stress mark goes over the vowel
            rows.append([k, lid, who, tc(pos + on), tc(pos + off), f"{off - on:.2f}", tone, text])
        pos += sum(b - a + 1 for a, b in p.kept()) / P.FPS
    with open(sys.argv[1], "w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f, delimiter=";")
        w.writerow(["Сцена", "Реплика", "Кто", "Начало", "Конец", "Секунд", "Тон", "Текст"])
        w.writerows(rows)
    print(len(rows), "lines, film without end card", round(pos, 2))


main()
