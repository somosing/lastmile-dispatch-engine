"""Reproduce the synthetic rolling-origin demand forecast comparison."""

import argparse
import json

from dispatch_engine.forecast import forecast, synthetic

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--rate", type=float, default=4)
    args = parser.parse_args()
    print(json.dumps(forecast(synthetic(args.seed), rate=args.rate), indent=2))
