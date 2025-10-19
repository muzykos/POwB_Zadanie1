#!/usr/bin/env python3
"""
setup_env.py

Create a virtual environment at ./venv and install required libraries for running main.py.
- If requirements.txt exists, installs from it.
- Otherwise parses imports from main.py and installs missing third-party packages.
Usage: python setup_env.py
"""
import os
import sys
import ast
import subprocess
import venv
import importlib.util

def create_venv(path="venv"):
    if os.path.exists(path):
        print(f"Virtual environment already exists at {path}")
    else:
        print(f"Creating virtual environment at {path}...")
        venv.EnvBuilder(with_pip=True).create(path)
    return os.path.abspath(path)

def venv_python(venv_path):
    if os.name == "nt":
        return os.path.join(venv_path, "Scripts", "python.exe")
    return os.path.join(venv_path, "bin", "python")

def pip_upgrade(python_exec):
    subprocess.check_call([python_exec, "-m", "pip", "install", "--upgrade", "pip", "setuptools", "wheel"])

def pip_install_requirements(python_exec, req_file):
    pip_upgrade(python_exec)
    subprocess.check_call([python_exec, "-m", "pip", "install", "-r", req_file])

def pip_install_packages(python_exec, packages):
    if not packages:
        print("No packages to install.")
        return
    pip_upgrade(python_exec)
    print("Installing packages:", ", ".join(sorted(packages)))
    subprocess.check_call([python_exec, "-m", "pip", "install"] + sorted(packages))

def parse_main_imports(path="main.py"):
    if not os.path.exists(path):
        print("main.py not found in current directory.")
        return set()
    with open(path, "r", encoding="utf-8") as f:
        tree = ast.parse(f.read(), filename=path)
    names = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                names.add(alias.name.split(".")[0])
        elif isinstance(node, ast.ImportFrom):
            if node.level == 0 and node.module:
                names.add(node.module.split(".")[0])
    return names

def is_stdlib(name):
    # Prefer sys.stdlib_module_names if available (3.10+)
    try:
        import sys
        if hasattr(sys, "stdlib_module_names"):
            return name in sys.stdlib_module_names
    except Exception:
        pass
    spec = importlib.util.find_spec(name)
    if spec is None:
        # Not installed -> likely third-party or missing; treat as third-party candidate
        return False
    origin = getattr(spec, "origin", "") or ""
    origin = os.path.abspath(origin)
    # If module lives in site-packages or dist-packages, it's third-party
    if "site-packages" in origin or "dist-packages" in origin:
        return False
    # Otherwise treat as stdlib/builtin
    return True

def main():
    venv_path = create_venv("venv")
    python_exec = venv_python(venv_path)
    req_file = "requirements.txt"
    if os.path.exists(req_file):
        print(f"Found {req_file}; installing packages from it.")
        pip_install_requirements(python_exec, req_file)
        return
    imports = parse_main_imports("main.py")
    candidates = set()
    for name in imports:
        if name in ("__future__",):
            continue
        if not is_stdlib(name):
            candidates.add(name)
    if not candidates:
        print("No third-party imports detected. Create requirements.txt if needed.")
        return
    pip_install_packages(python_exec, list(candidates))
    print("Setup complete. To activate the venv:")
    if os.name == "nt":
        print(r"  .\venv\Scripts\activate")
    else:
        print("  source venv/bin/activate")

if __name__ == "__main__":
    main()