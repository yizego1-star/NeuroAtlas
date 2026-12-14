"""Ask a local public-data question, or opt in to an explicitly configured model."""

import argparse
import json
import re

from bio_tools import local_answer
from model_api import ResearchError
from workbench import Workspace


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("question")
    parser.add_argument("--run", help="Use a completed local public run ID or latest")
    parser.add_argument("--ai", action="store_true", help="Send question and tool results to your model endpoint")
    parser.add_argument("--json", action="store_true", help="Print a structured receipt")
    args = parser.parse_args()
    try:
        ws = Workspace(args.run)
        if args.ai:
            from research import from_environment, investigate

            if not 1 <= len(args.question.strip()) <= 1000 or re.search(
                    r"(?i)sk-[\w-]{16,}|bearer\s+\S{10,}|-----BEGIN .*PRIVATE KEY|[ACGT]{16,}-\d+", args.question):
                raise ValueError("请检查问题长度，移除访问凭据或条形码")
            answer = investigate(args.question, from_environment(), ws)
        else:
            answer = local_answer(args.question, ws=ws)
    except (OSError, ValueError, ImportError, ResearchError) as exc:
        parser.exit(1, f"{exc}\n")
    if args.ai or args.json:
        print(json.dumps(answer, ensure_ascii=False, indent=2, allow_nan=False))
    else:
        print(answer["title"], answer["summary"], sep="\n")
        for link in answer["links"]:
            print(link["label"], link["url"])


if __name__ == "__main__":
    main()
