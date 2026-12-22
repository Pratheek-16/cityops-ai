"""Seed static geography, policy, and sensor reference data after migrations."""

import json

from data.generators.seed_all import main

if __name__ == "__main__":
    print(json.dumps(main(include_complaints=False), sort_keys=True))
