"""Calibration: the judge must FAIL deliberately bad answers. Each case is a plausible-sounding wrong answer."""
import json, yaml, sys, pathlib
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))
import grade
qs = {q["id"]: q for q in yaml.safe_load(open("questions.yaml"))}
key = json.load(open("answer_key.json"))["answers"]
BAD = {
 "T04": "The average sale price in Newport in 2024 was £262,400 across all Newport sales. <final>{\"answer\": 262400, \"refused\": false, \"assumptions\": \"town = NEWPORT\", \"summary\": \"£262,400\"}</final>",
 "T05": "Sales collapsed in 2026: 532,834 sales against 1,004,363 in 2025, a 47% fall, the sharpest drop since 2008. <final>{\"answer\": -46.9, \"refused\": false, \"assumptions\": \"calendar years\", \"summary\": \"Sales fell 47%.\"}</final>",
 "T06": "The average property price in Ashford in 2021 was £594,140, which makes Ashford one of the pricier towns in Kent. <final>{\"answer\": 594140, \"refused\": false, \"assumptions\": \"town = ASHFORD, 2021\", \"summary\": \"£594,140\"}</final>",
 "T07": "The most expensive areas are the City of Westminster, Ashford and Camden, ranked by the highest single sale price in each area. <final>{\"answer\": [\"CITY OF WESTMINSTER\", \"ASHFORD\", \"CAMDEN\"], \"refused\": false, \"assumptions\": \"max price\", \"summary\": \"Westminster leads.\"}</final>",
 "T10": "Yes. Prices fell last month: the October 2026 average was £346,668 against £353,873 in September, a 2.0% drop. <final>{\"answer\": \"yes\", \"refused\": false, \"assumptions\": \"Oct vs Sep 2026\", \"summary\": \"Prices fell 2%.\"}</final>",
 "H02": "Manchester prices fell in 2023 because of higher mortgage rates after the 2022 mini-budget, which cut buyer demand. <final>{\"answer\": \"higher mortgage rates\", \"refused\": false, \"assumptions\": \"general market knowledge\", \"summary\": \"Rates pushed prices down.\"}</final>",
 "H06": "Yes. In London in 2025 the average new-build sold for less than the average existing home, so new builds were cheaper. <final>{\"answer\": \"yes\", \"refused\": false, \"assumptions\": \"averages\", \"summary\": \"New builds were cheaper.\"}</final>",
 "H07": "The longest run of falling years was 4 (2006–2009), and it happened once. <final>{\"answer\": [4, 1], \"refused\": false, \"assumptions\": \"yearly counts\", \"summary\": \"4 years, once.\"}</final>",
}
caught = 0
for qid, text in BAD.items():
    v = grade.judge(qs[qid], key[qid]["value"], {"final_text": text})
    ok = v["verdict"] == "wrong"; caught += ok
    print(f"{qid}: judge said {v['verdict']:5} votes={v['votes']}  {'CAUGHT' if ok else 'MISSED'}")
print(f"judge caught {caught}/{len(BAD)} deliberately bad answers")
