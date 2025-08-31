"""Simplified LaunchAgent/LaunchDaemon management for SLS services"""

import os
import subprocess
import plistlib
from pathlib import Path
from typing import Dict, List, Optional, Any, Literal
from dataclasses import dataclass, field
from enum import Enum


class LaunchdDomain(Enum):
    """Launchd service domains"""
    USER = ("user", "~/Library/LaunchAgents", f"gui/{os.getuid()}")
    SYSTEM = ("system", "/Library/LaunchDaemons", "system")
    
    def __init__(self, domain_name: str, plist_dir: str, target: str):
        self.domain_name = domain_name
        self.plist_dir = plist_dir
        self.target = target


@dataclass 
class LaunchdServiceBuilder:
    """Builder for launchd service configuration"""
    
    label: str
    program: str
    arguments: List[str] = field(default_factory=list)
    working_directory: Optional[str] = None
    environment_variables: Dict[str, str] = field(default_factory=dict)
    
    # Process management
    keep_alive: bool = False
    run_at_load: bool = False
    
    # I/O
    stdout_path: Optional[str] = None
    stderr_path: Optional[str] = None
    
    # Scheduling
    start_interval: Optional[int] = None
    start_calendar_interval: Optional[Dict[str, int]] = None
    
    def with_args(self, *args: str) -> 'LaunchdServiceBuilder':
        """Add command line arguments"""
        self.arguments.extend(args)
        return self
    
    def env(self, key: str, value: str) -> 'LaunchdServiceBuilder':
        """Set environment variable"""
        self.environment_variables[key] = value
        return self
    
    def auto_start(self, enabled: bool = True) -> 'LaunchdServiceBuilder':
        """Configure automatic startup"""
        self.run_at_load = enabled
        return self
    
    def restart_on_failure(self, enabled: bool = True) -> 'LaunchdServiceBuilder':
        """Configure automatic restart"""
        self.keep_alive = enabled
        return self
    
    def logs(self, stdout: str = None, stderr: str = None) -> 'LaunchdServiceBuilder':
        """Configure log paths"""
        if stdout:
            self.stdout_path = stdout
        if stderr:
            self.stderr_path = stderr
        return self
    
    def every(self, seconds: int) -> 'LaunchdServiceBuilder':
        """Schedule periodic execution"""
        self.start_interval = seconds
        return self
    
    def daily_at(self, hour: int, minute: int = 0) -> 'LaunchdServiceBuilder':
        """Schedule daily execution"""
        self.start_calendar_interval = {"Hour": hour, "Minute": minute}
        return self
    
    def build(self) -> Dict[str, Any]:
        """Build plist configuration"""
        config = {
            "Label": self.label,
            "ProgramArguments": [self.program] + self.arguments
        }
        
        if self.working_directory:
            config["WorkingDirectory"] = self.working_directory
        
        if self.environment_variables:
            config["EnvironmentVariables"] = self.environment_variables
        
        if self.keep_alive:
            config["KeepAlive"] = True
        
        if self.run_at_load:
            config["RunAtLoad"] = True
        
        if self.stdout_path:
            config["StandardOutPath"] = self.stdout_path
        
        if self.stderr_path:
            config["StandardErrorPath"] = self.stderr_path
        
        if self.start_interval:
            config["StartInterval"] = self.start_interval
        
        if self.start_calendar_interval:
            config["StartCalendarInterval"] = self.start_calendar_interval
        
        return config


class LaunchdService:
    """Manage individual launchd service"""
    
    def __init__(self, label: str, config: Dict[str, Any], domain: LaunchdDomain = LaunchdDomain.USER):
        self.label = label
        self.config = config
        self.domain = domain
        self._plist_path = self._get_plist_path()
    
    def _get_plist_path(self) -> Path:
        """Get plist file path"""
        if self.domain == LaunchdDomain.USER:
            base_dir = Path.home() / "Library" / "LaunchAgents"
        else:
            base_dir = Path(self.domain.plist_dir)
        
        base_dir.mkdir(parents=True, exist_ok=True)
        return base_dir / f"{self.label}.plist"
    
    def _run_launchctl(self, *args: str) -> subprocess.CompletedProcess:
        """Execute launchctl command"""
        cmd = ["launchctl"] + list(args)
        
        result = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            check=False
        )
        
        return result
    
    def install(self) -> bool:
        """Install service"""
        try:
            # Write plist file
            with open(self._plist_path, 'wb') as f:
                plistlib.dump(self.config, f)
            
            # Load service
            result = self._run_launchctl("bootstrap", self.domain.target, str(self._plist_path))
            
            # Check for already loaded (not an error)
            if result.returncode != 0 and "already bootstrapped" not in result.stderr:
                print(f"Failed to load service: {result.stderr}")
                return False
            
            return True
            
        except Exception as e:
            print(f"Failed to install service: {e}")
            return False
    
    def uninstall(self) -> bool:
        """Uninstall service"""
        try:
            # Unload service
            result = self._run_launchctl("bootout", f"{self.domain.target}/{self.label}")
            
            # Remove plist file
            if self._plist_path.exists():
                self._plist_path.unlink()
            
            return True
            
        except Exception as e:
            print(f"Failed to uninstall service: {e}")
            return False
    
    def start(self) -> bool:
        """Start service"""
        result = self._run_launchctl("kickstart", "-k", f"{self.domain.target}/{self.label}")
        return result.returncode == 0
    
    def stop(self) -> bool:
        """Stop service"""
        result = self._run_launchctl("kill", "SIGTERM", f"{self.domain.target}/{self.label}")
        
        # Not running is not an error
        if result.returncode != 0 and "No such process" in result.stderr:
            return True
        
        return result.returncode == 0
    
    def restart(self) -> bool:
        """Restart service"""
        self.stop()
        return self.start()
    
    def status(self) -> Dict[str, Any]:
        """Get service status"""
        result = self._run_launchctl("print", f"{self.domain.target}/{self.label}")
        
        if result.returncode != 0:
            return {
                "running": False,
                "loaded": "Could not find" not in result.stderr,
                "error": result.stderr.strip() if result.stderr else None
            }
        
        # Parse output
        output = result.stdout
        status = {
            "running": "state = running" in output,
            "loaded": True,
            "pid": None,
            "exit_code": None
        }
        
        # Extract PID
        for line in output.split('\n'):
            if "pid =" in line:
                try:
                    pid_str = line.split("pid =")[1].strip()
                    if pid_str and pid_str != "0":
                        status["pid"] = int(pid_str)
                except (ValueError, IndexError):
                    pass
            elif "last exit code =" in line:
                try:
                    code_str = line.split("last exit code =")[1].strip()
                    status["exit_code"] = int(code_str)
                except (ValueError, IndexError):
                    pass
        
        return status


class LaunchdWrapper:
    """Main interface for launchd service management"""
    
    def __init__(self, domain: LaunchdDomain = LaunchdDomain.USER):
        self.domain = domain
        self._services: Dict[str, LaunchdService] = {}
    
    def create_service(self, label: str, program: str) -> LaunchdServiceBuilder:
        """Create new service builder"""
        return LaunchdServiceBuilder(label=label, program=program)
    
    def install_service(self, builder: LaunchdServiceBuilder) -> LaunchdService:
        """Build and install service"""
        config = builder.build()
        service = LaunchdService(builder.label, config, self.domain)
        
        if service.install():
            self._services[builder.label] = service
            return service
        
        raise RuntimeError(f"Failed to install service {builder.label}")
    
    def get_service(self, label: str) -> Optional[LaunchdService]:
        """Get managed service by label"""
        # Try to get from cache
        if label in self._services:
            return self._services[label]
        
        # Check if plist exists
        if self.domain == LaunchdDomain.USER:
            plist_path = Path.home() / "Library" / "LaunchAgents" / f"{label}.plist"
        else:
            plist_path = Path(self.domain.plist_dir) / f"{label}.plist"
        
        if plist_path.exists():
            # Load configuration from plist
            with open(plist_path, 'rb') as f:
                config = plistlib.load(f)
            
            service = LaunchdService(label, config, self.domain)
            self._services[label] = service
            return service
        
        return None
    
    def list_services(self) -> List[str]:
        """List all service labels in domain"""
        if self.domain == LaunchdDomain.USER:
            plist_dir = Path.home() / "Library" / "LaunchAgents"
        else:
            plist_dir = Path(self.domain.plist_dir)
        
        if not plist_dir.exists():
            return []
        
        services = []
        for plist_file in plist_dir.glob("*.plist"):
            try:
                with open(plist_file, 'rb') as f:
                    config = plistlib.load(f)
                    if 'Label' in config:
                        services.append(config['Label'])
            except Exception:
                pass
        
        return services
    
    def uninstall_service(self, label: str) -> bool:
        """Uninstall service by label"""
        service = self.get_service(label)
        if service:
            success = service.uninstall()
            if success and label in self._services:
                del self._services[label]
            return success
        return False