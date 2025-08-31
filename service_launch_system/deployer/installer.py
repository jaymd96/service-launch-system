"""Service installer for SLS packages on macOS"""

import os
import shutil
import subprocess
import tarfile
import json
import time
import plistlib
import yaml
from pathlib import Path
from typing import Dict, List, Optional, Tuple
from dataclasses import dataclass
from enum import Enum


class InstallationStatus(Enum):
    """Installation operation states"""
    PENDING = "pending"
    EXTRACTING = "extracting"
    CONFIGURING = "configuring"
    INSTALLING = "installing"
    COMPLETED = "completed"
    FAILED = "failed"
    ROLLED_BACK = "rolled_back"


@dataclass
class InstallationResult:
    """Installation operation result"""
    success: bool
    status: InstallationStatus
    message: str
    installed_files: List[Path] = None
    service_path: Optional[Path] = None
    errors: List[str] = None
    
    def __post_init__(self):
        if self.installed_files is None:
            self.installed_files = []
        if self.errors is None:
            self.errors = []


class ServiceInstaller:
    """Automated SLS package installation for macOS"""
    
    def __init__(self, install_root: Path = None):
        self.install_root = install_root or Path("/Applications")
        self.user_data_root = Path.home() / ".cre8tivemess"
        self.backup_dir = self.user_data_root / "backups"
        
        # Installation tracking
        self.installed_services = self.user_data_root / "installed.json"
        
        # Ensure directories exist
        self.user_data_root.mkdir(parents=True, exist_ok=True)
        self.backup_dir.mkdir(parents=True, exist_ok=True)
    
    def install_from_tarball(self, tarball_path: Path, service_name: Optional[str] = None) -> InstallationResult:
        """Install service from SLS tarball"""
        
        # Extract service name from tarball if not provided
        if not service_name:
            service_name = self._extract_service_name(tarball_path)
        
        if not service_name:
            return InstallationResult(
                success=False,
                status=InstallationStatus.FAILED,
                message="Could not determine service name from tarball"
            )
        
        service_path = self.install_root / f"{service_name}.app"
        result = InstallationResult(
            success=False,
            status=InstallationStatus.PENDING,
            message="Installation started",
            service_path=service_path
        )
        
        try:
            # Pre-installation checks
            validation_errors = self._validate_installation_requirements(tarball_path, service_path)
            if validation_errors:
                result.errors = validation_errors
                result.status = InstallationStatus.FAILED
                result.message = "Pre-installation validation failed"
                return result
            
            # Backup existing installation
            backup_path = None
            if service_path.exists():
                backup_path = self._create_backup(service_path)
            
            try:
                # Extract tarball
                result.status = InstallationStatus.EXTRACTING
                extracted_dir = self._extract_tarball(tarball_path)
                
                # Configure installation
                result.status = InstallationStatus.CONFIGURING
                self._configure_service(extracted_dir, service_path)
                
                # Install service
                result.status = InstallationStatus.INSTALLING
                self._install_service_files(extracted_dir, service_path)
                
                # Setup Pixi environment
                self._setup_pixi_environment(service_path, service_name)
                
                # Register installation
                self._register_installation(service_name, service_path)
                
                result.success = True
                result.status = InstallationStatus.COMPLETED
                result.message = f"Service {service_name} installed successfully"
                result.installed_files = list(service_path.rglob("*"))
                
            except Exception as e:
                # Rollback on failure
                result.status = InstallationStatus.FAILED
                result.message = f"Installation failed: {e}"
                result.errors.append(str(e))
                
                if self._rollback_installation(service_path, backup_path):
                    result.status = InstallationStatus.ROLLED_BACK
                    result.message += " (rolled back)"
                
        except Exception as e:
            result.status = InstallationStatus.FAILED
            result.message = f"Installation error: {e}"
            result.errors.append(str(e))
        
        return result
    
    def uninstall_service(self, service_name: str) -> InstallationResult:
        """Uninstall service and clean up"""
        
        service_path = self.install_root / f"{service_name}.app"
        result = InstallationResult(
            success=False,
            status=InstallationStatus.PENDING,
            message="Uninstallation started"
        )
        
        try:
            if not service_path.exists():
                result.success = True
                result.status = InstallationStatus.COMPLETED
                result.message = f"Service {service_name} not installed"
                return result
            
            # Stop service if running
            self._stop_service(service_name)
            
            # Remove service files
            shutil.rmtree(service_path)
            
            # Clean up user data
            user_service_dir = self.user_data_root / service_name
            if user_service_dir.exists():
                shutil.rmtree(user_service_dir)
            
            # Unregister installation
            self._unregister_installation(service_name)
            
            result.success = True
            result.status = InstallationStatus.COMPLETED
            result.message = f"Service {service_name} uninstalled successfully"
            
        except Exception as e:
            result.status = InstallationStatus.FAILED
            result.message = f"Uninstallation failed: {e}"
            result.errors.append(str(e))
        
        return result
    
    def _extract_service_name(self, tarball_path: Path) -> Optional[str]:
        """Extract service name from tarball filename"""
        
        # Expected format: service-name-version.sls.tgz
        name = tarball_path.stem.replace('.sls', '')
        
        # Remove version suffix
        parts = name.split('-')
        if len(parts) >= 2:
            # Assume version is last part if it looks like a version
            last_part = parts[-1]
            if '.' in last_part and any(c.isdigit() for c in last_part):
                return '-'.join(parts[:-1])
        
        return name
    
    def _validate_installation_requirements(self, tarball_path: Path, service_path: Path) -> List[str]:
        """Validate installation can proceed"""
        
        errors = []
        
        # Check tarball exists and is readable
        if not tarball_path.exists():
            errors.append(f"Tarball not found: {tarball_path}")
            return errors
        
        # Check write permissions to install directory
        if not os.access(self.install_root, os.W_OK):
            errors.append(f"No write permission to: {self.install_root}")
        
        # Check available disk space (basic check)
        try:
            tarball_size = tarball_path.stat().st_size
            available_space = shutil.disk_usage(self.install_root).free
            
            # Require 3x tarball size for extraction + installation
            if available_space < (tarball_size * 3):
                errors.append("Insufficient disk space for installation")
        except Exception:
            pass  # Skip if unable to check
        
        # Check for conflicting installations
        if service_path.exists():
            # Verify it's actually a service installation
            manifest_path = service_path / "Contents" / "Resources" / "deployment" / "manifest.yml"
            if not manifest_path.exists():
                errors.append(f"Conflicting installation at: {service_path}")
        
        return errors
    
    def _extract_tarball(self, tarball_path: Path) -> Path:
        """Extract SLS tarball to temporary location"""
        
        import tempfile
        
        extract_dir = Path(tempfile.mkdtemp(prefix="sls_install_"))
        
        with tarfile.open(tarball_path, 'r:gz') as tar:
            tar.extractall(extract_dir)
        
        # Find the extracted service directory
        extracted_dirs = [d for d in extract_dir.iterdir() if d.is_dir()]
        if len(extracted_dirs) != 1:
            raise RuntimeError("Tarball should contain exactly one directory")
        
        return extracted_dirs[0]
    
    def _configure_service(self, extracted_dir: Path, service_path: Path):
        """Configure service for macOS app bundle format"""
        
        # SLS structure -> macOS app bundle structure
        contents_dir = service_path / "Contents"
        macos_dir = contents_dir / "MacOS"
        resources_dir = contents_dir / "Resources"
        
        # Create app bundle structure
        for directory in [contents_dir, macos_dir, resources_dir]:
            directory.mkdir(parents=True, exist_ok=True)
        
        # Copy SLS content to Resources
        sls_service_dir = extracted_dir / "service"
        sls_deployment_dir = extracted_dir / "deployment"
        sls_var_dir = extracted_dir / "var"
        
        if sls_service_dir.exists():
            shutil.copytree(sls_service_dir, resources_dir / "service")
        if sls_deployment_dir.exists():
            shutil.copytree(sls_deployment_dir, resources_dir / "deployment")
        
        # Copy setup script to root
        setup_script = extracted_dir / "setup.sh"
        if setup_script.exists():
            shutil.copy2(setup_script, resources_dir / "setup.sh")
        
        # Create user-writable var directory
        user_var_dir = self.user_data_root / service_path.stem / "var"
        user_var_dir.mkdir(parents=True, exist_ok=True)
        
        # Copy initial var content to user directory
        if sls_var_dir.exists():
            for item in sls_var_dir.iterdir():
                dest = user_var_dir / item.name
                if item.is_dir():
                    shutil.copytree(item, dest, dirs_exist_ok=True)
                else:
                    shutil.copy2(item, dest)
        
        # Create symlink from Resources to user var directory
        var_symlink = resources_dir / "var"
        if not var_symlink.exists():
            var_symlink.symlink_to(user_var_dir)
    
    def _install_service_files(self, extracted_dir: Path, service_path: Path):
        """Install service files to app bundle"""
        
        # Read manifest for service configuration
        manifest_path = extracted_dir / "deployment" / "manifest.yml"
        if manifest_path.exists():
            with open(manifest_path) as f:
                manifest = yaml.safe_load(f)
            
            service_name = manifest.get('product-name', service_path.stem)
            version = manifest.get('product-version', '1.0.0')
            bundle_id = manifest.get('product-group', 'com.cre8tivemess') + '.' + service_name
        else:
            service_name = service_path.stem
            version = '1.0.0'
            bundle_id = f"com.cre8tivemess.{service_name}"
        
        # Generate Info.plist
        info_plist = {
            'CFBundleIdentifier': bundle_id,
            'CFBundleName': service_name.replace('-', ' ').title(),
            'CFBundleDisplayName': service_name.replace('-', ' ').title(),
            'CFBundleVersion': version,
            'CFBundleShortVersionString': version,
            'CFBundleExecutable': service_name,
            'CFBundlePackageType': 'APPL',
            'LSUIElement': True,  # Background service
            'NSHighResolutionCapable': True
        }
        
        with open(service_path / "Contents" / "Info.plist", 'wb') as f:
            plistlib.dump(info_plist, f)
        
        # Create main executable wrapper
        executable_content = f'''#!/bin/bash
set -euo pipefail

BUNDLE_ROOT="$(cd "$(dirname "${{BASH_SOURCE[0]}}")" && pwd)"
RESOURCES_DIR="$BUNDLE_ROOT/../Resources"
SERVICE_HOME="$RESOURCES_DIR/service"

# Execute the service launcher
exec "$SERVICE_HOME/bin/{service_name}-launcher" "$@"
'''
        
        executable_path = service_path / "Contents" / "MacOS" / service_name
        executable_path.write_text(executable_content)
        executable_path.chmod(0o755)
    
    def _setup_pixi_environment(self, service_path: Path, service_name: str):
        """Setup Pixi environment and dependencies"""
        
        # Run setup script if present
        setup_script = service_path / "Contents" / "Resources" / "setup.sh"
        if setup_script.exists():
            try:
                print(f"Running setup script for {service_name}...")
                result = subprocess.run(
                    [str(setup_script)], 
                    check=True, 
                    cwd=service_path / "Contents" / "Resources",
                    capture_output=True,
                    text=True
                )
                print(f"Setup completed successfully")
            except subprocess.CalledProcessError as e:
                raise RuntimeError(f"Setup script failed: {e.stderr}")
    
    def _create_backup(self, service_path: Path) -> Path:
        """Create backup of existing installation"""
        
        timestamp = int(time.time())
        backup_name = f"{service_path.stem}-backup-{timestamp}"
        backup_path = self.backup_dir / backup_name
        
        shutil.copytree(service_path, backup_path)
        return backup_path
    
    def _rollback_installation(self, service_path: Path, backup_path: Optional[Path]) -> bool:
        """Rollback failed installation"""
        
        try:
            # Remove failed installation
            if service_path.exists():
                shutil.rmtree(service_path)
            
            # Restore backup if available
            if backup_path and backup_path.exists():
                shutil.copytree(backup_path, service_path)
            
            return True
            
        except Exception:
            return False
    
    def _stop_service(self, service_name: str):
        """Stop running service before uninstallation"""
        
        # Try to stop via launchctl
        try:
            bundle_id = f"com.cre8tivemess.{service_name}"
            subprocess.run(['launchctl', 'stop', bundle_id], 
                         capture_output=True, check=False)
        except Exception:
            pass
    
    def _register_installation(self, service_name: str, service_path: Path):
        """Register installation in tracking database"""
        
        # Load existing registrations
        registrations = {}
        if self.installed_services.exists():
            with open(self.installed_services) as f:
                registrations = json.load(f)
        
        # Add new registration
        registrations[service_name] = {
            'path': str(service_path),
            'installed_at': time.time(),
            'version': self._get_service_version(service_path)
        }
        
        # Save updated registrations
        with open(self.installed_services, 'w') as f:
            json.dump(registrations, f, indent=2)
    
    def _unregister_installation(self, service_name: str):
        """Remove installation from tracking database"""
        
        if not self.installed_services.exists():
            return
        
        # Load and update registrations
        with open(self.installed_services) as f:
            registrations = json.load(f)
        
        registrations.pop(service_name, None)
        
        with open(self.installed_services, 'w') as f:
            json.dump(registrations, f, indent=2)
    
    def _get_service_version(self, service_path: Path) -> str:
        """Extract service version from manifest"""
        
        manifest_path = service_path / "Contents" / "Resources" / "deployment" / "manifest.yml"
        if manifest_path.exists():
            with open(manifest_path) as f:
                manifest = yaml.safe_load(f)
                return manifest.get('product-version', '1.0.0')
        return '1.0.0'
    
    def list_installed_services(self) -> Dict[str, Dict]:
        """List all installed services"""
        
        if not self.installed_services.exists():
            return {}
        
        with open(self.installed_services) as f:
            return json.load(f)
    
    def verify_installation(self, service_name: str) -> Tuple[bool, List[str]]:
        """Verify service installation integrity"""
        
        issues = []
        
        service_path = self.install_root / f"{service_name}.app"
        
        # Check app bundle exists
        if not service_path.exists():
            issues.append("Service app bundle not found")
            return False, issues
        
        # Check required files
        required_files = [
            "Contents/Info.plist",
            f"Contents/MacOS/{service_name}",
            "Contents/Resources/service/bin/init.sh",
            "Contents/Resources/deployment/manifest.yml"
        ]
        
        for req_file in required_files:
            file_path = service_path / req_file
            if not file_path.exists():
                issues.append(f"Missing required file: {req_file}")
        
        # Check executable permissions
        executable = service_path / "Contents" / "MacOS" / service_name
        if executable.exists() and not os.access(executable, os.X_OK):
            issues.append("Main executable not executable")
        
        # Check Pixi environment
        pixi_env_path = service_path / "Contents" / "Resources" / "service" / "lib" / f"{service_name}-app" / ".pixi"
        if not pixi_env_path.exists():
            issues.append("Pixi environment not found (run setup.sh)")
        
        return len(issues) == 0, issues