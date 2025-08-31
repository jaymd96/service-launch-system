"""SLS Package generation and management"""

import os
import toml
import yaml
import subprocess
import shutil
import json
from pathlib import Path
from datetime import datetime
from typing import Dict, List, Any, Optional

from .environment import PixiEnvironment, PixiBuilder


class SLSManifest:
    """SLS manifest.yml generator"""

    def __init__(self, service_name: str, version: str, bundle_id: str,
                 description: Optional[str] = None, product_dependencies: List[Dict] = None):
        self.service_name = service_name
        self.version = version
        self.bundle_id = bundle_id
        self.description = description
        self.product_dependencies = product_dependencies or []

    def generate(self) -> Dict[str, Any]:
        """Generate manifest content"""
        manifest = {
            "manifest-version": "1.0",
            "product-type": "service.v1",
            "product-group": self.bundle_id.rsplit('.', 1)[0],
            "product-name": self.service_name,
            "product-version": self.version,
            "extensions": {}
        }

        if self.description:
            manifest["extensions"]["description"] = self.description

        if self.product_dependencies:
            manifest["extensions"]["product-dependencies"] = self.product_dependencies

        # Add build metadata
        manifest["extensions"]["build-info"] = {
            "build-time": datetime.now().isoformat(),
            "python-runtime": "pixi",
            "target-platform": "macos"
        }

        return manifest


class SLSScriptGenerator:
    """Generate SLS service scripts for Pixi-based deployments"""

    def __init__(self, config, pixi_env: PixiEnvironment):
        self.config = config
        self.pixi_env = pixi_env

    def generate_launcher_script(self) -> str:
        """Generate main service launcher"""
        return f'''#!/bin/bash
# Service: {self.config.name}
# Generated: {datetime.now().isoformat()}

set -euo pipefail

SERVICE_HOME="$(cd "$(dirname "${{BASH_SOURCE[0]}}")/.." && pwd)"
SERVICE_NAME="{self.config.name}"
PIXI_PROJECT_DIR="$SERVICE_HOME/lib/$SERVICE_NAME-app"

# Add pixi to PATH if installed in standard location
if [[ -d "$HOME/.pixi/bin" ]]; then
    export PATH="$HOME/.pixi/bin:$PATH"
    echo "[$(date)] Found pixi at $HOME/.pixi/bin" >&2
else
    echo "[$(date)] WARNING: Pixi not found at $HOME/.pixi/bin" >&2
fi

# Log pixi availability
if command -v pixi &> /dev/null; then
    echo "[$(date)] Pixi available: $(which pixi)" >&2
    echo "[$(date)] Pixi version: $(pixi --version 2>&1)" >&2
else
    echo "[$(date)] ERROR: Pixi not found in PATH" >&2
fi

# Detect architecture
case "$(uname -m)" in
    arm64|aarch64) ARCH="arm64" ;;
    x86_64) ARCH="x86_64" ;;
    *) echo "Unsupported architecture: $(uname -m)"; exit 1 ;;
esac

# Check for pre-built environment
if [[ -d "$PIXI_PROJECT_DIR/.pixi/envs/default" ]]; then
    echo "[$(date)] Found Pixi environment at $PIXI_PROJECT_DIR/.pixi/envs/default" >&2
    
    # Use pre-built environment
    cd "$PIXI_PROJECT_DIR"
    
    # Export environment variables
    {self._format_env_exports()}
    
    echo "[$(date)] Activating Pixi environment..." >&2
    
    # Use pixi shell-hook to activate environment
    eval "$(pixi shell-hook --manifest-path "$PIXI_PROJECT_DIR/pixi.toml")"
    
    echo "[$(date)] Starting service: python -m {self.config.main_module} {' '.join(self.config.service_args)}" >&2
    
    # Execute service directly
    exec python -m {self.config.main_module} {' '.join(self.config.service_args)} "$@"
else
    echo "[$(date)] No Pixi environment found, using pixi run fallback" >&2
    
    # Fallback to pixi run if environment not pre-built
    if ! command -v pixi &> /dev/null; then
        echo "[$(date)] ERROR: pixi not found and environment not pre-built" >&2
        echo "[$(date)] Run setup.sh first or install pixi from https://pixi.sh" >&2
        exit 1
    fi
    
    cd "$PIXI_PROJECT_DIR"
    {self._format_env_exports()}
    
    echo "[$(date)] Running: pixi run start" >&2
    exec pixi run start "$@"
fi
'''

    def generate_health_check_script(self) -> Optional[str]:
        """Generate health check script"""
        if not self.config.health_check_args:
            return None

        return f'''#!/bin/bash
set -euo pipefail

# Debug mode from environment
if [[ "${{SLS_DEBUG:-0}}" == "1" ]]; then
    set -x
    export PS4='+ [${{BASH_SOURCE##*/}}:${{LINENO}}] '
fi

SERVICE_HOME="$(cd "$(dirname "${{BASH_SOURCE[0]}}")/.." && pwd)"
SERVICE_NAME="{self.config.name}"
PIXI_PROJECT_DIR="$SERVICE_HOME/lib/$SERVICE_NAME-app"

# Debug: Print key variables
if [[ "${{SLS_DEBUG:-0}}" == "1" ]]; then
    echo "=== Debug Variables ===" >&2
    echo "SERVICE_HOME: $SERVICE_HOME" >&2
    echo "SERVICE_NAME: $SERVICE_NAME" >&2
    echo "PIXI_PROJECT_DIR: $PIXI_PROJECT_DIR" >&2
    echo "==================" >&2
fi

# Verify Pixi installation
if ! command -v pixi &> /dev/null; then
    echo "Error: pixi not found"
    exit 1
fi

cd "$PIXI_PROJECT_DIR"
{self._format_env_exports()}

# Run health check task
exec pixi run health-check
'''

    def generate_init_script(self) -> str:
        """Generate process management script"""
        return f'''#!/bin/bash
set -euo pipefail

SERVICE_NAME="{self.config.name}"
SERVICE_HOME="$(cd "$(dirname "${{BASH_SOURCE[0]}}")/.." && pwd)"
PID_FILE="$SERVICE_HOME/../var/run/$SERVICE_NAME.pid"
LOG_FILE="$SERVICE_HOME/../var/log/$SERVICE_NAME.log"
LAUNCHER="$SERVICE_HOME/bin/{self.config.name}-launcher"

# Ensure directories exist
mkdir -p "$(dirname "$PID_FILE")"
mkdir -p "$(dirname "$LOG_FILE")"

case "${{1:-}}" in
    start)
        if [[ -f "$PID_FILE" ]] && kill -0 "$(cat "$PID_FILE")" 2>/dev/null; then
            echo "$SERVICE_NAME already running (PID $(cat "$PID_FILE"))"
            exit 1
        fi
        
        echo "Starting $SERVICE_NAME..."
        nohup "$LAUNCHER" >> "$LOG_FILE" 2>&1 &
        echo $! > "$PID_FILE"
        echo "$SERVICE_NAME started (PID $!)"
        ;;
        
    stop)
        if [[ ! -f "$PID_FILE" ]]; then
            echo "$SERVICE_NAME not running"
            exit 1
        fi
        
        PID="$(cat "$PID_FILE")"
        if ! kill -0 "$PID" 2>/dev/null; then
            echo "$SERVICE_NAME not running (stale PID)"
            rm -f "$PID_FILE"
            exit 1
        fi
        
        echo "Stopping $SERVICE_NAME (PID $PID)..."
        kill "$PID"
        
        # Wait for graceful shutdown
        for i in {{1..30}}; do
            if ! kill -0 "$PID" 2>/dev/null; then
                rm -f "$PID_FILE"
                echo "$SERVICE_NAME stopped"
                exit 0
            fi
            sleep 1
        done
        
        echo "Force stopping $SERVICE_NAME..."
        kill -9 "$PID" 2>/dev/null || true
        rm -f "$PID_FILE"
        echo "$SERVICE_NAME force stopped"
        ;;
        
    status)
        if [[ -f "$PID_FILE" ]] && kill -0 "$(cat "$PID_FILE")" 2>/dev/null; then
            echo "$SERVICE_NAME running (PID $(cat "$PID_FILE"))"
            exit 0
        else
            echo "$SERVICE_NAME not running"
            exit 1
        fi
        ;;
        
    console)
        if [[ -f "$PID_FILE" ]] && kill -0 "$(cat "$PID_FILE")" 2>/dev/null; then
            echo "$SERVICE_NAME already running (PID $(cat "$PID_FILE"))"
            exit 1
        fi
        
        echo "Starting $SERVICE_NAME in console mode..."
        export SLS_DEBUG="${{SLS_DEBUG:-0}}"
        exec "$LAUNCHER"
        ;;
        
    *)
        echo "Usage: $0 {{start|stop|status|console}}"
        exit 1
        ;;
esac
'''

    def generate_setup_script(self) -> str:
        """Generate post-build setup script"""
        return f'''#!/bin/bash
# One-time setup for {self.config.name}-{self.config.version}
set -euo pipefail

# Debug mode from environment
if [[ "${{SLS_DEBUG:-0}}" == "1" ]]; then
    set -x
    export PS4='+ [${{BASH_SOURCE##*/}}:${{LINENO}}] '
fi

SCRIPT_DIR="$(cd "$(dirname "${{BASH_SOURCE[0]}}")" && pwd)"
SERVICE_NAME="{self.config.name}"
SERVICE_VERSION="{self.config.version}"
PIXI_PROJECT_DIR="$SCRIPT_DIR/service/lib/$SERVICE_NAME-app"

echo "===================================="
echo "Setting up $SERVICE_NAME v$SERVICE_VERSION"
echo "===================================="

# Check if environment is pre-built
if [[ -d "$PIXI_PROJECT_DIR/.pixi/envs/default" ]]; then
    echo "✓ Pre-built Pixi environment found"
    
    # Verify environment metadata
    if [[ -f "$PIXI_PROJECT_DIR/.pixi/envs/default/conda-meta/sls_build_info.json" ]]; then
        echo "✓ Environment metadata verified"
    fi
else
    echo "No pre-built environment found. Building now..."
    
    # Validate Pixi installation
    {PixiBuilder.generate_setup_validation()}
    
    if ! validate_pixi; then
        exit 1
    fi
    
    echo ""
    echo "Installing dependencies with Pixi..."
    cd "$PIXI_PROJECT_DIR"
    
    if [[ "${{SLS_DEBUG:-0}}" == "1" ]]; then
        pixi install --verbose
    else
        pixi install
    fi
fi

echo ""
echo "Running initialization tasks..."
cd "$PIXI_PROJECT_DIR"

# Run setup task if defined
if pixi task list 2>/dev/null | grep -q "^setup\\s"; then
    echo "Running setup task..."
    pixi run setup
fi

# Verify installation
echo ""
echo "Verifying installation..."
if pixi run python -c "print('Python environment ready')" &>/dev/null; then
    echo "✓ Pixi environment ready"
else
    echo "✗ Pixi environment verification failed"
    exit 1
fi

echo ""
echo "===================================="
echo "✅ Setup complete!"
echo ""
echo "To run the service:"
echo "  Start:   $SCRIPT_DIR/service/bin/init.sh start"
echo "  Stop:    $SCRIPT_DIR/service/bin/init.sh stop"
echo "  Console: $SCRIPT_DIR/service/bin/init.sh console"
echo "  Status:  $SCRIPT_DIR/service/bin/init.sh status"
echo ""
{self._health_check_info()}
echo "===================================="
'''

    def _format_env_exports(self) -> str:
        """Format environment variable exports"""
        exports = []
        for key, value in self.config.env_vars.items():
            exports.append(f'export {key}="{value}"')
        return '\n'.join(exports)

    def _health_check_info(self) -> str:
        """Generate health check information"""
        if self.config.health_check_args:
            return '''echo "Health check:"
echo "  $SCRIPT_DIR/service/monitoring/bin/check.sh"'''
        return '# No health check configured'


class SLSPackage:
    """Complete SLS package builder using Pixi"""

    def __init__(self, config, pixi_env: PixiEnvironment, manifest: SLSManifest):
        self.config = config
        self.pixi_env = pixi_env
        self.manifest = manifest
        self.script_gen = SLSScriptGenerator(config, pixi_env)
        self.dist_dir: Optional[Path] = None

    def build(self, output_dir: Path, source_dir: Path) -> Path:
        """Build complete SLS package structure"""
        self.dist_dir = output_dir / f"{self.config.name}-{self.config.version}"

        # Clean and create structure
        if self.dist_dir.exists():
            shutil.rmtree(self.dist_dir)

        self._create_directory_structure()
        self._copy_source_code(source_dir)
        self._generate_project_files()
        self._build_pixi_environment()  # Build environment at package time
        self._generate_scripts()
        self._generate_manifest()
        self._generate_setup_script()
        self._generate_build_files()

        return self.dist_dir

    def _create_directory_structure(self):
        """Create SLS directory structure"""
        directories = [
            self.dist_dir / "deployment",
            self.dist_dir / "service" / "bin",
            self.dist_dir / "service" / "lib",
            self.dist_dir / "service" / "monitoring" / "bin",
            self.dist_dir / "var" / "conf",
            self.dist_dir / "var" / "data",
            self.dist_dir / "var" / "log",
            self.dist_dir / "var" / "run"
        ]

        for directory in directories:
            directory.mkdir(parents=True, exist_ok=True)

    def _copy_source_code(self, source_dir: Path):
        """Copy source modules to distribution"""
        app_dir = self.dist_dir / "service" / "lib" / f"{self.config.name}-app"
        app_dir.mkdir(exist_ok=True)

        # Copy specified modules
        for module in self.config.source_modules:
            module_path = source_dir / module

            if not module_path.exists():
                # Try as a Python module path (e.g., "my_package.submodule")
                module_as_path = Path(module.replace('.', '/'))
                module_path = source_dir / module_as_path

                if not module_path.exists():
                    raise FileNotFoundError(f"Module not found: {module}")

            # Determine destination
            if module_path.is_dir():
                # Copy entire directory
                dest_path = app_dir / module_path.name
                shutil.copytree(module_path, dest_path, dirs_exist_ok=True)
            else:
                # Single file - preserve directory structure
                relative_path = module_path.relative_to(source_dir)
                dest_path = app_dir / relative_path
                dest_path.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(module_path, dest_path)

        # Copy extra files
        for source, dest in self.config.extra_files.items():
            source_path = source_dir / source
            dest_path = app_dir / dest
            if source_path.exists():
                dest_path.parent.mkdir(parents=True, exist_ok=True)
                if source_path.is_dir():
                    shutil.copytree(source_path, dest_path, dirs_exist_ok=True)
                else:
                    shutil.copy2(source_path, dest_path)

        # Ensure __init__.py files exist for all Python directories
        for root, dirs, files in os.walk(app_dir):
            if any(f.endswith('.py') for f in files):
                init_file = Path(root) / "__init__.py"
                if not init_file.exists():
                    module_name = Path(root).relative_to(app_dir).as_posix().replace('/', '.')
                    init_file.write_text(f'"""Module {module_name}"""\n__version__ = "{self.config.version}"\n')

    def _build_pixi_environment(self):
        """Prepare Pixi environment configuration (build happens at deployment)"""
        app_dir = self.dist_dir / "service" / "lib" / f"{self.config.name}-app"

        print(f"Preparing Pixi environment configuration for {self.config.name}...")

        # Check if pixi is available on build system (optional)
        try:
            subprocess.run(["pixi", "--version"], capture_output=True, check=True)
            print("✓ Pixi is available on build system")
        except (subprocess.CalledProcessError, FileNotFoundError):
            print("⚠ Pixi not found on build system - will be required at deployment")

        # Don't pre-build the environment - it will be built at deployment time
        # This ensures the environment is built for the target system, not the build system
        print("✓ Pixi environment will be built at deployment time")
        
        # Just verify the project files are in place
        if not (app_dir / "pixi.toml").exists():
            raise RuntimeError("pixi.toml not found - project files must be generated first")
        
        if not (app_dir / "pyproject.toml").exists():
            raise RuntimeError("pyproject.toml not found - project files must be generated first")

    def _generate_project_files(self):
        """Generate Pixi project configuration"""
        app_dir = self.dist_dir / "service" / "lib" / f"{self.config.name}-app"

        # Generate pixi.toml
        pixi_content = self.pixi_env.generate_pixi_toml(self.config)
        with open(app_dir / "pixi.toml", 'w') as f:
            toml.dump(pixi_content, f)

        # Generate minimal pyproject.toml for Python compatibility
        pyproject_content = self.pixi_env.generate_pyproject_toml(self.config)
        with open(app_dir / "pyproject.toml", 'w') as f:
            toml.dump(pyproject_content, f)

        # Generate README
        readme_content = f"""# {self.config.name}

{self.config.description or f"Service package for {self.config.name}"}

## Installation

This package is managed by Pixi. Run `pixi install` to set up the environment.

## Usage

- Start service: `pixi run start`
- Health check: `pixi run health-check`
- List all tasks: `pixi task list`

## Version

{self.config.version}
"""
        (app_dir / "README.md").write_text(readme_content)

    def _generate_scripts(self):
        """Generate service management scripts"""
        bin_dir = self.dist_dir / "service" / "bin"

        # Generate launcher script
        launcher_script = self.script_gen.generate_launcher_script()
        launcher_path = bin_dir / f"{self.config.name}-launcher"
        launcher_path.write_text(launcher_script)
        launcher_path.chmod(0o755)

        # Generate init.sh
        init_script = self.script_gen.generate_init_script()
        init_path = bin_dir / "init.sh"
        init_path.write_text(init_script)
        init_path.chmod(0o755)

        # Generate health check script
        health_script = self.script_gen.generate_health_check_script()
        if health_script:
            health_path = self.dist_dir / "service" / "monitoring" / "bin" / "check.sh"
            health_path.write_text(health_script)
            health_path.chmod(0o755)

    def _generate_setup_script(self):
        """Generate post-build setup script"""
        setup_script = self.script_gen.generate_setup_script()
        setup_path = self.dist_dir / "setup.sh"
        setup_path.write_text(setup_script)
        setup_path.chmod(0o755)

    def _generate_manifest(self):
        """Generate SLS manifest"""
        manifest_content = self.manifest.generate()
        manifest_path = self.dist_dir / "deployment" / "manifest.yml"
        with open(manifest_path, 'w') as f:
            yaml.dump(manifest_content, f, default_flow_style=False)

    def _generate_build_files(self):
        """Generate build-time files"""
        app_dir = self.dist_dir / "service" / "lib" / f"{self.config.name}-app"

        # Generate build script
        build_script = PixiBuilder.generate_build_script(self.config.name)
        build_path = app_dir / "build.sh"
        build_path.write_text(build_script)
        build_path.chmod(0o755)

        # Generate .gitignore
        gitignore_content = """# Pixi
.pixi/
*.egg-info/

# Python
__pycache__/
*.py[cod]
*$py.class
.Python
.venv/
venv/

# IDE
.vscode/
.idea/
*.swp

# Logs
*.log

# Build
build/
dist/
"""
        (app_dir / ".gitignore").write_text(gitignore_content)

    def create_tarball(self) -> Path:
        """Create SLS tarball distribution"""
        if not self.dist_dir:
            raise RuntimeError("Package must be built before creating tarball")

        tarball_path = self.dist_dir.parent / f"{self.config.name}-{self.config.version}.sls.tgz"

        subprocess.run([
            "tar", "-czf", str(tarball_path),
            "-C", str(self.dist_dir.parent),
            self.dist_dir.name
        ], check=True)

        return tarball_path

    def validate_package(self) -> List[str]:
        """Validate package structure and content"""
        issues = []

        if not self.dist_dir or not self.dist_dir.exists():
            return ["Package not built"]

        # Required files
        required_files = [
            "deployment/manifest.yml",
            "service/bin/init.sh",
            f"service/bin/{self.config.name}-launcher",
            f"service/lib/{self.config.name}-app/pixi.toml",
            f"service/lib/{self.config.name}-app/pyproject.toml",
            "setup.sh"
        ]

        for req_file in required_files:
            file_path = self.dist_dir / req_file
            if not file_path.exists():
                issues.append(f"Missing required file: {req_file}")

        # Executable permissions
        executable_files = [
            "service/bin/init.sh",
            f"service/bin/{self.config.name}-launcher",
            "setup.sh"
        ]

        if self.config.health_check_args:
            executable_files.append("service/monitoring/bin/check.sh")

        for exec_file in executable_files:
            file_path = self.dist_dir / exec_file
            if file_path.exists() and not os.access(file_path, os.X_OK):
                issues.append(f"File not executable: {exec_file}")

        # Validate Pixi configuration
        pixi_toml_path = self.dist_dir / f"service/lib/{self.config.name}-app/pixi.toml"
        if pixi_toml_path.exists():
            try:
                with open(pixi_toml_path) as f:
                    pixi_config = toml.load(f)
                if "workspace" not in pixi_config:
                    issues.append("Invalid pixi.toml: missing workspace section")
            except Exception as e:
                issues.append(f"Invalid pixi.toml: {e}")

        return issues