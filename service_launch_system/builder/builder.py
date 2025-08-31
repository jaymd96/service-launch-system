"""SLS Service Package Builder with Pixi"""

from dataclasses import dataclass, field
from typing import Dict, List, Any, Optional
from pathlib import Path
import platform
import subprocess
import tempfile
import shutil

from .package import SLSPackage, SLSManifest
from .environment import PixiEnvironment, PixiBuilder


@dataclass
class ServiceConfig:
    """Service configuration container"""
    name: str
    version: str = "1.0.0"
    description: Optional[str] = None
    bundle_id: Optional[str] = None

    # Python configuration
    python_version: str = "3.11"
    main_module: Optional[str] = None
    health_check_args: List[str] = field(default_factory=list)
    service_args: List[str] = field(default_factory=list)

    # Dependencies - unified approach
    conda_deps: List[str] = field(default_factory=list)
    pypi_deps: List[str] = field(default_factory=list)
    build_deps: List[str] = field(default_factory=list)  # Build-time dependencies

    # Features and environments
    features: Dict[str, Dict[str, Any]] = field(default_factory=dict)
    environments: Dict[str, List[str]] = field(default_factory=dict)

    # Environment configuration
    env_vars: Dict[str, str] = field(default_factory=dict)
    system_requirements: Dict[str, str] = field(default_factory=dict)

    # Build configuration
    source_modules: List[str] = field(default_factory=list)
    extra_files: Dict[str, str] = field(default_factory=dict)
    tasks: Dict[str, str] = field(default_factory=dict)

    # Product dependencies
    product_deps: List[Dict[str, str]] = field(default_factory=list)

    # macOS specific
    auto_start: bool = True
    keep_alive: bool = True


class SLSBuilder:
    """Fluent interface for SLS service package creation using Pixi"""

    def __init__(self):
        self._config = ServiceConfig(name="")
        self._validated = False

    def service_name(self, name: str) -> 'SLSBuilder':
        """Set service name and derive bundle identifier"""
        self._config.name = name
        if not self._config.bundle_id:
            self._config.bundle_id = f"com.cre8tivemess.{name.replace('-', '_')}"
        return self

    def version(self, version: str) -> 'SLSBuilder':
        """Set service version"""
        self._config.version = version
        return self

    def description(self, desc: str) -> 'SLSBuilder':
        """Set service description"""
        self._config.description = desc
        return self

    def bundle_identifier(self, bundle_id: str) -> 'SLSBuilder':
        """Override default bundle identifier"""
        self._config.bundle_id = bundle_id
        return self

    def python_version(self, version: str) -> 'SLSBuilder':
        """Set Python version requirement"""
        self._config.python_version = version
        return self

    def main_module(self, module: str) -> 'SLSBuilder':
        """Set main entry module"""
        self._config.main_module = module
        return self

    def service_args(self, *args: str) -> 'SLSBuilder':
        """Set service startup arguments"""
        self._config.service_args = list(args)
        return self

    def health_check(self, *args: str) -> 'SLSBuilder':
        """Set health check arguments"""
        self._config.health_check_args = list(args)
        return self

    def with_conda_dependencies(self, *packages: str) -> 'SLSBuilder':
        """Add conda dependencies"""
        self._config.conda_deps.extend(packages)
        return self

    def with_pypi_dependencies(self, *packages: str) -> 'SLSBuilder':
        """Add PyPI dependencies"""
        self._config.pypi_deps.extend(packages)
        return self

    def with_build_dependencies(self, *packages: str) -> 'SLSBuilder':
        """Add build-time dependencies"""
        self._config.build_deps.extend(packages)
        return self

    def add_feature(self, name: str, conda_deps: List[str] = None,
                    pypi_deps: List[str] = None, system_reqs: Dict[str, str] = None) -> 'SLSBuilder':
        """Add a feature configuration"""
        feature_config = {}
        if conda_deps:
            feature_config['conda_deps'] = conda_deps
        if pypi_deps:
            feature_config['pypi_deps'] = pypi_deps
        if system_reqs:
            feature_config['system_requirements'] = system_reqs

        self._config.features[name] = feature_config
        return self

    def add_environment(self, name: str, features: List[str]) -> 'SLSBuilder':
        """Add an environment composed of features"""
        self._config.environments[name] = features
        return self

    def environment_vars(self, **env_vars: str) -> 'SLSBuilder':
        """Set environment variables"""
        self._config.env_vars.update(env_vars)
        return self

    def system_requirements(self, **requirements: str) -> 'SLSBuilder':
        """Set system requirements (e.g., cuda version)"""
        self._config.system_requirements.update(requirements)
        return self

    def include_module(self, module_path: str) -> 'SLSBuilder':
        """Include source module in package
        
        Supports:
        - Directory paths: 'src/mymodule'
        - Python module notation: 'mymodule.submodule'
        - Individual files: 'scripts/util.py'
        """
        self._config.source_modules.append(module_path)
        return self

    def include_directory(self, dir_path: str, dest: str = None) -> 'SLSBuilder':
        """Include entire directory structure
        
        Args:
            dir_path: Source directory path
            dest: Optional destination path (defaults to basename)
        """
        if dest:
            self._config.extra_files[dir_path] = dest
        else:
            self._config.source_modules.append(dir_path)
        return self

    def include_file(self, source: str, dest: str) -> 'SLSBuilder':
        """Include additional file in package"""
        self._config.extra_files[source] = dest
        return self

    def add_task(self, name: str, command: str, depends_on: List[str] = None) -> 'SLSBuilder':
        """Add a Pixi task"""
        if depends_on:
            self._config.tasks[name] = {"cmd": command, "depends-on": depends_on}
        else:
            self._config.tasks[name] = command
        return self

    def product_dependency(self, group: str, name: str, version: str,
                           max_version: Optional[str] = None) -> 'SLSBuilder':
        """Add SLS product dependency"""
        dep = {
            "product-group": group,
            "product-name": name,
            "minimum-version": version,
            "recommended-version": version,
            "maximum-version": max_version or f"{version.split('.')[0]}.x.x"
        }
        self._config.product_deps.append(dep)
        return self

    def auto_start(self, enabled: bool = True) -> 'SLSBuilder':
        """Configure automatic startup"""
        self._config.auto_start = enabled
        return self

    def keep_alive(self, enabled: bool = True) -> 'SLSBuilder':
        """Configure process monitoring"""
        self._config.keep_alive = enabled
        return self

    def build_for_macos(self) -> 'SLSBuilder':
        """Validate macOS compatibility and prepare for build"""
        if platform.system() != "Darwin":
            raise RuntimeError("macOS build target requires Darwin platform")

        self._validate_config()
        self._validated = True
        return self

    def _validate_config(self):
        """Validate service configuration"""
        errors = []

        if not self._config.name:
            errors.append("Service name required")

        if not self._config.main_module:
            errors.append("Main module required")

        if not self._config.source_modules:
            errors.append("At least one source module required")

        if not self._config.bundle_id:
            errors.append("Bundle identifier required")

        # Validate Python version format
        try:
            major, minor = self._config.python_version.split('.')[:2]
            if int(major) < 3 or (int(major) == 3 and int(minor) < 11):
                errors.append("Python 3.11+ required")
        except ValueError:
            errors.append("Invalid Python version format")

        if errors:
            raise ValueError("Configuration errors: " + "; ".join(errors))

    def to_package(self, output_dir: Path, source_dir: Optional[Path] = None) -> SLSPackage:
        """Build SLS package structure with Pixi"""
        if not self._validated:
            raise RuntimeError("Must call build_for_macos() before package generation")

        source_dir = source_dir or Path.cwd()

        # Create Pixi environment
        pixi_env = PixiEnvironment(
            service_name=self._config.name,
            version=self._config.version,
            python_version=self._config.python_version
        )

        # Add conda dependencies
        for dep in self._config.conda_deps:
            if '=' in dep:
                pkg, version = dep.split('=', 1)
                pixi_env.add_conda_dependency(pkg, version)
            else:
                pixi_env.add_conda_dependency(dep)

        # Add PyPI dependencies
        for dep in self._config.pypi_deps:
            # Handle various version specifiers
            import re
            match = re.match(r'^([a-zA-Z0-9_-]+)(.*)$', dep)
            if match:
                pkg = match.group(1)
                version_spec = match.group(2).strip()
                if version_spec:
                    # Pixi uses different syntax for PyPI deps
                    if version_spec.startswith('>='):
                        # For >=2.0, use >=2.0,<3
                        base_version = version_spec[2:]
                        major = base_version.split('.')[0]
                        next_major = str(int(major) + 1)
                        version = f">={base_version},<{next_major}"
                    elif version_spec.startswith('=='):
                        version = version_spec[2:]
                    else:
                        version = "*"
                    pixi_env.add_pypi_dependency(pkg, version)
                else:
                    pixi_env.add_pypi_dependency(pkg)
            else:
                pixi_env.add_pypi_dependency(dep)

        # Add build dependencies
        for dep in self._config.build_deps:
            if '=' in dep:
                pkg, version = dep.split('=', 1)
                pixi_env.add_conda_dependency(pkg, version, build_only=True)
            else:
                pixi_env.add_conda_dependency(dep, build_only=True)

        # Add custom features
        for feature_name, feature_config in self._config.features.items():
            pixi_env.add_feature(
                feature_name,
                system_requirements=feature_config.get('system_requirements')
            )

            # Add dependencies to feature
            for dep in feature_config.get('conda_deps', []):
                if '=' in dep:
                    pkg, version = dep.split('=', 1)
                    pixi_env.add_conda_dependency(pkg, version, feature=feature_name)
                else:
                    pixi_env.add_conda_dependency(dep, feature=feature_name)

            for dep in feature_config.get('pypi_deps', []):
                if '==' in dep:
                    pkg, version = dep.split('==', 1)
                    pixi_env.add_pypi_dependency(pkg, version, feature=feature_name)
                else:
                    pixi_env.add_pypi_dependency(dep, feature=feature_name)

        # Add system requirements to default feature if specified
        if self._config.system_requirements:
            pixi_env.default_feature.system_requirements = self._config.system_requirements

        # Add tasks
        pixi_env.add_task("start", f"python -m {self._config.main_module} {' '.join(self._config.service_args)}")

        if self._config.health_check_args:
            pixi_env.add_task("health-check",
                              f"python -m {self._config.main_module} {' '.join(self._config.health_check_args)}")

        # Add custom tasks
        for task_name, task_def in self._config.tasks.items():
            if isinstance(task_def, dict):
                pixi_env.add_task(task_name, task_def['cmd'], task_def.get('depends-on'))
            else:
                pixi_env.add_task(task_name, task_def)

        # Create SLS manifest
        manifest = SLSManifest(
            service_name=self._config.name,
            version=self._config.version,
            bundle_id=self._config.bundle_id,
            description=self._config.description,
            product_dependencies=self._config.product_deps
        )

        # Create package
        package = SLSPackage(
            config=self._config,
            pixi_env=pixi_env,
            manifest=manifest
        )

        # Build package structure
        package.build(output_dir, source_dir)

        return package

    def to_tarball(self, output_dir: Path, source_dir: Optional[Path] = None) -> Path:
        """Build and package as SLS tarball"""
        package = self.to_package(output_dir, source_dir)
        return package.create_tarball()