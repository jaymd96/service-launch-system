#!/usr/bin/env python3
"""Unified CLI for Service Launch System - package building, deployment, and management"""

import click
import sys
from pathlib import Path
from typing import Optional

# Import components
from service_launch_system.builder import SLSBuilder
from service_launch_system.deployer import ServiceInstaller, LaunchAgent
from service_launch_system.daemon import LaunchdWrapper, LaunchdDomain


@click.group()
@click.version_option(version="1.0.0")
def cli():
    """Service Launch System - Build, deploy, and manage services on macOS"""
    pass


# ============================================================================
# BUILD COMMANDS
# ============================================================================

@cli.group()
def build():
    """Build SLS service packages"""
    pass


@build.command()
@click.argument('service_name')
@click.argument('main_module')
@click.option('--version', default='1.0.0', help='Service version')
@click.option('--description', help='Service description')
@click.option('--python', default='3.11', help='Python version')
@click.option('--source', '-s', type=click.Path(exists=True, path_type=Path), default=Path.cwd(), help='Source directory')
@click.option('--output', '-o', type=click.Path(path_type=Path), default=Path.cwd() / 'build', help='Output directory')
@click.option('--conda-deps', multiple=True, help='Conda dependencies')
@click.option('--pypi-deps', multiple=True, help='PyPI dependencies')
@click.option('--include', '-i', multiple=True, help='Modules to include')
def package(service_name: str, main_module: str, version: str, description: str, 
           python: str, source: Path, output: Path, conda_deps, pypi_deps, include):
    """Build an SLS package for a service"""
    
    try:
        builder = (SLSBuilder()
                  .service_name(service_name)
                  .version(version)
                  .python_version(python)
                  .main_module(main_module))
        
        if description:
            builder.description(description)
        
        # Add dependencies
        if conda_deps:
            builder.with_conda_dependencies(*conda_deps)
        
        if pypi_deps:
            builder.with_pypi_dependencies(*pypi_deps)
        
        # Add source modules
        if include:
            for module in include:
                builder.include_module(module)
        else:
            # Default: include main module's package
            module_package = main_module.split('.')[0]
            builder.include_module(module_package)
        
        # Build package
        output.mkdir(parents=True, exist_ok=True)
        tarball_path = builder.build_for_macos().to_tarball(output, source)
        
        click.echo(f"✅ Package created: {tarball_path}")
        
    except Exception as e:
        click.echo(f"❌ Build failed: {e}", err=True)
        sys.exit(1)


@build.command()
def template():
    """Generate a template build configuration"""
    
    template_content = """# SLS Build Configuration Example

from sls_deployment_system.builder import SLSBuilder
from pathlib import Path

# Create builder
builder = (SLSBuilder()
    .service_name("my-service")
    .version("1.0.0")
    .description("My service description")
    .python_version("3.11")
    .main_module("my_service.main")
    
    # Dependencies
    .with_conda_dependencies("fastapi", "uvicorn", "sqlalchemy")
    .with_pypi_dependencies("pydantic>=2.0", "python-dateutil")
    
    # Source code
    .include_module("my_service")
    .include_file("config/settings.yaml", "config/settings.yaml")
    
    # Service configuration
    .service_args("--port", "8080")
    .health_check("--health")
    .environment_vars(
        LOG_LEVEL="INFO",
        ENV="production"
    )
    
    # Tasks
    .add_task("migrate", "python -m my_service.migrate")
    .add_task("test", "pytest tests/")
    
    # macOS specific
    .auto_start(True)
    .keep_alive(True)
)

# Build package
output_dir = Path("build")
source_dir = Path.cwd()

tarball = builder.build_for_macos().to_tarball(output_dir, source_dir)
print(f"Package created: {tarball}")
"""
    
    config_file = Path("build_config.py")
    config_file.write_text(template_content)
    click.echo(f"✅ Template created: {config_file}")


# ============================================================================
# DEPLOY COMMANDS
# ============================================================================

@cli.group()
def deploy():
    """Deploy and manage SLS packages"""
    pass


@deploy.command()
@click.argument('tarball', type=click.Path(exists=True, path_type=Path))
@click.option('--service-name', help='Override service name')
@click.option('--install-root', type=click.Path(path_type=Path), help='Installation directory')
def install(tarball: Path, service_name: Optional[str], install_root: Optional[Path]):
    """Install service from SLS tarball"""
    
    try:
        installer = ServiceInstaller(install_root) if install_root else ServiceInstaller()
        result = installer.install_from_tarball(tarball, service_name)
        
        if result.success:
            click.echo(f"✅ {result.message}")
            click.echo(f"📁 Installed at: {result.service_path}")
        else:
            click.echo(f"❌ {result.message}", err=True)
            for error in result.errors:
                click.echo(f"   - {error}", err=True)
            sys.exit(1)
            
    except Exception as e:
        click.echo(f"❌ Installation failed: {e}", err=True)
        sys.exit(1)


@deploy.command()
@click.argument('service_name')
def uninstall(service_name: str):
    """Uninstall a service"""
    
    try:
        installer = ServiceInstaller()
        result = installer.uninstall_service(service_name)
        
        if result.success:
            click.echo(f"✅ {result.message}")
        else:
            click.echo(f"❌ {result.message}", err=True)
            sys.exit(1)
            
    except Exception as e:
        click.echo(f"❌ Uninstallation failed: {e}", err=True)
        sys.exit(1)


@deploy.command()
def list():
    """List installed services"""
    
    try:
        installer = ServiceInstaller()
        services = installer.list_installed_services()
        
        if not services:
            click.echo("No services installed")
            return
        
        click.echo("Installed services:")
        for name, info in services.items():
            click.echo(f"  • {name}")
            click.echo(f"    Path: {info['path']}")
            click.echo(f"    Version: {info.get('version', 'unknown')}")
            
    except Exception as e:
        click.echo(f"❌ Failed to list services: {e}", err=True)
        sys.exit(1)


@deploy.command()
@click.argument('service_name')
def verify(service_name: str):
    """Verify service installation"""
    
    try:
        installer = ServiceInstaller()
        valid, issues = installer.verify_installation(service_name)
        
        if valid:
            click.echo(f"✅ Service {service_name} installation is valid")
        else:
            click.echo(f"❌ Service {service_name} has issues:", err=True)
            for issue in issues:
                click.echo(f"   - {issue}", err=True)
            sys.exit(1)
            
    except Exception as e:
        click.echo(f"❌ Verification failed: {e}", err=True)
        sys.exit(1)


# ============================================================================
# SERVICE COMMANDS
# ============================================================================

@cli.group()
def service():
    """Manage service lifecycle"""
    pass


@service.command()
@click.argument('service_name')
@click.option('--auto-start/--no-auto-start', default=True, help='Start automatically at login')
def enable(service_name: str, auto_start: bool):
    """Enable service as LaunchAgent"""
    
    try:
        # Get service path
        service_path = Path("/Applications") / f"{service_name}.app"
        if not service_path.exists():
            click.echo(f"❌ Service not installed: {service_name}", err=True)
            sys.exit(1)
        
        # Create LaunchAgent
        agent = LaunchAgent.from_sls_service(service_name, service_path)
        agent.config.run_at_load = auto_start
        
        if agent.install() and agent.load():
            click.echo(f"✅ Service {service_name} enabled")
            if auto_start:
                click.echo("   Will start automatically at login")
        else:
            click.echo(f"❌ Failed to enable service", err=True)
            sys.exit(1)
            
    except Exception as e:
        click.echo(f"❌ Failed to enable service: {e}", err=True)
        sys.exit(1)


@service.command()
@click.argument('service_name')
def disable(service_name: str):
    """Disable service LaunchAgent"""
    
    try:
        service_path = Path("/Applications") / f"{service_name}.app"
        agent = LaunchAgent.from_sls_service(service_name, service_path)
        
        if agent.uninstall():
            click.echo(f"✅ Service {service_name} disabled")
        else:
            click.echo(f"❌ Failed to disable service", err=True)
            sys.exit(1)
            
    except Exception as e:
        click.echo(f"❌ Failed to disable service: {e}", err=True)
        sys.exit(1)


@service.command()
@click.argument('service_name')
def start(service_name: str):
    """Start a service"""
    
    try:
        service_path = Path("/Applications") / f"{service_name}.app"
        agent = LaunchAgent.from_sls_service(service_name, service_path)
        
        if agent.start():
            click.echo(f"✅ Service {service_name} started")
        else:
            click.echo(f"❌ Failed to start service", err=True)
            sys.exit(1)
            
    except Exception as e:
        click.echo(f"❌ Failed to start service: {e}", err=True)
        sys.exit(1)


@service.command()
@click.argument('service_name')
def stop(service_name: str):
    """Stop a service"""
    
    try:
        service_path = Path("/Applications") / f"{service_name}.app"
        agent = LaunchAgent.from_sls_service(service_name, service_path)
        
        if agent.stop():
            click.echo(f"✅ Service {service_name} stopped")
        else:
            click.echo(f"❌ Failed to stop service", err=True)
            sys.exit(1)
            
    except Exception as e:
        click.echo(f"❌ Failed to stop service: {e}", err=True)
        sys.exit(1)


@service.command()
@click.argument('service_name')
def restart(service_name: str):
    """Restart a service"""
    
    try:
        service_path = Path("/Applications") / f"{service_name}.app"
        agent = LaunchAgent.from_sls_service(service_name, service_path)
        
        if agent.restart():
            click.echo(f"✅ Service {service_name} restarted")
        else:
            click.echo(f"❌ Failed to restart service", err=True)
            sys.exit(1)
            
    except Exception as e:
        click.echo(f"❌ Failed to restart service: {e}", err=True)
        sys.exit(1)


@service.command()
@click.argument('service_name')
def status(service_name: str):
    """Get service status"""
    
    try:
        service_path = Path("/Applications") / f"{service_name}.app"
        
        # Check installation
        if not service_path.exists():
            click.echo(f"Service {service_name}: Not installed")
            return
        
        # Check LaunchAgent
        agent = LaunchAgent.from_sls_service(service_name, service_path)
        state = agent.get_state()
        info = agent.get_process_info()
        
        click.echo(f"Service {service_name}:")
        click.echo(f"  State: {state.value}")
        
        if 'pid' in info:
            click.echo(f"  PID: {info['pid']}")
        
        if 'exit_code' in info and info['exit_code'] is not None:
            click.echo(f"  Last exit code: {info['exit_code']}")
        
        if 'run_count' in info:
            click.echo(f"  Run count: {info['run_count']}")
            
    except Exception as e:
        click.echo(f"❌ Failed to get status: {e}", err=True)
        sys.exit(1)


@service.command()
@click.argument('service_name')
@click.option('--lines', '-n', default=50, help='Number of lines to show')
def logs(service_name: str, lines: int):
    """View service logs"""
    
    try:
        log_dir = Path.home() / ".cre8tivemess" / service_name / "logs"
        log_file = log_dir / f"{service_name}.log"
        
        if not log_file.exists():
            click.echo(f"No logs found for {service_name}")
            return
        
        # Read last N lines
        with open(log_file) as f:
            all_lines = f.readlines()
            recent_lines = all_lines[-lines:] if len(all_lines) > lines else all_lines
            
            for line in recent_lines:
                click.echo(line.rstrip())
                
    except Exception as e:
        click.echo(f"❌ Failed to read logs: {e}", err=True)
        sys.exit(1)


# ============================================================================
# MAIN ENTRY POINT
# ============================================================================

if __name__ == '__main__':
    cli()