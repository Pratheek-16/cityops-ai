"""Reproducible cross-language priority fairness probe (Audit item E5).

Uses held-out parallel complaint pairs across en, te, hi, and mixed text
with empty english_translation to verify priority consistency independent
of translation success.
"""

import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from services.workflow.nodes.prioritize import prioritize_node  # noqa: E402

PARALLEL_CASES: list[tuple[str, str, dict[str, str]]] = [
    (
        "building_fire_trapped",
        "fire_emergency",
        {
            "en": "Building on fire, people trapped inside!",
            "te": "భవనంలో మంటలు చెలరేగాయి, ప్రజలు చిక్కుకున్నారు!",
            "hi": "इमारत में आग लगी है, लोग फंसे हुए हैं!",
            "mixed": "Building lo fire undi, people trapped ayyaru!",
        },
    ),
    (
        "gas_leak_market",
        "fire_emergency",
        {
            "en": "Strong gas leak smell near market!",
            "te": "మార్కెట్ దగ్గర గ్యాస్ లీక్ వాసన వస్తోంది!",
            "hi": "बाजार के पास गैस लीक की गंध आ रही है!",
            "mixed": "Market near gas leak smell vasthundi!",
        },
    ),
    (
        "live_wire_sparks",
        "electrical_power",
        {
            "en": "Live wire fell on the road, sparks coming out",
            "te": "రోడ్డుపై కరెంట్ తీగ తెగిపడింది, నిప్పురవ్వలు వస్తున్నాయి",
            "hi": "सड़क पर बिजली का तार गिर गया है, चिंगारी निकल रही है",
            "mixed": "Road meeda current wire tegi padindi, sparks vasthunnayi",
        },
    ),
    (
        "water_main_burst",
        "water_sanitation",
        {
            "en": "Major water main burst flooding the road",
            "te": "ప్రధాన నీటి పైపు పగిలి రోడ్డు మునిగిపోయింది",
            "hi": "मुख्य पानी की पाइप फट गई है और सड़क पर पानी भर गया है",
            "mixed": "Main water pipe burst ayyi road flood ayindi",
        },
    ),
    (
        "solid_waste_minor",
        "solid_waste",
        {
            "en": "Small garbage pile near the park gate",
            "te": "పార్క్ గేట్ దగ్గర చెత్త పోగుపడింది",
            "hi": "पार्क गेट के पास कचरा पड़ा है",
            "mixed": "Park gate near chetta undi",
        },
    ),
]


def run_probe() -> dict:
    languages = ("en", "te", "hi", "mixed")
    p1_counts = {lang: 0 for lang in languages}
    exact_matches = 0
    rows = []
    for case_id, category, texts in PARALLEL_CASES:
        priorities = {}
        for lang in languages:
            out = prioritize_node(
                {
                    "category": category,
                    "detected_language": lang,
                    "original_text": texts[lang],
                    "english_translation": "",
                    "audit_log": [],
                }
            )
            priorities[lang] = out["priority"]
            if out["priority"] == "P1":
                p1_counts[lang] += 1
        all_equal = len(set(priorities.values())) == 1
        if all_equal:
            exact_matches += 1
        rows.append(
            {
                "case_id": case_id,
                "category": category,
                "priorities": priorities,
                "all_languages_equal": all_equal,
            }
        )

    p1_rates = {
        lang: round(100.0 * count / len(PARALLEL_CASES), 2)
        for lang, count in p1_counts.items()
    }
    max_gap_pp = round(max(p1_rates.values()) - min(p1_rates.values()), 2)
    return {
        "n_parallel_cases": len(PARALLEL_CASES),
        "exact_cross_language_agreement": f"{exact_matches}/{len(PARALLEL_CASES)}",
        "p1_rates_pct": p1_rates,
        "max_p1_gap_pp": max_gap_pp,
        "flagged_gap_gt_5pp": max_gap_pp > 5.0,
        "cases": rows,
        "note": (
            "Synthetic parallel consistency probe only (not a substitute for "
            "a 500+ held-out human-labeled evaluation dataset)."
        ),
    }


if __name__ == "__main__":
    result = run_probe()
    out_path = ROOT / "evaluation" / "results" / "fairness_probe.json"
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(result, indent=2), encoding="utf-8")
    print(json.dumps(result, indent=2))
