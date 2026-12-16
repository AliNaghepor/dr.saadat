"""Local maintenance entry point for importing signed revocation snapshots."""

import argparse
import os
from pathlib import Path

from dr_saadat.config.windows_service import load_service_environment


def main() -> None:
    if os.name != "nt":
        raise SystemExit("This maintenance entry point is Windows-only.")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--protected-config", type=Path, required=True)
    parser.add_argument("--snapshot", type=Path, required=True)
    args = parser.parse_args()
    environment = load_service_environment(args.protected_config)
    # Use the same protected settings as the installed service, never values
    # supplied in a command-line policy or inherited license environment.
    for name in tuple(os.environ):
        if name.startswith(("DR_LICENSE_", "DR_INITIAL_SETUP_")):
            del os.environ[name]
    os.environ.update(environment)
    os.environ["DJANGO_SETTINGS_MODULE"] = "dr_saadat.config.settings"

    import django
    from django.core.management import call_command

    django.setup()
    call_command("import_revocation_snapshot", file=args.snapshot)


if __name__ == "__main__":
    main()
