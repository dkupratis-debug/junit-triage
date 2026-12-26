"""Run the built wheel outside the checkout to catch packaging omissions."""

import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path


def main() -> None:
    root = Path(__file__).resolve().parents[1]
    wheels = list((root / "dist").glob("*.whl"))
    if len(wheels) != 1:
        raise SystemExit("Expected exactly one built wheel.")
    with tempfile.TemporaryDirectory(prefix="junit-triage-wheel-") as temporary:
        folder = Path(temporary).resolve()
        installed = folder / "installed"
        subprocess.run(
            [
                sys.executable,
                "-m",
                "pip",
                "install",
                "--no-deps",
                "--target",
                str(installed),
                str(wheels[0]),
            ],
            check=True,
        )
        environment = os.environ.copy()
        environment["PYTHONPATH"] = str(installed)
        proof = subprocess.run(
            [sys.executable, "-c", "import junit_triage; print(junit_triage.__file__)"],
            cwd=folder,
            env=environment,
            check=True,
            capture_output=True,
            text=True,
        )
        if not Path(proof.stdout.strip()).resolve().is_relative_to(installed.resolve()):
            raise SystemExit("Import did not come from the installed wheel.")
        output = folder / "summary.json"
        command = [
            sys.executable,
            "-m",
            "junit_triage",
            str(root / "fixtures" / "synthetic.xml"),
            "--format",
            "json",
            "--output",
            str(output),
        ]
        subprocess.run(command, cwd=folder, env=environment, check=True)
        content = output.read_bytes()
        report = json.loads(content)
        expected = {"tests": 7, "passed": 3, "failure": 2, "error": 1, "skipped": 1}
        if any(report["summary"][key] != value for key, value in expected.items()):
            raise SystemExit("Installed CLI returned unexpected fixture counts.")
        repeated = subprocess.run(command, cwd=folder, env=environment, capture_output=True)
        if repeated.returncode != 2 or output.read_bytes() != content:
            raise SystemExit("Installed CLI did not preserve an existing output file.")
        print("Installed wheel, module entry point, fixture counts and no-overwrite output passed.")


if __name__ == "__main__":
    main()
