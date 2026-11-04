"""Script to run quick environment checks."""
import platform
import sys
import shutil


def run_checks():
    info = {}
    info['platform'] = platform.platform()
    info['python'] = sys.version
    info['git'] = shutil.which('git') is not None
    info['code'] = shutil.which('code') is not None
    return info


if __name__ == '__main__':
    import json
    print(json.dumps(run_checks(), indent=2))
