#!/usr/bin/env python3
"""
Doit task automation for service-launch-system package.
Run 'doit list' to see all available tasks.
"""

import os
import sys
import shutil
import subprocess
from pathlib import Path


def run_command(cmd, check=True):
    """Run a shell command and return the result."""
    return subprocess.run(cmd, shell=True, check=check, capture_output=True, text=True)


def task_clean_all():
    """Clean build artifacts and cache."""
    def clean_artifacts():
        dirs_to_remove = [
            "build",
            "dist",
            "*.egg-info",
            "__pycache__",
            ".pytest_cache",
            ".ruff_cache",
            ".mypy_cache",
            "htmlcov",
            ".coverage",
        ]
        
        for pattern in dirs_to_remove:
            for path in Path(".").glob(pattern):
                if path.is_dir():
                    shutil.rmtree(path)
                    print(f"Removed directory: {path}")
                elif path.is_file():
                    path.unlink()
                    print(f"Removed file: {path}")
        
        # Clean __pycache__ recursively
        for pycache in Path(".").rglob("__pycache__"):
            shutil.rmtree(pycache)
            print(f"Removed: {pycache}")
        
        # Clean .pyc files
        for pyc in Path(".").rglob("*.pyc"):
            pyc.unlink()
            print(f"Removed: {pyc}")
        
        print("✓ Cleaned build artifacts")
    
    return {
        "actions": [clean_artifacts],
        "verbosity": 2,
        "doc": "Remove build artifacts, dist, egg-info, and cache directories",
    }


def task_lint():
    """Run code quality checks."""
    def run_ruff():
        print("Running ruff...")
        result = run_command("ruff check service_launch_system/", check=False)
        if result.returncode == 0:
            print("✓ Ruff check passed")
        else:
            print(f"✗ Ruff check failed:\n{result.stdout}")
            if result.stderr:
                print(f"Errors:\n{result.stderr}")
            return False
        return True
    
    def run_black_check():
        print("Running black check...")
        result = run_command("black --check service_launch_system/", check=False)
        if result.returncode == 0:
            print("✓ Black check passed")
        else:
            print("✗ Black formatting issues found. Run 'doit format' to fix.")
            return False
        return True
    
    return {
        "actions": [run_ruff, run_black_check],
        "verbosity": 2,
        "doc": "Run ruff and black checks on the codebase",
    }


def task_format():
    """Auto-format code."""
    return {
        "actions": [
            "ruff format service_launch_system/",
            "black service_launch_system/",
            lambda: print("✓ Code formatted"),
        ],
        "verbosity": 2,
        "doc": "Format code with ruff and black",
    }


def task_typecheck():
    """Run type checking with mypy."""
    def run_mypy():
        print("Running mypy...")
        result = run_command("mypy service_launch_system/", check=False)
        if result.returncode == 0:
            print("✓ Type checking passed")
        else:
            print(f"Type checking issues:\n{result.stdout}")
            if result.stderr:
                print(f"Errors:\n{result.stderr}")
        return result.returncode == 0
    
    return {
        "actions": [run_mypy],
        "verbosity": 2,
        "doc": "Run mypy type checking",
    }


def task_test():
    """Run tests."""
    def run_tests():
        print("Running tests with pytest...")
        # Check if tests directory exists
        if not Path("tests").exists():
            print("⚠ No tests directory found. Creating basic test structure...")
            Path("tests").mkdir(exist_ok=True)
            Path("tests/__init__.py").touch()
            print("Created tests/ directory")
        
        result = run_command("pytest tests/ -v", check=False)
        if result.returncode == 0:
            print("✓ All tests passed")
        else:
            print(f"✗ Tests failed:\n{result.stdout}")
            if result.stderr:
                print(f"Errors:\n{result.stderr}")
        return result.returncode == 0
    
    return {
        "actions": [run_tests],
        "task_dep": ["lint"],
        "verbosity": 2,
        "doc": "Run pytest tests",
    }


def task_coverage():
    """Run tests with coverage."""
    return {
        "actions": [
            "pytest tests/ --cov=service_launch_system --cov-report=html --cov-report=term",
            lambda: print("✓ Coverage report generated in htmlcov/"),
        ],
        "verbosity": 2,
        "doc": "Run tests with coverage report",
    }


def task_build():
    """Build distribution packages."""
    return {
        "actions": [
            lambda: print("Building distribution packages..."),
            "python3 -m pip install --upgrade build",
            "python3 -m build",
            lambda: print("✓ Build complete - check dist/ directory"),
        ],
        "task_dep": ["clean_all", "test"],
        "targets": ["dist/*.whl", "dist/*.tar.gz"],
        "verbosity": 2,
        "doc": "Build wheel and source distribution",
    }


def task_install():
    """Install package in development mode."""
    return {
        "actions": [
            "python3 -m pip install -e .",
            lambda: print("✓ Package installed in development mode"),
        ],
        "verbosity": 2,
        "doc": "Install the package in editable/development mode",
    }


def task_install_prod():
    """Install package from built distribution."""
    def install_from_dist():
        if Path("dist").exists():
            run_command("python3 -m pip uninstall -y service-launch-system", check=False)
            run_command("python3 -m pip install dist/*.whl")
            print("✓ Package installed from distribution")
        else:
            print("✗ No dist/ directory found. Run 'doit build' first")
            return False
        return True
    
    return {
        "actions": [install_from_dist],
        "task_dep": ["build"],
        "verbosity": 2,
        "doc": "Install the package from the built wheel",
    }


def task_check_deps():
    """Check and install dependencies."""
    return {
        "actions": [
            "python3 -m pip install --upgrade pip",
            "python3 -m pip install -e .[dev]",
            lambda: print("✓ Dependencies checked and installed"),
        ],
        "verbosity": 2,
        "doc": "Ensure all required dependencies are installed",
    }


def task_docs():
    """Generate or check documentation."""
    def check_docs():
        docs_ok = True
        
        # Check README
        if Path("README.md").exists():
            print("✓ README.md found")
        else:
            print("✗ README.md not found")
            docs_ok = False
        
        # Check service-launch-system README
        if Path("service-launch-system/README.md").exists():
            print("✓ service-launch-system/README.md found")
        else:
            print("⚠ service-launch-system/README.md not found")
        
        # Check examples
        if Path("examples").exists():
            print("✓ examples/ directory found")
        else:
            print("⚠ examples/ directory not found")
        
        return docs_ok
    
    return {
        "actions": [check_docs],
        "verbosity": 2,
        "doc": "Check documentation files",
    }


def task_version():
    """Show package version."""
    def show_version():
        try:
            import tomllib
        except ImportError:
            import tomli as tomllib
        
        pyproject_path = Path("service-launch-system/pyproject.toml")
        if pyproject_path.exists():
            with open(pyproject_path, "rb") as f:
                config = tomllib.load(f)
                version = config.get("project", {}).get("version", "unknown")
                print(f"Package version: {version}")
        else:
            print("pyproject.toml not found")
    
    return {
        "actions": [show_version],
        "verbosity": 2,
        "doc": "Display the current package version",
    }


def task_dev():
    """Set up development environment."""
    return {
        "actions": [
            lambda: print("Setting up development environment..."),
            lambda: print("\n✓ Development environment ready!"),
            lambda: print("Run 'doit list' to see available tasks"),
        ],
        "task_dep": ["check_deps", "install", "lint", "test"],
        "verbosity": 2,
        "doc": "Complete development environment setup",
    }


def task_release():
    """Prepare a new release."""
    def show_checklist():
        print("Release checklist:")
        print("  [ ] Update version in pyproject.toml")
        print("  [ ] Update CHANGELOG (if exists)")
        print("  [ ] Run all tests")
        print("  [ ] Update documentation")
        print("  [ ] Commit all changes")
        print("  [ ] Tag the release (git tag -a v1.0.0 -m 'Release v1.0.0')")
        print("  [ ] Push tag (git push origin v1.0.0)")
        print("\nWhen ready, run:")
        print("  1. doit build        # Build distributions")
        print("  2. doit upload-test  # Test on TestPyPI")
        print("  3. doit upload       # Upload to PyPI")
    
    return {
        "actions": [show_checklist],
        "verbosity": 2,
        "doc": "Show release preparation checklist",
    }


def task_upload_test():
    """Upload package to TestPyPI."""
    return {
        "actions": [
            lambda: print("Uploading to TestPyPI..."),
            "python3 -m twine upload --repository testpypi dist/*",
            lambda: print("✓ Upload to TestPyPI complete"),
            lambda: print("Install from TestPyPI with:"),
            lambda: print("  pip install -i https://test.pypi.org/simple/ service-launch-system"),
        ],
        "task_dep": ["build"],
        "verbosity": 2,
        "doc": "Upload distribution to TestPyPI (test repository)",
    }


def task_upload():
    """Upload package to PyPI."""
    def confirm_upload():
        print("=" * 50)
        print("WARNING: This will upload to the real PyPI!")
        print("Make sure you have:")
        print("  1. Updated the version in pyproject.toml")
        print("  2. Tested the package thoroughly")
        print("  3. Updated the README and documentation")
        print("  4. Set up PyPI credentials (~/.pypirc or keyring)")
        print("=" * 50)
        response = input("Press Enter to continue or Ctrl+C to cancel...")
        return True
    
    return {
        "actions": [
            confirm_upload,
            "python3 -m twine upload dist/*",
            lambda: print("✓ Upload to PyPI complete"),
            lambda: print("Install from PyPI with:"),
            lambda: print("  pip install service-launch-system"),
        ],
        "task_dep": ["build"],
        "verbosity": 2,
        "doc": "Upload distribution to PyPI (PRODUCTION - use with caution)",
    }


def task_run_example():
    """Run the hello-service example."""
    def run_example():
        example_dir = Path("examples/hello-service")
        if not example_dir.exists():
            print(f"✗ Example directory {example_dir} not found")
            return False
        
        print("Running hello-service example...")
        os.chdir(example_dir)
        result = run_command("python build.py", check=False)
        if result.returncode == 0:
            print("✓ Example ran successfully")
            print(result.stdout)
        else:
            print(f"✗ Example failed:\n{result.stdout}")
            if result.stderr:
                print(f"Errors:\n{result.stderr}")
        os.chdir("../..")
        return result.returncode == 0
    
    return {
        "actions": [run_example],
        "verbosity": 2,
        "doc": "Run the hello-service example",
    }


def task_security():
    """Run security checks."""
    return {
        "actions": [
            "python3 -m pip install safety bandit",
            lambda: print("Running safety check..."),
            "safety check",
            lambda: print("Running bandit security scan..."),
            "bandit -r service_launch_system/",
            lambda: print("✓ Security checks complete"),
        ],
        "verbosity": 2,
        "doc": "Run security vulnerability checks",
    }


# Default task configuration
DOIT_CONFIG = {
    "default_tasks": ["build"],
    "verbosity": 2,
}