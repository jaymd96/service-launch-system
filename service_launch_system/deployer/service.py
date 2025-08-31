"""macOS LaunchAgent service management"""

import os
import plistlib
import subprocess
from pathlib import Path
from typing import Dict, Any, Optional, List
from dataclasses import dataclass, field
from enum import Enum


class ServiceState(Enum):
    """LaunchAgent service states"""
    UNKNOWN = "unknown"
    LOADED = "loaded"
    UNLOADED = "unloaded"
    RUNNING = "running"
    STOPPED = "stopped"
    ERROR = "error"


@dataclass
class ServiceConfiguration:
    """macOS service configuration"""
    label: str
    executable_path: Path
    working_directory: Path
    arguments: List[str] = field(default_factory=list)
    
    # Process management
    keep_alive: bool = True
    run_at_load: bool = True
    auto_restart: bool = True
    
    # Environment
    environment_variables: Dict[str, str] = field(default_factory=dict)
    umask: Optional[int] = None
    
    # Logging
    stdout_path: Optional[Path] = None
    stderr_path: Optional[Path] = None
    
    # Resource limits
    soft_resource_limits: Dict[str, int] = field(default_factory=dict)
    hard_resource_limits: Dict[str, int] = field(default_factory=dict)
    
    # Network
    sockets: Dict[str, Dict[str, Any]] = field(default_factory=dict)


class LaunchAgent:
    """macOS LaunchAgent management for SLS services"""
    
    def __init__(self, config: ServiceConfiguration):
        self.config = config
        self.launch_agents_dir = Path.home() / "Library" / "LaunchAgents"
        self.plist_path = self.launch_agents_dir / f"{config.label}.plist"
        
        # Ensure LaunchAgents directory exists
        self.launch_agents_dir.mkdir(parents=True, exist_ok=True)
    
    @classmethod
    def from_sls_service(cls, service_name: str, service_path: Path) -> 'LaunchAgent':
        """Create LaunchAgent from installed SLS service"""
        
        # Derive paths
        bundle_id = f"com.cre8tivemess.{service_name}"
        executable = service_path / "Contents" / "MacOS" / service_name
        resources_dir = service_path / "Contents" / "Resources"
        
        # Default log paths
        log_dir = Path.home() / ".cre8tivemess" / service_name / "logs"
        log_dir.mkdir(parents=True, exist_ok=True)
        
        config = ServiceConfiguration(
            label=bundle_id,
            executable_path=executable,
            working_directory=resources_dir,
            stdout_path=log_dir / f"{service_name}.log",
            stderr_path=log_dir / f"{service_name}.err"
        )
        
        return cls(config)
    
    def generate_plist(self) -> Dict[str, Any]:
        """Generate LaunchAgent plist configuration"""
        plist = {
            'Label': self.config.label,
            'ProgramArguments': [str(self.config.executable_path)] + self.config.arguments,
            'WorkingDirectory': str(self.config.working_directory),
            'KeepAlive': self.config.keep_alive,
            'RunAtLoad': self.config.run_at_load
        }
        
        # Process type - background service
        plist['ProcessType'] = 'Background'
        
        # Environment variables
        if self.config.environment_variables:
            plist['EnvironmentVariables'] = self.config.environment_variables
        
        # Logging configuration
        if self.config.stdout_path:
            plist['StandardOutPath'] = str(self.config.stdout_path)
        
        if self.config.stderr_path:
            plist['StandardErrorPath'] = str(self.config.stderr_path)
        
        # Resource limits
        if self.config.soft_resource_limits:
            plist['SoftResourceLimits'] = self.config.soft_resource_limits
        
        if self.config.hard_resource_limits:
            plist['HardResourceLimits'] = self.config.hard_resource_limits
        
        # Umask
        if self.config.umask is not None:
            plist['Umask'] = self.config.umask
        
        # Network sockets
        if self.config.sockets:
            plist['Sockets'] = self.config.sockets
        
        # Auto-restart configuration
        if self.config.auto_restart:
            plist['KeepAlive'] = {
                'SuccessfulExit': False,  # Restart on unexpected exit
                'Crashed': True           # Restart on crash
            }
        
        return plist
    
    def install(self) -> bool:
        """Install LaunchAgent plist"""
        try:
            plist_content = self.generate_plist()
            
            # Write plist file
            with open(self.plist_path, 'wb') as f:
                plistlib.dump(plist_content, f)
            
            # Set appropriate permissions
            os.chmod(self.plist_path, 0o644)
            
            return True
            
        except Exception as e:
            print(f"Failed to install LaunchAgent: {e}")
            return False
    
    def uninstall(self) -> bool:
        """Remove LaunchAgent plist"""
        try:
            if self.plist_path.exists():
                # Unload first if loaded
                self.unload()
                self.plist_path.unlink()
            return True
            
        except Exception as e:
            print(f"Failed to uninstall LaunchAgent: {e}")
            return False
    
    def load(self) -> bool:
        """Load LaunchAgent using modern launchctl"""
        try:
            # Use bootstrap command for modern macOS
            target = f"gui/{os.getuid()}"
            cmd = ['launchctl', 'bootstrap', target, str(self.plist_path)]
            result = subprocess.run(cmd, capture_output=True, text=True)
            
            # Check for already loaded error (not a failure)
            if result.returncode != 0 and "already bootstrapped" not in result.stderr:
                print(f"Failed to load: {result.stderr}")
                return False
            
            return True
            
        except Exception as e:
            print(f"Failed to load LaunchAgent: {e}")
            return False
    
    def unload(self) -> bool:
        """Unload LaunchAgent using modern launchctl"""
        try:
            # Use bootout command for modern macOS
            target = f"gui/{os.getuid()}/{self.config.label}"
            cmd = ['launchctl', 'bootout', target]
            result = subprocess.run(cmd, capture_output=True, text=True)
            
            # Check for not loaded error (not a failure)
            if result.returncode != 0 and "No such process" not in result.stderr:
                print(f"Failed to unload: {result.stderr}")
                return False
            
            return True
            
        except Exception as e:
            print(f"Failed to unload LaunchAgent: {e}")
            return False
    
    def start(self) -> bool:
        """Start service via launchctl"""
        try:
            # Use kickstart for modern macOS
            target = f"gui/{os.getuid()}/{self.config.label}"
            cmd = ['launchctl', 'kickstart', '-k', target]
            result = subprocess.run(cmd, capture_output=True, text=True)
            return result.returncode == 0
            
        except Exception as e:
            print(f"Failed to start service: {e}")
            return False
    
    def stop(self) -> bool:
        """Stop service via launchctl"""
        try:
            # Use kill command for modern macOS
            target = f"gui/{os.getuid()}/{self.config.label}"
            cmd = ['launchctl', 'kill', 'SIGTERM', target]
            result = subprocess.run(cmd, capture_output=True, text=True)
            
            # Check for not running error (not a failure)
            if result.returncode != 0 and "No such process" not in result.stderr:
                return False
            
            return True
            
        except Exception as e:
            print(f"Failed to stop service: {e}")
            return False
    
    def restart(self) -> bool:
        """Restart service"""
        return self.stop() and self.start()
    
    def get_state(self) -> ServiceState:
        """Get current service state"""
        try:
            # Use print command for modern macOS
            target = f"gui/{os.getuid()}/{self.config.label}"
            cmd = ['launchctl', 'print', target]
            result = subprocess.run(cmd, capture_output=True, text=True)
            
            if result.returncode != 0:
                # Check if service is loaded
                if "Could not find" in result.stderr:
                    return ServiceState.UNLOADED
                return ServiceState.ERROR
            
            # Parse output to determine if running
            output = result.stdout
            if "state = running" in output:
                return ServiceState.RUNNING
            elif "state = " in output:
                return ServiceState.STOPPED
            else:
                return ServiceState.LOADED
            
        except Exception:
            return ServiceState.ERROR
    
    def get_process_info(self) -> Dict[str, Any]:
        """Get detailed process information"""
        try:
            target = f"gui/{os.getuid()}/{self.config.label}"
            cmd = ['launchctl', 'print', target]
            result = subprocess.run(cmd, capture_output=True, text=True)
            
            if result.returncode != 0:
                return {'state': ServiceState.UNLOADED.value}
            
            # Parse launchctl output
            info = {'state': self.get_state().value}
            
            for line in result.stdout.split('\n'):
                if 'pid =' in line:
                    try:
                        pid_str = line.split('pid =')[1].strip()
                        if pid_str and pid_str != '0':
                            info['pid'] = int(pid_str)
                    except (ValueError, IndexError):
                        pass
                elif 'last exit code =' in line:
                    try:
                        code_str = line.split('last exit code =')[1].strip()
                        info['exit_code'] = int(code_str)
                    except (ValueError, IndexError):
                        pass
                elif 'run count =' in line:
                    try:
                        count_str = line.split('run count =')[1].strip()
                        info['run_count'] = int(count_str)
                    except (ValueError, IndexError):
                        pass
            
            return info
            
        except Exception as e:
            return {'state': ServiceState.ERROR.value, 'error': str(e)}
    
    def enable_auto_start(self) -> bool:
        """Enable automatic startup at login"""
        try:
            # Update plist with RunAtLoad
            self.config.run_at_load = True
            
            # Reinstall with updated configuration
            if self.plist_path.exists():
                self.unload()
            
            self.install()
            return self.load()
            
        except Exception:
            return False
    
    def disable_auto_start(self) -> bool:
        """Disable automatic startup at login"""
        try:
            # Update plist without RunAtLoad
            self.config.run_at_load = False
            
            # Reinstall with updated configuration
            if self.plist_path.exists():
                self.unload()
            
            self.install()
            return self.load()
            
        except Exception:
            return False