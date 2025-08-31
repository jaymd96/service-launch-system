# Service Launch System (SLS)

A comprehensive system for building, deploying, and managing services on macOS with integrated Pixi environments and LaunchAgent support.

## Features

- **Package Builder**: Create self-contained SLS packages with Pixi environments
- **Deployment Manager**: Install and manage services as macOS app bundles
- **Service Management**: LaunchAgent integration for automatic startup and process monitoring
- **Unified CLI**: Simple commands for the entire service lifecycle

## Installation

### Prerequisites

1. **macOS** (required for deployment)
2. **Python 3.11+**
3. **Pixi** package manager:
   ```bash
   curl -fsSL https://pixi.sh/install.sh | bash
   ```

### Install Service Launch System

```bash
# Clone or copy the Service Launch System directory
cd service-launch-system

# Install dependencies
pip install click pyyaml toml

# Make CLI executable
chmod +x sls.py
```

## Quick Start

### 1. Build a Service Package

```bash
# Simple build
./sls.py build package my-service my_service.main \
    --include my_service \
    --conda-deps fastapi uvicorn \
    --pypi-deps "pydantic>=2.0"

# Advanced build with configuration
./sls.py build package my-service my_service.main \
    --version 1.0.0 \
    --description "My awesome service" \
    --python 3.11 \
    --source ./src \
    --output ./build \
    --conda-deps fastapi uvicorn sqlalchemy \
    --pypi-deps "pydantic>=2.0" python-dateutil \
    --include my_service --include config
```

### 2. Deploy the Package

```bash
# Install service
./sls.py deploy install build/my-service-1.0.0.sls.tgz

# Verify installation
./sls.py deploy verify my-service

# List installed services
./sls.py deploy list
```

### 3. Manage the Service

```bash
# Enable as LaunchAgent (auto-start at login)
./sls.py service enable my-service

# Start/stop/restart
./sls.py service start my-service
./sls.py service stop my-service
./sls.py service restart my-service

# Check status
./sls.py service status my-service

# View logs
./sls.py service logs my-service
```

### 4. Uninstall

```bash
# Disable LaunchAgent
./sls.py service disable my-service

# Uninstall service
./sls.py deploy uninstall my-service
```

## Programmatic Usage

### Building Packages

```python
from builder import SLSBuilder
from pathlib import Path

builder = (SLSBuilder()
    .service_name("my-service")
    .version("1.0.0")
    .description("My service description")
    .python_version("3.11")
    .main_module("my_service.main")
    
    # Dependencies
    .with_conda_dependencies("fastapi", "uvicorn")
    .with_pypi_dependencies("pydantic>=2.0")
    
    # Source code
    .include_module("my_service")
    
    # Service configuration
    .service_args("--port", "8080")
    .health_check("--health")
    
    # macOS specific
    .auto_start(True)
    .keep_alive(True)
)

# Build package
tarball = builder.build_for_macos().to_tarball(Path("build"))
print(f"Package created: {tarball}")
```

### Deploying Services

```python
from deployer import ServiceInstaller
from pathlib import Path

installer = ServiceInstaller()

# Install from tarball
result = installer.install_from_tarball(Path("my-service-1.0.0.sls.tgz"))
if result.success:
    print(f"Installed at: {result.service_path}")

# List installed services
services = installer.list_installed_services()
for name, info in services.items():
    print(f"{name}: {info['version']}")
```

### Managing LaunchAgents

```python
from deployer import LaunchAgent
from pathlib import Path

# Create LaunchAgent from installed service
service_path = Path("/Applications/my-service.app")
agent = LaunchAgent.from_sls_service("my-service", service_path)

# Install and start
agent.install()
agent.load()
agent.start()

# Check status
state = agent.get_state()
print(f"Service state: {state.value}")
```

## Directory Structure

### SLS Package Structure
```
my-service-1.0.0/
├── deployment/
│   └── manifest.yml           # Service metadata
├── service/
│   ├── bin/
│   │   ├── init.sh           # Service control script
│   │   └── my-service-launcher # Main launcher
│   ├── lib/
│   │   └── my-service-app/   # Pixi project
│   │       ├── pixi.toml     # Pixi configuration
│   │       ├── pyproject.toml
│   │       └── [source code]
│   └── monitoring/
│       └── bin/
│           └── check.sh      # Health check script
├── var/                       # Runtime data
│   ├── conf/
│   ├── data/
│   ├── log/
│   └── run/
└── setup.sh                   # Post-install setup
```

### Installed Service Structure
```
/Applications/my-service.app/
├── Contents/
│   ├── Info.plist            # macOS app metadata
│   ├── MacOS/
│   │   └── my-service        # Executable wrapper
│   └── Resources/
│       ├── service/          # Service files
│       ├── deployment/       # Deployment config
│       └── var -> ~/.cre8tivemess/my-service/var/
```

## Advanced Features

### Custom Build Configuration

Create a `build_config.py` file:

```python
from builder import SLSBuilder

builder = (SLSBuilder()
    .service_name("advanced-service")
    .version("2.0.0")
    
    # Multiple features
    .add_feature("gpu", 
        conda_deps=["pytorch", "cuda-toolkit"],
        system_reqs={"cuda": "11.0"})
    
    # Custom tasks
    .add_task("migrate", "alembic upgrade head")
    .add_task("test", "pytest tests/")
    
    # Environment variables
    .environment_vars(
        DATABASE_URL="postgresql://localhost/mydb",
        REDIS_URL="redis://localhost:6379"
    )
)
```

### Service Dependencies

```python
builder.product_dependency(
    group="com.cre8tivemess",
    name="database-service",
    version="1.0.0"
)
```

## Troubleshooting

### Common Issues

1. **Pixi not found**
   ```bash
   curl -fsSL https://pixi.sh/install.sh | bash
   ```

2. **Permission denied**
   ```bash
   # Ensure executable permissions
   chmod +x service/bin/*
   chmod +x setup.sh
   ```

3. **Service won't start**
   ```bash
   # Check logs
   ./sls.py service logs my-service
   
   # Verify installation
   ./sls.py deploy verify my-service
   ```

4. **LaunchAgent issues**
   ```bash
   # Check launchctl status
   launchctl print gui/$(id -u)/com.cre8tivemess.my-service
   
   # Reload agent
   ./sls.py service disable my-service
   ./sls.py service enable my-service
   ```

## License

Private - Internal Use Only