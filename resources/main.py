"""
freeMarkable - Main Application Entry Point

A complete Python implementation of the freeMarkable installer with GUI and CLI interfaces.
Provides two-stage installation of XOVI framework, AppLoad launcher, and KOReader.
"""

import sys
import argparse
import logging
import traceback
import platform
from pathlib import Path
from typing import Optional, List

# macOS compatibility check - must be done before any GUI imports
def check_macos_compatibility():
    """Check macOS version compatibility and warn if unsupported."""
    if platform.system() == "Darwin":  # macOS
        try:
            # Get macOS version
            macos_version = platform.mac_ver()[0]
            if macos_version:
                # Parse version (e.g., "10.16.0" or "11.0.0")
                version_parts = macos_version.split('.')
                major = int(version_parts[0])
                minor = int(version_parts[1]) if len(version_parts) > 1 else 0
                
                # Check if version is less than macOS 13 (which maps to version 22.x in kernel)
                # macOS 10.16 = Big Sur, 11.x = Big Sur, 12.x = Monterey, 13.x+ = Ventura+
                is_unsupported = (major == 10 and minor <= 16) or (major == 11) or (major == 12)
                
                if is_unsupported:
                    # Use simple tkinter messagebox for warning (doesn't require CustomTkinter)
                    try:
                        import tkinter as tk
                        from tkinter import messagebox
                        
                        # Create hidden root window
                        root = tk.Tk()
                        root.withdraw()
                        
                        # Show warning
                        result = messagebox.askquestion(
                            "macOS Compatibility Warning",
                            f"You are running macOS {macos_version}.\n\n"
                            "This version may not be fully compatible with the latest GUI framework.\n"
                            "You may experience visual glitches or crashes.\n\n"
                            "Would you like to continue anyway?\n\n"
                            "(Click 'No' to exit)",
                            icon='warning'
                        )
                        
                        root.destroy()
                        
                        if result != 'yes':
                            print("Exiting due to macOS compatibility concerns.")
                            sys.exit(0)
                        else:
                            print(f"Warning: Running on potentially unsupported macOS {macos_version}")
                            
                    except ImportError:
                        # If tkinter isn't available, just print warning and continue
                        print(f"WARNING: macOS {macos_version} may not be fully compatible")
                        print("You may experience GUI issues. Consider upgrading to macOS 13+")
                        
        except Exception:
            # If version detection fails, just continue silently
            pass

# Perform compatibility check before other imports
check_macos_compatibility()

# Python on macOS often has no CA bundle; use certifi's when it is installed.
# (Certificate verification stays on: downloads are installed on the tablet as root.)
try:
    import ssl
    import certifi
    ssl._create_default_https_context = lambda *a, **kw: ssl.create_default_context(
        cafile=certifi.where())
except ImportError:
    pass

# Import core modules
from remarkable_xovi_installer.config.settings import (
    init_config, get_config, AppConfig
)
from remarkable_xovi_installer.models.device import DeviceType
from remarkable_xovi_installer.models.device import Device
from remarkable_xovi_installer.models.installation_state import InstallationState, InstallationStage
from remarkable_xovi_installer.utils.logger import setup_logging, get_logger
from remarkable_xovi_installer.utils.validators import get_validator
from remarkable_xovi_installer.services.network_service import init_network_service, get_network_service
from remarkable_xovi_installer.services.file_service import init_file_service, get_file_service
from remarkable_xovi_installer.services.backup_service import init_backup_service, get_backup_service
from remarkable_xovi_installer.services.codexctl_service import init_codexctl_service, get_codexctl_service
from remarkable_xovi_installer.services.installation_service import (
    init_installation_service, get_installation_service, InstallationType
)


class XOVIInstallerApp:
    """Main application class for freeMarkable."""
    
    def __init__(self):
        self.config: Optional[AppConfig] = None
        self.device: Optional[Device] = None
        self.logger = None
        self.gui_mode = False
        
    def initialize(self, config_file: Optional[str] = None) -> None:
        """Initialize the application with configuration and services."""
        try:
            # Initialize configuration
            self.config = init_config(config_file)
            
            # Setup logging
            log_file = self.config.get_config_dir() / 'installer.log'
            self.logger = setup_logging(
                colored=self.config.ui.colored_output,
                log_file=log_file,
                level=self.config.log_level
            )
            
            self.logger.info(f"Starting {self.config.app_name} v{self.config.version}")
            
            # Initialize device model
            self.device = Device(
                ip_address=self.config.device.ip_address,
                ssh_password=self.config.device.ssh_password,
                device_type=self.config.device.device_type
            )
            
            # Initialize services
            init_network_service(
                connection_timeout=self.config.network.connection_timeout,
                max_retries=self.config.network.max_connection_attempts,
                retry_delay=self.config.network.retry_delay
            )
            
            init_file_service(
                downloads_dir=self.config.get_downloads_directory(),
                chunk_size=self.config.downloads.chunk_size,
                timeout=self.config.downloads.download_timeout,
                max_retries=self.config.downloads.max_retries
            )
            
            init_backup_service(get_network_service(), get_file_service())
            
            init_installation_service(
                self.config,
                get_network_service(),
                get_file_service(),
                self.device
            )
            
            # Initialize CodexCtl service
            init_codexctl_service(
                binary_dir=self.config.get_config_dir() / "codexctl",
                timeout=300  # 5 minute timeout for firmware operations
            )
            
            self.logger.info("Application initialization completed")
            
        except Exception as e:
            print(f"Failed to initialize application: {e}")
            if self.logger:
                self.logger.error(f"Initialization failed: {e}")
                self.logger.debug(traceback.format_exc())
            sys.exit(1)
    
    def check_dependencies(self) -> bool:
        """Check if required dependencies are available."""
        try:
            validator = get_validator()
            
            # Check SSH requirements (paramiko handles this, but check if available)
            try:
                import paramiko
                self.logger.debug("paramiko available for SSH operations")
            except ImportError:
                self.logger.error("paramiko not available - SSH operations will fail")
                return False
            
            # Check GUI dependencies
            try:
                import customtkinter
                self.logger.debug("customtkinter available for GUI")
            except ImportError:
                self.logger.warning("customtkinter not available - GUI mode disabled")
            
            return True
            
        except Exception as e:
            self.logger.error(f"Dependency check failed: {e}")
            return False
    
    def update_device_config(self, ip_address: Optional[str] = None, 
                           password: Optional[str] = None,
                           device_type: Optional[str] = None) -> None:
        """Update device configuration from command line arguments."""
        if ip_address:
            self.device.ip_address = ip_address
            self.config.device.ip_address = ip_address
        
        if password:
            self.device.ssh_password = password
            self.config.device.ssh_password = password
        
        if device_type:
            try:
                dtype = DeviceType.from_short_name(device_type)
                if dtype:
                    self.device.device_type = dtype
                    self.config.device.device_type = dtype
                else:
                    self.logger.warning(f"Unknown device type: {device_type}")
            except Exception as e:
                self.logger.warn(f"Invalid device type '{device_type}': {e}")
    
    def run_cli_installation(self, installation_type: InstallationType,
                           continue_from_stage: Optional[InstallationStage] = None) -> bool:
        """Run installation in CLI mode."""
        try:
            self.logger.info(f"Starting {installation_type.value} installation")
            
            # Set up network service with device details
            network_service = get_network_service()
            if self.device.ip_address and self.device.ssh_password:
                network_service.set_connection_details(
                    hostname=self.device.ip_address,
                    password=self.device.ssh_password
                )
            
            # Set up progress callbacks for CLI output
            installation_service = get_installation_service()
            
            def progress_callback(progress):
                self.logger.info(f"[{progress.progress_percentage:.1f}%] {progress.message}")
            
            def output_callback(message):
                self.logger.info(message)
            
            installation_service.set_progress_callback(progress_callback)
            installation_service.set_output_callback(output_callback)
            
            # Start installation
            return installation_service.start_installation(
                installation_type=installation_type,
                continue_from_stage=continue_from_stage
            )
            
        except Exception as e:
            self.logger.error(f"CLI installation failed: {e}")
            self.logger.debug(traceback.format_exc())
            return False
    
    def run_cli_backup_operations(self, operation: str, backup_name: Optional[str] = None) -> bool:
        """Run backup operations in CLI mode."""
        try:
            backup_service = get_backup_service()
            
            # Set up output callback
            def output_callback(message):
                self.logger.info(message)
            
            backup_service.set_output_callback(output_callback)
            
            if operation == "create":
                self.logger.info("Creating backup...")
                backup_info = backup_service.create_backup(include_local_copy=True)
                self.logger.info(f"Backup created: {backup_info.name}")
                return True
            
            elif operation == "list":
                self.logger.info("Listing available backups...")
                backups = backup_service.list_backups()
                if backups:
                    self.logger.info("Available backups:")
                    for backup in backups:
                        size_str = f" ({backup.size_mb:.1f} MB)" if backup.size_mb else ""
                        self.logger.info(f"  • {backup.name}{size_str}")
                else:
                    self.logger.info("No backups found on device")
                return True
            
            elif operation == "restore" and backup_name:
                self.logger.info(f"Restoring from backup: {backup_name}")
                return backup_service.restore_from_backup(backup_name)
            
            elif operation == "delete" and backup_name:
                self.logger.info(f"Deleting backup: {backup_name}")
                return backup_service.delete_backup(backup_name)
            
            else:
                self.logger.error(f"Invalid backup operation: {operation}")
                return False
                
        except Exception as e:
            self.logger.error(f"Backup operation failed: {e}")
            self.logger.debug(traceback.format_exc())
            return False
    
    def run_cli_custom_package_install(self, package_path: str) -> bool:
        """Install custom package in CLI mode."""
        try:
            from pathlib import Path
            import zipfile
            import tempfile
            import shutil
            
            self.logger.info(f"Installing custom package: {package_path}")
            
            # Set up network service
            if not self._setup_network_connection():
                return False
            
            # Get network service for use in this method
            network_service = get_network_service()
            
            # Validate package path
            package_path_obj = Path(package_path)
            if not package_path_obj.exists():
                self.logger.error(f"Package path does not exist: {package_path}")
                return False
            
            # Handle directory or ZIP file
            temp_extract_dir = None
            if package_path_obj.is_file() and package_path_obj.suffix.lower() == '.zip':
                # Extract ZIP to temporary directory
                temp_extract_dir = tempfile.mkdtemp()
                self.logger.info(f"Extracting ZIP to temporary directory: {temp_extract_dir}")
                with zipfile.ZipFile(package_path_obj, 'r') as zip_ref:
                    zip_ref.extractall(temp_extract_dir)
                source_dir = Path(temp_extract_dir)
            elif package_path_obj.is_dir():
                source_dir = package_path_obj
            else:
                self.logger.error(f"Package must be a ZIP file or directory: {package_path}")
                return False
            
            try:
                # Find the actual package directory (may be nested)
                # Only drill down if there's exactly one directory and no other significant files
                package_dirs = [d for d in source_dir.iterdir() if d.is_dir()]
                other_files = [f for f in source_dir.iterdir() if f.is_file() and f.suffix in ['.so', '.xovi']]
                
                if len(package_dirs) == 1 and len(other_files) == 0:
                    # Only one directory and no significant files, likely a wrapper directory
                    actual_source = package_dirs[0]
                else:
                    # Multiple directories or significant files present, use this directory
                    actual_source = source_dir
                
                self.logger.info(f"Using package directory: {actual_source}")
                
                # Validate package structure (look for appload-app directory with .so files inside)
                appload_dirs = [d for d in actual_source.iterdir() if d.name == 'appload-app' and d.is_dir()]
                
                if not appload_dirs:
                    self.logger.error("Package validation failed: No appload-app directory found")
                    return False
                
                # Check for .so files inside appload-app directory
                appload_dir = appload_dirs[0]
                so_files = list(appload_dir.glob('*.so'))
                
                if not so_files:
                    self.logger.error("Package validation failed: No .so files found in appload-app directory")
                    return False
                
                self.logger.info(f"Package validation passed: Found {len(so_files)} .so files and appload-app directory")
                
                # Upload .so files to device
                for so_file in so_files:
                    self.logger.info(f"Uploading {so_file.name}...")
                    if not network_service.upload_file(so_file, f'/home/root/{so_file.name}'):
                        self.logger.error(f"Failed to upload {so_file.name}")
                        return False
                
                # Upload and extract appload-app directory
                appload_dir = appload_dirs[0]
                app_dirs = [d for d in appload_dir.iterdir() if d.is_dir()]
                
                for app_dir in app_dirs:
                    app_name = app_dir.name
                    self.logger.info(f"Installing application: {app_name}")
                    
                    # Create temporary zip of app directory
                    temp_zip = tempfile.NamedTemporaryFile(suffix='.zip', delete=False)
                    temp_zip_path = Path(temp_zip.name)
                    temp_zip.close()
                    
                    # Create ZIP of app directory
                    shutil.make_archive(str(temp_zip_path.with_suffix('')), 'zip', app_dir.parent, app_dir.name)
                    
                    # Upload app zip to device
                    if not network_service.upload_file(temp_zip_path, f'/home/root/{app_name}.zip'):
                        self.logger.error(f"Failed to upload {app_name} app")
                        temp_zip_path.unlink()
                        return False
                    
                    # Extract app on device
                    result = network_service.execute_command(f"""
                        cd /home/root
                        mkdir -p /home/root/xovi/exthome/appload
                        cd /home/root/xovi/exthome/appload
                        rm -rf {app_name} 2>/dev/null || true
                        unzip -o /home/root/{app_name}.zip
                        rm -f /home/root/{app_name}.zip
                        echo "Application {app_name} installed successfully"
                    """)
                    
                    if not result.success:
                        self.logger.error(f"Failed to extract {app_name}: {result.stderr}")
                        temp_zip_path.unlink()
                        return False
                    
                    self.logger.info(f"Application {app_name} installed successfully")
                    temp_zip_path.unlink()
                
                # Install .so files to XOVI extensions directory
                for so_file in so_files:
                    result = network_service.execute_command(f"""
                        cd /home/root
                        cp {so_file.name} /home/root/xovi/extensions.d/
                        chmod +x /home/root/xovi/extensions.d/{so_file.name}
                        rm -f {so_file.name}
                        echo "Extension {so_file.name} installed"
                    """)
                    
                    if not result.success:
                        self.logger.error(f"Failed to install extension {so_file.name}: {result.stderr}")
                        return False
                    
                    self.logger.info(f"Extension {so_file.name} installed successfully")
                
                # Restart AppLoad to refresh application list
                self.logger.info("Restarting AppLoad to refresh application list...")
                result = network_service.execute_command("systemctl restart xochitl")
                if not result.success:
                    self.logger.warning("AppLoad restart failed, but installation completed successfully")
                else:
                    self.logger.info("AppLoad restarted successfully")
                
                self.logger.info("Custom package installation completed successfully!")
                return True
                
            finally:
                # Clean up temporary directory
                if temp_extract_dir:
                    shutil.rmtree(temp_extract_dir, ignore_errors=True)
            
        except Exception as e:
            self.logger.error(f"Custom package installation failed: {e}")
            self.logger.debug(traceback.format_exc())
            return False
    
    def _setup_network_connection(self) -> bool:
        """Setup network connection to device."""
        if not self.device.is_configured():
            self.logger.error("Device not configured properly")
            return False
        
        network_service = get_network_service()
        network_service.set_connection_details(
            hostname=self.device.ip_address,
            password=self.device.ssh_password
        )
        
        if not network_service.connect():
            self.logger.error("Failed to connect to device")
            return False
        
        self.logger.info("Connected to device successfully")
        return True
    
    def run_gui_mode(self) -> bool:
        """Run the application in GUI mode."""
        try:
            # Import GUI components
            from remarkable_xovi_installer.gui.main_window import MainWindow
            from remarkable_xovi_installer.gui.components.preflight_dialog import show_preflight_checklist
            from remarkable_xovi_installer.gui.window_utils import apply_display_scaling
            import customtkinter as ctk
            
            # Must run before the first window: on Wayland/XWayland with native
            # scaling, Tk apps otherwise come out too small.
            apply_display_scaling()
            
            self.logger.info("Starting GUI mode")
            self.gui_mode = True
            
            # Track if pre-flight completed successfully
            preflight_completed = False
            
            def on_preflight_complete():
                nonlocal preflight_completed
                preflight_completed = True
            
            # Show pre-flight checklist dialog (without parent window for better visibility)
            self.logger.info("Showing pre-flight checklist")
            show_preflight_checklist(None, on_preflight_complete)
            
            # Only proceed if pre-flight was completed
            if not preflight_completed:
                self.logger.info("Pre-flight checklist not completed - exiting")
                return False
            
            self.logger.info("Pre-flight checklist completed - launching main application")
            
            # Create and run main GUI
            app = MainWindow(
                config=self.config,
                device=self.device,
                network_service=get_network_service(),
                file_service=get_file_service(),
                backup_service=get_backup_service(),
                installation_service=get_installation_service()
            )
            
            app.run()
            return True
            
        except ImportError as e:
            self.logger.error(f"GUI dependencies not available: {e}")
            self.logger.info("Please install GUI dependencies: pip install customtkinter")
            return False
        except Exception as e:
            self.logger.error(f"GUI mode failed: {e}")
            self.logger.debug(traceback.format_exc())
            return False
    
    def cleanup(self) -> None:
        """Clean up resources and save configuration."""
        try:
            if self.config:
                self.config.save_to_file()
            
            # Clean up services
            if get_network_service():
                get_network_service().disconnect()
            
            if get_file_service():
                get_file_service().cleanup_temp_files()
            
            if self.logger:
                self.logger.info("Application shutdown completed")
                
        except Exception as e:
            if self.logger:
                self.logger.error(f"Cleanup failed: {e}")


def create_argument_parser() -> argparse.ArgumentParser:
    """Create and configure the command line argument parser."""
    parser = argparse.ArgumentParser(
        description="freeMarkable - Install XOVI framework, AppLoad launcher, and KOReader",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  %(prog)s                                    # Start GUI mode
  %(prog)s --cli --full-install               # Full installation in CLI mode
  %(prog)s --cli --launcher-only              # Launcher-only installation
  %(prog)s --cli --continue                   # Continue interrupted installation
  %(prog)s --ip 192.168.1.100 --gui          # Set IP and start GUI
  %(prog)s --backup-only                      # Create backup only
  %(prog)s --restore backup_name              # Restore from backup
  
Installation Types:
  Full Install: XOVI + AppLoad + KOReader (default)
  Launcher Only: XOVI + AppLoad framework without apps
  Stage 1: Setup, backup, XOVI installation, hashtable rebuild
  Stage 2: KOReader installation and final configuration
        """)
    
    # Connection options
    connection_group = parser.add_argument_group('Device Connection')
    connection_group.add_argument(
        '-i', '--ip', 
        help='reMarkable device IP address (default: 10.11.99.1)'
    )
    connection_group.add_argument(
        '-p', '--password',
        help='SSH password (found in Settings > Help > Copyrights and licenses)'
    )
    connection_group.add_argument(
        '--device-type',
        choices=['rM1', 'rM2', 'rMPP'],
        help='Device type (auto-detected if not specified)'
    )
    
    # Interface options
    interface_group = parser.add_argument_group('Interface Mode')
    interface_mode = interface_group.add_mutually_exclusive_group()
    interface_mode.add_argument(
        '--gui',
        action='store_true',
        help='Force GUI mode (default if no other options specified)'
    )
    interface_mode.add_argument(
        '--cli',
        action='store_true', 
        help='Force CLI mode'
    )
    
    # Installation options
    install_group = parser.add_argument_group('Installation Options')
    install_type = install_group.add_mutually_exclusive_group()
    install_type.add_argument(
        '--full-install',
        action='store_true',
        help='Full installation: XOVI + AppLoad + KOReader (default)'
    )
    install_type.add_argument(
        '--launcher-only',
        action='store_true',
        help='Install launcher framework only (XOVI + AppLoad)'
    )
    install_type.add_argument(
        '--stage1',
        action='store_true',
        help='Run Stage 1 only (setup through hashtable rebuild)'
    )
    install_type.add_argument(
        '--stage2',
        action='store_true',
        help='Run Stage 2 only (KOReader installation)'
    )
    install_type.add_argument(
        '--continue',
        action='store_true',
        help='Continue from interrupted installation'
    )
    
    # Optional features
    install_group.add_argument(
        '--enable-tripletap',
        action='store_true',
        help='Enable xovi-tripletap power button handler (triple-press to launch XOVI)'
    )
    install_group.add_argument(
        '--enable-autostart',
        action='store_true',
        help='Start XOVI automatically after every reboot (not recommended by the XOVI developers)'
    )
    
    # Custom package installation
    install_group.add_argument(
        '--install-package',
        metavar='PACKAGE_PATH',
        help='Install custom package from local ZIP file or directory'
    )
    
    # Backup options
    backup_group = parser.add_argument_group('Backup Operations')
    backup_type = backup_group.add_mutually_exclusive_group()
    backup_type.add_argument(
        '--backup-only',
        action='store_true',
        help='Create backup only, do not install'
    )
    backup_type.add_argument(
        '--list-backups',
        action='store_true',
        help='List available backups on device'
    )
    backup_type.add_argument(
        '--restore',
        metavar='BACKUP_NAME',
        help='Restore from specified backup'
    )
    backup_type.add_argument(
        '--delete-backup',
        metavar='BACKUP_NAME', 
        help='Delete specified backup'
    )
    
    # Configuration options
    config_group = parser.add_argument_group('Configuration')
    config_group.add_argument(
        '--config',
        metavar='CONFIG_FILE',
        help='Path to configuration file'
    )
    config_group.add_argument(
        '--force',
        action='store_true',
        help='Skip confirmation prompts'
    )
    config_group.add_argument(
        '--debug',
        action='store_true',
        help='Enable debug logging'
    )
    config_group.add_argument(
        '--no-color',
        action='store_true',
        help='Disable colored output'
    )
    
    return parser


def main() -> int:
    """Main application entry point."""
    app = XOVIInstallerApp()
    exit_code = 0
    
    try:
        # Parse command line arguments
        parser = create_argument_parser()
        args = parser.parse_args()
        
        # Initialize application
        app.initialize(args.config)
        
        # Update configuration from command line arguments
        if args.debug:
            app.config.debug_mode = True
            app.config.log_level = app.config.log_level.__class__.DEBUG
        
        if args.no_color:
            app.config.ui.colored_output = False
        
        if args.force:
            app.config.installation.skip_confirmation = True
        
        if args.enable_tripletap:
            app.config.installation.enable_tripletap = True
        
        app.config.installation.enable_autostart = bool(args.enable_autostart)
        
        # Update device configuration
        app.update_device_config(args.ip, args.password, args.device_type)
        
        # Check dependencies
        if not app.check_dependencies():
            app.logger.error("Required dependencies not available")
            return 1
        
        # Determine operation mode
        if args.backup_only:
            success = app.run_cli_backup_operations("create")
            exit_code = 0 if success else 1
            
        elif args.list_backups:
            success = app.run_cli_backup_operations("list")
            exit_code = 0 if success else 1
            
        elif args.restore:
            success = app.run_cli_backup_operations("restore", args.restore)
            exit_code = 0 if success else 1
            
        elif args.delete_backup:
            success = app.run_cli_backup_operations("delete", args.delete_backup)
            exit_code = 0 if success else 1
            
        elif args.install_package:
            success = app.run_cli_custom_package_install(args.install_package)
            exit_code = 0 if success else 1
            
        elif args.cli or any([args.full_install, args.launcher_only, args.stage1, args.stage2, getattr(args, 'continue', False)]):
            # Determine installation type
            if args.launcher_only:
                install_type = InstallationType.LAUNCHER_ONLY
            elif args.stage1:
                install_type = InstallationType.STAGE_1_ONLY
            elif args.stage2:
                install_type = InstallationType.STAGE_2_ONLY
            else:
                install_type = InstallationType.FULL
            
            # Determine continue stage
            continue_stage = None
            if getattr(args, 'continue', False):
                # Load existing state to determine stage
                state = InstallationState.load_from_file(app.config.get_stage_file_path())
                if state:
                    continue_stage = state.current_stage
                    app.logger.info(f"Continuing from {continue_stage.value}")
                else:
                    app.logger.warning("No saved installation state found, starting from beginning")
            
            success = app.run_cli_installation(install_type, continue_stage)
            exit_code = 0 if success else 1
            
        elif args.gui or not any([args.cli, args.backup_only, args.list_backups, args.restore, args.delete_backup]):
            # Default to GUI mode
            success = app.run_gui_mode()
            exit_code = 0 if success else 1
            
        else:
            parser.print_help()
            exit_code = 1
    
    except KeyboardInterrupt:
        if app.logger:
            app.logger.info("Installation interrupted by user")
        else:
            print("\nInstallation interrupted by user")
        exit_code = 130
        
    except Exception as e:
        if app.logger:
            app.logger.error(f"Unexpected error: {e}")
            app.logger.debug(traceback.format_exc())
        else:
            print(f"Unexpected error: {e}")
        exit_code = 1
        
    finally:
        app.cleanup()
    
    return exit_code


if __name__ == "__main__":
    sys.exit(main())