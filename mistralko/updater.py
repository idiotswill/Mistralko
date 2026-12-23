import os
import urllib.request

BASE_URL = "https://raw.githubusercontent.com/idiotswill/Mistralko/vibe/m1-one-fight-b4d637"

FILES = [
    "mistralko/updater.py",
    "mistralko/server.py",
    "mistralko/dm.py",
    "mistralko/rules.py",
    "mistralko/dice.py",
    "mistralko/tools.py",
    "mistralko/state.py",
    "mistralko/llm.py",
    "mistralko/srd_data.py",
    "mistralko/evals.py",
    "mistralko/web/index.html",
    "srd/conditions.json",
    "srd/actions.json",
    "srd/mechanics.json",
    "srd_2024/core.json",
    "srd_2024/equipment.json",
    "srd_2024/ATTRIBUTION.md",
]


def update_package(repo_root):
    for rel in FILES:
        url = f"{BASE_URL}/{rel}"
        with urllib.request.urlopen(url, timeout=30) as response:
            data = response.read()
        dest = os.path.join(repo_root, rel)
        os.makedirs(os.path.dirname(dest), exist_ok=True)
        with open(dest, "wb") as f:
            f.write(data)
    return len(FILES)
