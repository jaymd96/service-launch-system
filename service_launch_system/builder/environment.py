"""Pixi environment configuration and management"""

import re
from typing import Dict, List, Any, Optional, Set
from dataclasses import dataclass, field
from pathlib import Path


@dataclass
class PixiFeature:
    """Pixi feature configuration"""
    name: str
    conda_deps: Dict[str, str] = field(default_factory=dict)
    pypi_deps: Dict[str, str] = field(default_factory=dict)
    platforms: List[str] = field(default_factory=list)
    channels: List[str] = field(default_factory=list)
    system_requirements: Dict[str, str] = field(default_factory=dict)
    activation_scripts: List[str] = field(default_factory=list)
    tasks: Dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        """Convert feature to pixi.toml format"""
        feature_dict = {}

        if self.conda_deps:
            feature_dict["dependencies"] = self.conda_deps

        if self.pypi_deps:
            feature_dict["pypi-dependencies"] = self.pypi_deps

        if self.platforms:
            feature_dict["platforms"] = self.platforms

        if self.channels:
            feature_dict["channels"] = self.channels

        if self.system_requirements:
            feature_dict["system-requirements"] = self.system_requirements

        if self.activation_scripts:
            feature_dict["activation"] = {"scripts": self.activation_scripts}

        if self.tasks:
            feature_dict["tasks"] = self.tasks

        return feature_dict


class PixiEnvironment:
    """Pixi environment configuration manager"""

    def __init__(self, service_name: str, version: str, python_version: str = "3.11"):
        self.service_name = service_name
        self.version = version
        self.python_version = python_version

        # Core features
        self.default_feature = PixiFeature(
            name="default",
            conda_deps={},
            pypi_deps={},
            platforms=["osx-64", "osx-arm64"]  # macOS only
        )

        self.features: Dict[str, PixiFeature] = {"default": self.default_feature}
        self.environments: Dict[str, List[str]] = {"default": ["default"]}

        # Default channels
        self.workspace_channels = ["conda-forge"]

        # Build dependencies tracking
        self.build_deps_conda: Set[str] = set()
        self.build_deps_pypi: Set[str] = set()

        # Ensure Python is always present
        self._ensure_python()

    def _ensure_python(self):
        """Ensure Python is in dependencies"""
        self.default_feature.conda_deps["python"] = f"{self.python_version}.*"

    def add_conda_dependency(self, package: str, version: Optional[str] = None,
                             feature: str = "default", build_only: bool = False):
        """Add conda dependency to feature"""
        if feature not in self.features:
            self.features[feature] = PixiFeature(name=feature)

        dep_spec = version if version else "*"
        self.features[feature].conda_deps[package] = dep_spec

        if build_only:
            self.build_deps_conda.add(f"{package}={dep_spec}" if version else package)

    def add_pypi_dependency(self, package: str, version: Optional[str] = None,
                            feature: str = "default", build_only: bool = False):
        """Add PyPI dependency to feature"""
        if feature not in self.features:
            self.features[feature] = PixiFeature(name=feature)

        dep_spec = version if version else "*"
        self.features[feature].pypi_deps[package] = dep_spec

        if build_only:
            self.build_deps_pypi.add(f"{package}=={dep_spec}" if version else package)

    def add_task(self, name: str, command: str, depends_on: List[str] = None,
                 feature: str = "default", env: Dict[str, str] = None):
        """Add task to feature"""
        if feature not in self.features:
            self.features[feature] = PixiFeature(name=feature)

        task_def = command
        if depends_on or env:
            task_def = {"cmd": command}
            if depends_on:
                task_def["depends-on"] = depends_on
            if env:
                task_def["env"] = env

        self.features[feature].tasks[name] = task_def

    def add_feature(self, name: str, base_features: List[str] = None,
                    system_requirements: Dict[str, str] = None):
        """Add new feature with optional inheritance"""
        if name in self.features:
            raise ValueError(f"Feature {name} already exists")

        feature = PixiFeature(
            name=name,
            platforms=self.default_feature.platforms.copy()
        )

        if system_requirements:
            feature.system_requirements = system_requirements

        self.features[name] = feature

        # Add to environments
        features_list = base_features.copy() if base_features else []
        if "default" not in features_list and name != "default":
            features_list.insert(0, "default")
        features_list.append(name)

        self.environments[name] = features_list

    def generate_pixi_toml(self, config) -> Dict[str, Any]:
        """Generate pixi.toml content"""
        pixi_config = {
            "workspace": {
                "channels": self.workspace_channels,
                "name": self.service_name,
                "platforms": self.default_feature.platforms,
                "preview": ["pixi-build"]  # Enable build features
            }
        }

        # Add default dependencies and tasks at root level
        if self.default_feature.conda_deps:
            pixi_config["dependencies"] = self.default_feature.conda_deps

        if self.default_feature.pypi_deps:
            pixi_config["pypi-dependencies"] = self.default_feature.pypi_deps

        if self.default_feature.tasks:
            pixi_config["tasks"] = self.default_feature.tasks

        # Add non-default features
        for name, feature in self.features.items():
            if name == "default":
                continue
            feature_dict = feature.to_dict()
            if feature_dict:
                if "feature" not in pixi_config:
                    pixi_config["feature"] = {}
                pixi_config[f"feature.{name}"] = feature_dict

        # Add environments (skip default as it's implicit)
        env_dict = {}
        for name, features in self.environments.items():
            if name != "default":
                # Don't include "default" in the list as Pixi adds it automatically
                env_features = [f for f in features if f != "default"]
                if env_features:
                    env_dict[name] = env_features

        if env_dict:
            pixi_config["environments"] = env_dict

        return pixi_config

    def generate_pyproject_toml(self, config) -> Dict[str, Any]:
        """Generate minimal pyproject.toml for Python package"""
        # Extract Python dependencies for setup
        all_pypi_deps = []
        for feature in self.features.values():
            for dep, version in feature.pypi_deps.items():
                if version == "*":
                    all_pypi_deps.append(dep)
                else:
                    all_pypi_deps.append(f"{dep}=={version}")

        scripts = {}
        if hasattr(config, 'main_module') and config.main_module:
            scripts[self.service_name] = f"{config.main_module}:main"

        return {
            "project": {
                "name": self.service_name,
                "version": self.version,
                "description": getattr(config, 'description', f"{self.service_name} service"),
                "requires-python": f">={self.python_version}",
                "dependencies": all_pypi_deps,
                "scripts": scripts,
                "readme": "README.md",
                "license": {"text": "Private"}
            },
            "build-system": {
                "requires": ["hatchling"],
                "build-backend": "hatchling.build"
            },
            "tool": {
                "hatch": {
                    "version": {
                        "path": "__init__.py"
                    }
                }
            }
        }

    def validate_configuration(self) -> List[str]:
        """Validate Pixi configuration"""
        issues = []

        # Check Python version
        if not re.match(r'^\d+\.\d+$', self.python_version):
            issues.append(f"Invalid Python version format: {self.python_version}")

        # Validate features
        for name, feature in self.features.items():
            # Check dependency specifications
            for dep, version in feature.conda_deps.items():
                if not re.match(r'^[a-zA-Z0-9_\-]+$', dep):
                    issues.append(f"Invalid conda package name in {name}: {dep}")

            for dep, version in feature.pypi_deps.items():
                if not re.match(r'^[a-zA-Z0-9_\-\[\]]+$', dep):
                    issues.append(f"Invalid PyPI package name in {name}: {dep}")

        # Validate environments reference existing features
        for env_name, features in self.environments.items():
            for feature in features:
                if feature not in self.features:
                    issues.append(f"Environment {env_name} references non-existent feature: {feature}")

        return issues


class PixiBuilder:
    """Helper for building with Pixi"""

    @staticmethod
    def generate_build_script(service_name: str, pixi_env_name: str = "default") -> str:
        """Generate build-time dependency installation script"""
        return f'''#!/bin/bash
# Build script for {service_name}
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${{BASH_SOURCE[0]}}")" && pwd)"
cd "$SCRIPT_DIR"

echo "Building {service_name} with Pixi..."

# Ensure pixi is available
if ! command -v pixi &> /dev/null; then
    echo "Error: pixi not found in PATH"
    echo "Install pixi: https://pixi.sh/latest/#installation"
    exit 1
fi

# Install build dependencies
echo "Installing dependencies..."
pixi install --locked

# Run build tasks if defined
if pixi task list 2>/dev/null | grep -q "^build\\s"; then
    echo "Running build task..."
    pixi run build
fi

echo "Build complete!"
'''

    @staticmethod
    def generate_setup_validation() -> str:
        """Generate validation for Pixi setup"""
        return '''
# Validate Pixi installation
validate_pixi() {
    if ! command -v pixi &> /dev/null; then
        echo "Error: pixi not found in PATH"
        echo ""
        echo "Please install Pixi first:"
        echo "  curl -fsSL https://pixi.sh/install.sh | bash"
        echo ""
        echo "Or visit: https://pixi.sh/latest/#installation"
        return 1
    fi

    local pixi_version
    pixi_version=$(pixi --version 2>/dev/null | cut -d' ' -f2)
    echo "Found Pixi version: $pixi_version"

    return 0
}
'''