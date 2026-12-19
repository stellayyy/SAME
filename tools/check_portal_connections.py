"""Check public portal connectivity with the SAME client Python environment."""

from sys import executable

from core.agent.tools.attribute.adapters import national_statistics


# Use known public samples to exercise the same discovery path as the client.
CHECKS = (
    ("国家统计局年鉴", national_statistics.discover, {"year": 2023}),
)


def main():
    print(f"Python: {executable}", flush=True)
    failed = False
    for label, discover, query in CHECKS:
        result = discover(query)
        if result["candidates"]:
            print(f"{label} · 自检通过")
        else:
            failed = True
            for notice in result["notices"]:
                print(notice)
    return int(failed)


if __name__ == "__main__":
    raise SystemExit(main())
