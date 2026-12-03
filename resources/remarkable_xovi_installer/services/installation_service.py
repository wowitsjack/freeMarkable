"""
Installation orchestration service for freeMarkable.

This module provides the main installation coordination logic, managing the
two-stage installation process, download management, device communication,
and progress tracking for the complete XOVI + AppLoad + KOReader installation.
"""

import os
import time
import logging
import tempfile
import urllib.request
from pathlib import Path
from typing import Optional, Callable, Dict, Any, List
from enum import Enum
from dataclasses import dataclass

from .network_service import NetworkService
from .file_service import FileService
from .backup_service import BackupService
from ..models.device import Device
from ..models.installation_state import InstallationState, InstallationStage, StageStatus
from ..config.settings import AppConfig
from ..utils.url_loader import get_url_loader


DEVICE_SCRIPTS_DIR = Path(__file__).resolve().parent.parent / "device_scripts"
XOVI_DIR = "/home/root/xovi"
REMOTE_STAGING = "/home/root/.fm-staging"

# device_scripts file -> installed path on the tablet. XOVI itself (start,
# stock, rebuild_hashtable, xovi.so) comes from the upstream bundle.
FM_FILES = {
    "pre-start-freemarkable.sh": f"{XOVI_DIR}/scripts/pre-start/freemarkable.sh",
    "fallback.sh": f"{XOVI_DIR}/freemarkable/fallback.sh",
    "persist-unit.sh": f"{XOVI_DIR}/freemarkable/persist-unit.sh",
    "autostart.sh": f"{XOVI_DIR}/freemarkable/autostart.sh",
    "xovi-autostart.service": f"{XOVI_DIR}/freemarkable/xovi-autostart.service",
}


class InstallationType(Enum):
    """Types of installation supported."""
    FULL = "full"  # XOVI + AppLoader + KOReader
    LAUNCHER_ONLY = "launcher_only"  # XOVI + AppLoader only
    STAGE_1_ONLY = "stage_1_only"  # Stage 1 setup only
    STAGE_2_ONLY = "stage_2_only"  # Stage 2 KOReader only


@dataclass
class InstallationProgress:
    """Progress information for installation operations."""
    stage: InstallationStage
    progress_percentage: float
    message: str
    current_step: str
    error_message: Optional[str] = None


class InstallationService:
    """
    Main installation orchestration service.
    
    Coordinates the complete installation process including downloads,
    device communication, backup creation, and two-stage installation.
    """
    
    def __init__(self, config: AppConfig, network_service: NetworkService, 
                 file_service: FileService, device: Device):
        """
        Initialize installation service.
        
        Args:
            config: Application configuration
            network_service: Network service for SSH operations
            file_service: File service for downloads
            device: Target device instance
        """
        self.config = config
        self.network_service = network_service
        self.file_service = file_service
        self.device = device
        
        # State management
        self.installation_state: Optional[InstallationState] = None
        self.current_operation: Optional[str] = None
        self.activation_result: Dict[str, Optional[bool]] = {}
        
        # Progress callbacks
        self.progress_callback: Optional[Callable[[InstallationProgress], None]] = None
        self.output_callback: Optional[Callable[[str], None]] = None
        
        self._logger = logging.getLogger(__name__)
        
        # Download URLs from config - will be updated based on device architecture
        self.download_urls = {}
        self._update_urls_for_device()
    
    def set_progress_callback(self, callback: Callable[[InstallationProgress], None]) -> None:
        """Set progress callback for installation updates."""
        self.progress_callback = callback
    
    def set_output_callback(self, callback: Callable[[str], None]) -> None:
        """Set output callback for installation messages."""
        self.output_callback = callback
    
    def _update_urls_for_device(self) -> None:
        """Update download URLs based on device architecture."""
        device_type = self.device.device_type if hasattr(self.device, 'device_type') else None
        
        # Get architecture-specific URLs
        self.download_urls = {
            'xovi_extensions': self.config.downloads.get_url_for_architecture('xovi_extensions', device_type),
            'appload': self.config.downloads.get_url_for_architecture('appload', device_type),
            'koreader': self.config.downloads.get_url_for_architecture('koreader', device_type),
            'xovi_tripletap': self.config.downloads.xovi_tripletap_url,  # This doesn't have arch variants
        }
        
        # Get architecture-specific filenames
        self.download_filenames = {
            'xovi_extensions': self.config.downloads.get_filename_for_architecture('xovi_extensions', device_type),
            'appload': self.config.downloads.get_filename_for_architecture('appload', device_type),
            'koreader': self.config.downloads.get_filename_for_architecture('koreader', device_type)
        }
        
        self._log_output(f"Updated URLs for device architecture: {device_type.architecture if device_type and hasattr(device_type, 'architecture') else 'default'}")
    
    def _get_appload_extension_url(self) -> str:
        """Get appload extension URL from weblist with fallback."""
        try:
            url_loader = get_url_loader()
            additional_urls = url_loader.get_additional_urls()
            return additional_urls.get("appload_extension", "https://github.com/asivery/rm-xovi-extensions/releases/latest/download/appload.so")
        except Exception:
            # Fallback to hardcoded URL if weblist loading fails
            return "https://github.com/asivery/rm-xovi-extensions/releases/latest/download/appload.so"
    
    def _log_output(self, message: str) -> None:
        """Log output message."""
        self._logger.info(message)
        if self.output_callback:
            self.output_callback(message)
    
    def _update_progress(self, stage: InstallationStage, progress: float, 
                        message: str, current_step: str = "") -> None:
        """Update installation progress."""
        if self.progress_callback:
            progress_info = InstallationProgress(
                stage=stage,
                progress_percentage=progress,
                message=message,
                current_step=current_step
            )
            self.progress_callback(progress_info)
    
    def start_installation(self, installation_type: InstallationType,
                          continue_from_stage: Optional[InstallationStage] = None) -> bool:
        """Run an installation; refuses to run while another freeMarkable install is running.

        Two installs at once (say the GUI and the command line) restart the
        tablet's UI so often that it hits xochitl's start limit and reboots.
        """
        lock = self._acquire_install_lock()
        if lock is None:
            self._log_output("Another freeMarkable installation is already running on this computer. "
                             "Wait for it to finish (or close it), then try again.")
            return False
        try:
            return self._run_installation(installation_type, continue_from_stage)
        finally:
            lock.close()

    def _acquire_install_lock(self):
        """Take an exclusive lock file; returns the open file, or None if it is held."""
        import fcntl
        lock_path = self.config.get_config_dir() / "install.lock"
        lock_path.parent.mkdir(parents=True, exist_ok=True)
        handle = open(lock_path, "w")
        try:
            fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            handle.close()
            return None
        handle.write(str(os.getpid()))
        handle.flush()
        return handle

    def _run_installation(self, installation_type: InstallationType,
                          continue_from_stage: Optional[InstallationStage] = None) -> bool:
        """
        Start the installation process.
        
        Args:
            installation_type: Type of installation to perform
            continue_from_stage: Stage to continue from (for resuming)
            
        Returns:
            True if installation successful, False otherwise
        """
        try:
            self._log_output(f"Starting {installation_type.value} installation")
            
            # Initialize or load installation state
            if continue_from_stage:
                self.installation_state = InstallationState.load_from_file(
                    self.config.get_stage_file_path()
                )
                if not self.installation_state:
                    self._log_output("No saved state found, starting from beginning")
                    self.installation_state = InstallationState()
            else:
                self.installation_state = InstallationState()
            
            # Set up network service
            if not self._setup_network_connection():
                return False
            
            # Determine stages to run
            stages_to_run = self._determine_stages(installation_type, continue_from_stage)
            
            # Execute installation stages
            for stage in stages_to_run:
                if not self._execute_stage(stage):
                    self._log_output(f"Installation failed at {stage.value}")
                    return False
                
                # Save state after each stage
                self.installation_state.save_to_file(self.config.get_stage_file_path())
            
            # Mark installation complete
            self.installation_state.current_stage = InstallationStage.COMPLETED
            self.installation_state.save_to_file(self.config.get_stage_file_path())
            
            self._log_output("Installation completed successfully!")
            self._update_progress(InstallationStage.COMPLETED, 100, "Installation complete")
            
            return True
            
        except Exception as e:
            self._log_output(f"Installation failed: {e}")
            self._logger.error(f"Installation failed: {e}")
            return False
    
    def _setup_network_connection(self) -> bool:
        """Setup network connection to device."""
        if not self.device.is_configured():
            self._log_output("Device not configured properly")
            return False
        
        self.network_service.set_connection_details(
            hostname=self.device.ip_address,
            password=self.device.ssh_password
        )
        
        if not self.network_service.connect():
            self._log_output("Failed to connect to device")
            return False
        
        self._log_output("Connected to device successfully")

        # Pick packages by what the tablet reports, not only by the saved setting.
        arch = self.network_service.execute_command("uname -m", timeout=15).stdout.strip()
        from ..models.device import DeviceType
        detected = DeviceType.from_architecture(arch) if arch else None
        if detected and getattr(self.device, "device_type", None) != detected:
            self._log_output(f"Tablet reports {arch}: using {detected.display_name} packages")
            self.device.device_type = detected
        self._update_urls_for_device()
        return True
    
    def _determine_stages(self, installation_type: InstallationType, 
                         continue_from: Optional[InstallationStage]) -> List[InstallationStage]:
        """Determine which stages to run based on installation type."""
        if installation_type == InstallationType.STAGE_1_ONLY:
            return [InstallationStage.STAGE_1]
        elif installation_type == InstallationType.STAGE_2_ONLY:
            return [InstallationStage.STAGE_2]
        elif installation_type == InstallationType.LAUNCHER_ONLY:
            return [InstallationStage.LAUNCHER_ONLY]
        else:  # FULL installation
            stages = [InstallationStage.STAGE_1, InstallationStage.STAGE_2]
            
            # Filter stages if continuing from a specific point
            if continue_from:
                try:
                    start_index = stages.index(continue_from)
                    stages = stages[start_index:]
                except ValueError:
                    pass  # Continue from beginning if stage not found
            
            return stages
    
    def _execute_stage(self, stage: InstallationStage) -> bool:
        """Execute a specific installation stage."""
        self._log_output(f"Executing {stage.value}")
        self.installation_state.current_stage = stage
        
        if stage == InstallationStage.STAGE_1:
            return self._execute_stage_1()
        elif stage == InstallationStage.STAGE_2:
            return self._execute_stage_2()
        elif stage == InstallationStage.LAUNCHER_ONLY:
            return self._execute_launcher_only()
        else:
            self._log_output(f"Unknown stage: {stage}")
            return False
    
    def _execute_stage_1(self) -> bool:
        """Execute Stage 1: backup, clean previous install, XOVI + AppLoad, hashtable rebuild."""
        self._update_progress(InstallationStage.STAGE_1, 0, "Starting Stage 1 setup")

        try:
            if not self._create_backup():
                return False
            self._update_progress(InstallationStage.STAGE_1, 15, "Backup created")

            if not self._download_stage_1_files():
                return False
            self._update_progress(InstallationStage.STAGE_1, 30, "Files downloaded")

            if not self._prepare_device_for_install():
                return False
            self._update_progress(InstallationStage.STAGE_1, 40, "Previous installation deactivated")

            if not self._install_xovi_framework():
                return False
            self._update_progress(InstallationStage.STAGE_1, 65, "XOVI framework installed")

            if not self._install_appload():
                return False
            self._update_progress(InstallationStage.STAGE_1, 75, "AppLoad installed")

            if not self._rebuild_hashtable_and_restart():
                return False
            self._update_progress(InstallationStage.STAGE_1, 100, "Stage 1 complete - hashtable rebuilt")
            return True

        except Exception as e:
            self._log_output(f"Stage 1 failed: {e}")
            return False

    def _execute_stage_2(self) -> bool:
        """Execute Stage 2: KOReader, then activate XOVI and set up boot activation."""
        self._update_progress(InstallationStage.STAGE_2, 0, "Starting Stage 2 - KOReader installation")

        try:
            if not self._download_koreader():
                return False
            self._update_progress(InstallationStage.STAGE_2, 25, "KOReader downloaded")

            if not self._install_koreader():
                return False
            self._update_progress(InstallationStage.STAGE_2, 50, "KOReader installed")

            return self._finish_installation(InstallationStage.STAGE_2, start_percent=55)

        except Exception as e:
            self._log_output(f"Stage 2 failed: {e}")
            return False

    def _execute_launcher_only(self) -> bool:
        """Execute launcher-only installation (XOVI + AppLoad without KOReader)."""
        stage = InstallationStage.LAUNCHER_ONLY
        self._update_progress(stage, 0, "Starting launcher installation")

        try:
            if not self._create_backup():
                return False
            self._update_progress(stage, 10, "Backup created")

            if not self._download_stage_1_files():
                return False
            self._update_progress(stage, 25, "Files downloaded")

            if not self._prepare_device_for_install():
                return False
            self._update_progress(stage, 35, "Previous installation deactivated")

            if not self._install_xovi_framework():
                return False
            self._update_progress(stage, 50, "XOVI framework installed")

            if not self._install_appload():
                return False
            self._update_progress(stage, 55, "AppLoad installed")

            if not self._rebuild_hashtable_and_restart():
                return False
            self._update_progress(stage, 70, "Hashtable rebuilt")

            return self._finish_installation(stage, start_percent=75)

        except Exception as e:
            self._log_output(f"Launcher installation failed: {e}")
            return False

    def _finish_installation(self, stage: InstallationStage, start_percent: float) -> bool:
        """Activate XOVI, verify it, and set up the optional boot-time services."""
        self.activation_result = {"xovi_active": False, "appload_loaded": False,
                                  "autostart": None, "tripletap": None}

        self._cleanup_device_files()

        self._update_progress(stage, start_percent, "Activating XOVI")
        if not self._activate_xovi():
            return False
        self._update_progress(stage, start_percent + 15, "XOVI active")

        if self.config.installation.enable_tripletap:
            self._update_progress(stage, start_percent + 20, "Installing triple-tap")
            self.activation_result["tripletap"] = self._install_tripletap()
            if not self.activation_result["tripletap"]:
                self._log_output("Warning: triple-tap installation failed; continuing")

        if self.config.installation.enable_autostart:
            self._update_progress(stage, start_percent + 30, "Enabling XOVI at boot")
            self.activation_result["autostart"] = self._enable_autostart()
            if not self.activation_result["autostart"]:
                self._log_output("Warning: could not enable XOVI at boot; continuing")
        else:
            self._disable_autostart()

        self._apply_ethernet_safety_fix()
        self.network_service.execute_command(f"rm -rf {REMOTE_STAGING}")

        self._log_installation_summary()
        self._update_progress(stage, 100, "Installation complete - XOVI is active")
        return True
    
    def _create_backup(self) -> bool:
        """Create system backup before installation."""
        self._log_output("Creating system backup...")
        
        try:
            from .backup_service import get_backup_service
            backup_service = get_backup_service()
            
            backup_info = backup_service.create_backup()
            self._log_output(f"Backup created: {backup_info.name}")
            return True
            
        except Exception as e:
            self._log_output(f"Backup creation failed: {e}")
            return False
    
    def _download_stage_1_files(self) -> bool:
        """Download the XOVI bundle and AppLoad for this device."""
        self._log_output("Downloading XOVI and AppLoad...")
        self._update_urls_for_device()
        try:
            for key in ("xovi_extensions", "appload"):
                url = self.download_urls[key]
                if not url:
                    self._log_output(f"No download URL configured for {key}")
                    return False
                filename = self.download_filenames[key]
                file_item = self.file_service.download_file(url, filename)
                self._log_output(f"Downloaded {filename} ({file_item.size} bytes)")
            return True
        except Exception as e:
            self._log_output(f"Download failed: {e}")
            return False

    def _download_koreader(self) -> bool:
        """Download KOReader for Stage 2."""
        self._log_output("Downloading KOReader...")
        try:
            self._update_urls_for_device()
            file_item = self.file_service.download_file(self.download_urls['koreader'],
                                                        self.download_filenames['koreader'])
            self._log_output(f"Downloaded {self.download_filenames['koreader']} ({file_item.size} bytes)")
            return True
        except Exception as e:
            self._log_output(f"KOReader download failed: {e}")
            return False

    # ------------------------------------------------------------------
    # Device helpers
    # ------------------------------------------------------------------

    def _run_device(self, command: str, what: str, timeout: Optional[int] = 120,
                    real_time_output: bool = False):
        """Run a command on the device, logging its output and any failure."""
        result = self.network_service.execute_command(
            command, timeout=timeout, real_time_output=real_time_output)
        if not real_time_output:
            for line in (result.stdout or "").strip().splitlines():
                self._log_output(f"  {line}")
        if not result.success:
            detail = (result.stderr or "").strip() or f"exit code {result.exit_code}"
            self._log_output(f"{what} failed: {detail}")
        return result

    def _upload(self, local_path: Path, remote_path: str) -> bool:
        if not local_path.exists():
            self._log_output(f"Missing local file: {local_path}")
            return False
        if not self.network_service.upload_file(local_path, remote_path):
            self._log_output(f"Failed to upload {local_path.name} to {remote_path}")
            return False
        return True

    def _upload_device_scripts(self, names: List[str], remote_dir: str) -> bool:
        """Upload files from the device_scripts folder; make the .sh ones executable."""
        for name in names:
            if not self._upload(DEVICE_SCRIPTS_DIR / name, f"{remote_dir}/{name}"):
                return False
        scripts = [f"{remote_dir}/{n}" for n in names if n.endswith(".sh")]
        if scripts:
            self.network_service.execute_command("chmod 755 " + " ".join(scripts))
        return True

    def _prepare_device_for_install(self) -> bool:
        """Remove the previous installation so the reinstall starts clean.

        Stops triple-tap and autostart, removes their boot units (including the
        copies on the root filesystem), deactivates XOVI, keeps KOReader's
        settings and history aside, then deletes /home/root/xovi.
        """
        self._log_output("Removing the previous installation (KOReader settings are kept)...")
        self.network_service.execute_command(f"rm -rf {REMOTE_STAGING} && mkdir -p {REMOTE_STAGING}")
        if not self._upload_device_scripts(["uninstall.sh", "persist-unit.sh"], REMOTE_STAGING):
            return False
        result = self._run_device(f"bash {REMOTE_STAGING}/uninstall.sh --deactivate-only",
                                  "Deactivating the previous installation")
        if not result.success:
            return False

        result = self._run_device(f"""
            S={REMOTE_STAGING}/koreader-userdata
            mkdir -p "$S"
            for KO in {XOVI_DIR}/exthome/appload/koreader /home/root/.fm-old-xovi/exthome/appload/koreader; do
                [ -d "$KO" ] || continue
                for item in settings settings.reader.lua history; do
                    if [ -e "$KO/$item" ] && [ ! -e "$S/$item" ]; then
                        cp -a "$KO/$item" "$S/" && echo "Saved KOReader $item"
                    fi
                done
            done
            rm -rf {XOVI_DIR} /home/root/.fm-old-xovi
        """, "Saving KOReader settings")
        return result.success

    def _cleanup_device_files(self) -> None:
        """Remove upload leftovers from /home/root."""
        self.network_service.execute_command(
            "rm -f /home/root/extensions.zip /home/root/install-xovi-for-rm "
            "/home/root/appload.so /home/root/qtfb-shim.so /home/root/qtfb-shim-32bit.so "
            "/home/root/koreader-remarkable*.zip /home/root/xovi-tripletap*.zip")

    # ------------------------------------------------------------------
    # Installation steps
    # ------------------------------------------------------------------

    def _install_xovi_framework(self) -> bool:
        """Install the upstream XOVI bundle, AppLoad, the qtfb shims and freeMarkable's hooks."""
        self._log_output("Installing XOVI and AppLoad...")

        try:
            downloads_dir = self.config.get_downloads_directory()
            bundle = downloads_dir / self.download_filenames['xovi_extensions']
            appload = downloads_dir / self.download_filenames['appload']
            for local_path, remote_name in ((bundle, "xovi.tar.gz"), (appload, "appload.tar.gz")):
                self._log_output(f"Uploading {local_path.name}...")
                if not self._upload(local_path, f"{REMOTE_STAGING}/{remote_name}"):
                    return False

            result = self._run_device(f"""
                set -e
                S={REMOTE_STAGING}
                X={XOVI_DIR}
                tar -xzf "$S/xovi.tar.gz" -C /home/root
                [ -x "$X/start" ] && [ -f "$X/xovi.so" ] || {{ echo "XOVI bundle is missing start or xovi.so" >&2; exit 1; }}
                rm -rf "$S/appload" && mkdir "$S/appload"
                tar -xzf "$S/appload.tar.gz" -C "$S/appload"
                APPLOAD=$(find "$S/appload" -name appload.so -type f | head -n 1)
                [ -n "$APPLOAD" ] || {{ echo "appload.so not found in the AppLoad package" >&2; exit 1; }}
                cp -f "$APPLOAD" "$X/extensions.d/appload.so"
                mkdir -p /home/root/shims "$X/exthome/appload"
                find "$S/appload" -name 'qtfb-shim*.so' -type f -exec cp -f {{}} /home/root/shims/ \\;
                chmod 755 "$X/extensions.d/"*.so
                rm -rf "$S/appload" "$S/xovi.tar.gz" "$S/appload.tar.gz"
                echo "Active extensions: $(ls "$X/extensions.d" | tr '\\n' ' ')"
                echo "Shims: $(ls /home/root/shims | tr '\\n' ' ')"
            """, "Installing XOVI and AppLoad")
            if not result.success:
                return False

            self._log_output("Installing freeMarkable's crash fallback and helpers...")
            if not self._upload_device_scripts(list(FM_FILES), REMOTE_STAGING):
                return False
            install_cmds = [f"mkdir -p {XOVI_DIR}/freemarkable {XOVI_DIR}/scripts/pre-start"]
            install_cmds += [
                f"cp -f {REMOTE_STAGING}/{src} {dst} && chmod {'755' if src.endswith('.sh') else '644'} {dst}"
                for src, dst in FM_FILES.items()
            ]
            result = self._run_device(" && ".join(install_cmds), "Installing helper scripts")
            return result.success

        except Exception as e:
            self._log_output(f"XOVI installation failed: {e}")
            return False

    def _install_appload(self) -> bool:
        """Check that AppLoad is in place (it is installed with the XOVI bundle)."""
        result = self._run_device(f"test -f {XOVI_DIR}/extensions.d/appload.so && "
                                  f"test -f /home/root/shims/qtfb-shim.so",
                                  "Checking AppLoad")
        if result.success:
            self._log_output("AppLoad extension and qtfb shims installed")
        return result.success

    def _install_koreader(self) -> bool:
        """Install KOReader as an AppLoad app, restoring saved KOReader settings."""
        self._log_output("Installing KOReader...")

        try:
            koreader_file = self.config.get_downloads_directory() / self.download_filenames['koreader']
            self.network_service.execute_command(f"mkdir -p {REMOTE_STAGING}")
            if not self._upload(koreader_file, f"{REMOTE_STAGING}/koreader.zip"):
                return False

            result = self._run_device(f"""
                set -e
                S={REMOTE_STAGING}
                A={XOVI_DIR}/exthome/appload
                SAVED="$S/koreader-userdata"
                rm -rf "$S/kor" && mkdir "$S/kor"
                unzip -q -o "$S/koreader.zip" -d "$S/kor"
                SRC=$(dirname "$(find "$S/kor" -maxdepth 2 -name koreader.sh -type f | head -n 1)")
                [ -f "$SRC/koreader.sh" ] || {{ echo "koreader.sh not found in the archive" >&2; exit 1; }}
                # Settings from the copy being replaced, or saved before a reinstall
                for item in settings settings.reader.lua history; do
                    for FROM in "$A/koreader" "$SAVED"; do
                        if [ -e "$FROM/$item" ]; then
                            rm -rf "$SRC/$item"
                            cp -a "$FROM/$item" "$SRC/"
                            echo "Restored KOReader $item"
                            break
                        fi
                    done
                done
                mkdir -p "$A"
                rm -rf "$A/koreader"
                mv "$SRC" "$A/koreader"
                rm -rf "$S/kor" "$S/koreader.zip"
                if [ -f "$A/koreader/external.manifest.json" ]; then
                    echo "KOReader is registered with AppLoad"
                else
                    echo "Warning: external.manifest.json missing - KOReader will not show in AppLoad" >&2
                fi
            """, "Installing KOReader", timeout=300)

            if not result.success:
                return False
            if result.stderr.strip():
                self._log_output(result.stderr.strip())
            self._log_output("KOReader installed")
            return True

        except Exception as e:
            self._log_output(f"KOReader installation failed: {e}")
            return False

    def _rebuild_hashtable_and_restart(self) -> bool:
        """Rebuild the qt-resource-rebuilder hashtable for this OS version.

        Uses XOVI's rebuild_hashtable (it waits for Enter, so one is piped in).
        It leaves the UI stopped, so the stock UI is started again afterwards.
        """
        self._log_output("Rebuilding the hashtable for this OS version - about a minute; "
                         "the tablet screen freezes meanwhile...")
        hashtab = f"{XOVI_DIR}/exthome/qt-resource-rebuilder/hashtab"
        result = self.network_service.execute_command(
            f"systemctl reset-failed xochitl 2>/dev/null; "
            f"printf '\\n' | timeout 600 {XOVI_DIR}/rebuild_hashtable 2>&1 "
            f"| grep -E '^\\[qmldiff\\]: Hashtab saved|^Hashtable rebuilt|panicked' | uniq; "
            f"systemctl reset-failed xochitl 2>/dev/null; "
            f"systemctl start xochitl; test -s {hashtab}",
            timeout=700)
        for line in (result.stdout or "").strip().splitlines():
            self._log_output(f"  {line.strip()}")
        if not result.success:
            self._log_output("Hashtable rebuild failed: the hashtable file was not created")
            return False
        self._log_output("Hashtable rebuilt")
        return True

    def check_xovi_status(self) -> Dict[str, Any]:
        """Report whether xochitl runs with XOVI/AppLoad, and whether the crash fallback ran."""
        result = self.network_service.execute_command(
            f"echo ACTIVE=$(systemctl is-active xochitl); "
            f"pid=$(pidof xochitl) && {{ "
            f"grep -q '{XOVI_DIR}/xovi.so' /proc/$pid/maps && echo XOVI=1; "
            f"grep -q 'appload.so' /proc/$pid/maps && echo APPLOAD=1; }}; "
            f"[ -e {XOVI_DIR}/freemarkable/last-fallback ] && echo FALLBACK=1; "
            f"echo SINCE=$(systemctl show xochitl -p ActiveEnterTimestampMonotonic --value); "
            f"echo NOW=$(cut -d' ' -f1 /proc/uptime); true",
            timeout=15)
        values = dict(line.split("=", 1) for line in (result.stdout or "").splitlines() if "=" in line)
        try:
            up_seconds = float(values.get("NOW", 0)) - int(values.get("SINCE", 0) or 0) / 1e6
        except ValueError:
            up_seconds = 0.0
        return {"reachable": result.exit_code != -1,
                "xochitl_running": values.get("ACTIVE") == "active",
                "xovi_active": values.get("XOVI") == "1",
                "appload_loaded": values.get("APPLOAD") == "1",
                "fallback": values.get("FALLBACK") == "1",
                "up_seconds": up_seconds}

    def _activate_xovi(self) -> bool:
        """Start XOVI and confirm xochitl stays up with XOVI and AppLoad loaded.

        If an extension crashes xochitl, freeMarkable's fallback brings back the
        stock UI (no reboot) and this reports why.
        """
        self._log_output("Starting XOVI (the reMarkable UI restarts)...")
        # Run xovi/start detached on the tablet: it restarts xochitl, and an SSH
        # session waiting on it can drop or hang. Progress is checked by polling.
        fm = f"{XOVI_DIR}/freemarkable"
        result = self.network_service.execute_command(
            f"systemctl reset-failed xochitl 2>/dev/null; rm -f {fm}/start.out; "
            f"nohup setsid {XOVI_DIR}/start > {fm}/start.out 2>&1 < /dev/null & echo launched",
            timeout=30)
        if "launched" not in (result.stdout or ""):
            self._log_output("Could not launch xovi/start on the tablet")
            if result.stderr.strip():
                self._log_output(f"  {result.stderr.strip()}")
            return False

        status: Dict[str, Any] = {}
        deadline = time.time() + 90
        while time.time() < deadline:
            time.sleep(3)
            status = self.check_xovi_status()
            if not status["reachable"]:
                self._log_output("Tablet not answering, reconnecting...")
                time.sleep(3)
                self.network_service.connect(force_reconnect=True)
                continue
            if status["fallback"]:
                break
            if status["xovi_active"] and status["up_seconds"] >= 15:
                break

        if hasattr(self, "activation_result"):
            self.activation_result.update(xovi_active=bool(status.get("xovi_active")) and not status.get("fallback"),
                                          appload_loaded=bool(status.get("appload_loaded")) and not status.get("fallback"))

        if status.get("fallback"):
            self._log_output("XOVI crashed the reMarkable UI; the stock UI was restored (no reboot).")
            self._log_output("Most likely an extension does not support this reMarkable OS version yet. Details:")
            log = self.network_service.execute_command(
                f"tail -n 12 {XOVI_DIR}/freemarkable/fallback.log", timeout=15)
            for line in (log.stdout or "").strip().splitlines():
                self._log_output(f"  {line}")
            return False

        if status.get("xovi_active"):
            if status.get("appload_loaded"):
                self._log_output("XOVI is running and AppLoad is loaded - AppLoad is in the tablet's sidebar")
            else:
                self._log_output("XOVI is running, but AppLoad did not load")
            return True

        self._log_output("XOVI did not start: xochitl is "
                         + ("running without XOVI" if status.get("xochitl_running") else "not running"))
        return False

    def _enable_autostart(self) -> bool:
        """Enable xovi-autostart.service so XOVI starts after every reboot (opt-in)."""
        self._log_output("Enabling XOVI at boot (xovi-autostart.service)...")
        fm = f"{XOVI_DIR}/freemarkable"
        result = self._run_device(
            f"rm -f {fm}/autostart-failures {fm}/disable-autostart && "
            f"{fm}/persist-unit.sh install {fm}/xovi-autostart.service && "
            f"systemctl is-enabled xovi-autostart.service && "
            f"{fm}/persist-unit.sh status xovi-autostart.service",
            "Enabling autostart")
        if not result.success:
            return False
        if "not-persistent" in result.stdout:
            self._log_output("Warning: autostart is enabled for now but was not saved to the root filesystem")
            return False
        self._log_output("XOVI will start after each reboot (until the next reMarkable OS update)")
        return True

    def _disable_autostart(self) -> None:
        fm = f"{XOVI_DIR}/freemarkable"
        self.network_service.execute_command(
            f"[ -x {fm}/persist-unit.sh ] && {fm}/persist-unit.sh remove xovi-autostart.service")

    def _install_tripletap(self) -> bool:
        """Install xovi-tripletap: triple-press the power button to start XOVI."""
        self._log_output("Installing xovi-tripletap power button handler...")

        try:
            url = self.download_urls['xovi_tripletap']
            local_name = "xovi-tripletap-" + (Path(url).name or "main.zip")
            local_zip = self.config.get_downloads_directory() / local_name
            try:
                file_item = self.file_service.download_file(url, local_name)
                self._log_output(f"Downloaded {local_name} ({file_item.size} bytes)")
            except Exception as e:
                if not local_zip.exists():
                    self._log_output(f"Could not download xovi-tripletap: {e}")
                    return False
                self._log_output(f"Download failed ({e}); using the cached copy")

            self.network_service.execute_command(f"mkdir -p {REMOTE_STAGING}")
            if not self._upload(local_zip, f"{REMOTE_STAGING}/xovi-tripletap.zip"):
                return False
            if not self._upload_device_scripts(["install-tripletap.sh"], REMOTE_STAGING):
                return False

            result = self._run_device(
                f"bash {REMOTE_STAGING}/install-tripletap.sh {REMOTE_STAGING}/xovi-tripletap.zip",
                "Installing xovi-tripletap")
            if not result.success:
                return False
            self._log_output("Triple-press the power button to start XOVI after a reboot")
            return True

        except Exception as e:
            self._log_output(f"Tripletap installation failed: {e}")
            return False

    def _log_installation_summary(self) -> None:
        r = getattr(self, "activation_result", {})

        def state(value):
            return {True: "yes", False: "FAILED", None: "not selected"}[value]

        self._log_output("----- Installation summary -----")
        self._log_output(f"XOVI active now:        {state(r.get('xovi_active'))}")
        self._log_output(f"AppLoad loaded:         {state(r.get('appload_loaded'))}")
        self._log_output(f"XOVI starts at boot:    {state(r.get('autostart'))}")
        self._log_output(f"Triple-tap power button: {state(r.get('tripletap'))}")
    
    def uninstall(self) -> bool:
        """Remove XOVI, AppLoad, KOReader, triple-tap and the boot services."""
        self._log_output("Uninstalling XOVI, AppLoad, KOReader and xovi-tripletap...")
        self.network_service.execute_command(f"rm -rf {REMOTE_STAGING} && mkdir -p {REMOTE_STAGING}")
        if not self._upload_device_scripts(["uninstall.sh", "persist-unit.sh"], REMOTE_STAGING):
            return False
        result = self._run_device(f"bash {REMOTE_STAGING}/uninstall.sh", "Uninstall", timeout=120)
        self.network_service.execute_command(f"rm -rf {REMOTE_STAGING}")
        return result.success

    def install_koreader_only(self) -> bool:
        """Install only KOReader without full XOVI setup."""
        try:
            self._update_progress(InstallationStage.STAGE_2, 0, "Starting KOReader-only installation")
            
            # Check if XOVI is already installed
            result = self.network_service.execute_command("ls -la /home/root/xovi/")
            if not result.success:
                self._log_output("XOVI framework not found. Please install XOVI first.")
                return False
            
            # Download and install KOReader
            if not self._download_koreader():
                return False
            self._update_progress(InstallationStage.STAGE_2, 50, "KOReader downloaded")
            
            if not self._install_koreader():
                return False
            self._update_progress(InstallationStage.STAGE_2, 90, "KOReader installed")
            
            # Restart AppLoad to detect new application
            self._log_output("Restarting system to refresh AppLoad...")
            result = self.network_service.execute_command("systemctl reset-failed xochitl 2>/dev/null; systemctl restart xochitl")
            if not result.success:
                self._log_output("System restart may have failed, but KOReader should be installed")
            
            self._update_progress(InstallationStage.STAGE_2, 100, "KOReader installation complete")
            return True
            
        except Exception as e:
            self._log_output(f"KOReader-only installation failed: {e}")
            return False

    def _apply_ethernet_safety_fix(self) -> None:
        """Apply USB ethernet fix silently as a safety net."""
        try:
            self._log_output("Applying USB ethernet safety fix in background...")
            success = self.network_service.install_ethernet_fix()
            if success:
                self._log_output("USB ethernet safety fix applied successfully")
            else:
                self._log_output("USB ethernet safety fix had issues, but continuing...")
        except Exception as e:
            # Don't fail installation for ethernet fix issues
            self._log_output(f"USB ethernet safety fix encountered error (non-fatal): {e}")

    def install_literm_only(self, progress_callback=None):
        """Install rm-literm terminal emulator only"""
        try:
            self._logger.info("Starting rm-literm installation")
            if progress_callback:
                progress_callback("Starting rm-literm installation...", 0)
            
            if progress_callback:
                progress_callback("Connecting to device...", 10)
            
            # Connect to device
            if not self.network_service.connect():
                raise Exception("Failed to connect to device")
            
            # Check XOVI installation
            xovi_check = self.network_service.execute_command("test -d /home/root/xovi && echo 'exists' || echo 'missing'")
            if not xovi_check.success or "missing" in xovi_check.stdout:
                raise Exception("XOVI not installed. Please install XOVI first.")
            
            if progress_callback:
                progress_callback("Detecting device architecture...", 20)
            
            # Detect device architecture
            arch_result = self.network_service.execute_command("uname -m")
            if not arch_result.success:
                raise Exception("Failed to detect device architecture")
            
            arch = arch_result.stdout.strip()
            self._logger.info(f"Detected device architecture: {arch}")
            
            # Map architecture to release filename
            if arch == "aarch64":
                literm_filename = "literm-aarch64.so"
            elif arch in ["armv7l", "arm"]:
                literm_filename = "literm-arm32.so"
            else:
                raise Exception(f"Unsupported architecture: {arch}")
            
            if progress_callback:
                progress_callback(f"Downloading rm-literm for {arch}...", 30)
            
            # Download the appropriate binary from GitHub releases using dynamic URLs
            try:
                url_loader = get_url_loader()
                additional_urls = url_loader.get_additional_urls()
                download_url_template = additional_urls.get("literm_binary", "https://github.com/asivery/rm-literm/releases/latest/download/{literm_filename}")
                download_url = download_url_template.format(literm_filename=literm_filename)
                qmd_url = additional_urls.get("literm_qmd", "https://raw.githubusercontent.com/asivery/rm-literm/master/literm.qmd")
            except Exception:
                # Fallback to hardcoded URLs if weblist loading fails
                download_url = f"https://github.com/asivery/rm-literm/releases/latest/download/{literm_filename}"
                qmd_url = "https://raw.githubusercontent.com/asivery/rm-literm/master/literm.qmd"
            
            # Create temporary directory for downloads
            temp_dir = "/tmp/literm_install"
            os.makedirs(temp_dir, exist_ok=True)
            
            # Download the binary
            literm_local_path = os.path.join(temp_dir, "literm.so")
            
            try:
                urllib.request.urlretrieve(download_url, literm_local_path)
                self._logger.info(f"Downloaded {literm_filename} from GitHub releases")
            except Exception as e:
                raise Exception(f"Failed to download rm-literm binary: {str(e)}")
            
            # Download the QMD file
            literm_qmd_path = os.path.join(temp_dir, "literm.qmd")
            try:
                urllib.request.urlretrieve(qmd_url, literm_qmd_path)
                self._logger.info("Downloaded literm.qmd from GitHub repository")
            except Exception as e:
                raise Exception(f"Failed to download literm.qmd: {str(e)}")
            
            # Create the .xovi file locally based on the real structure
            literm_xovi_path = os.path.join(temp_dir, "literm.xovi")
            with open(literm_xovi_path, 'w') as f:
                f.write("""version         0.1.0

depends-on      qt-resource-rebuilder:0.3.0
import?         qt-resource-rebuilder$qmldiff_add_external_diff
resource        qmldiff:literm.qmd

""")
            
            if progress_callback:
                progress_callback("Uploading rm-literm files...", 60)
            
            # Upload files
            if not self.network_service.upload_file(literm_local_path, "/home/root/xovi/extensions.d/literm.so"):
                raise Exception("Failed to upload literm.so")
            
            if not self.network_service.upload_file(literm_xovi_path, "/home/root/xovi/extensions.d/literm.xovi"):
                raise Exception("Failed to upload literm.xovi")
            
            if not self.network_service.upload_file(literm_qmd_path, "/home/root/xovi/extensions.d/literm.qmd"):
                raise Exception("Failed to upload literm.qmd")
            
            if progress_callback:
                progress_callback("Setting permissions...", 80)
            
            # Set permissions
            self.network_service.execute_command("chmod +x /home/root/xovi/extensions.d/literm.so")
            
            if progress_callback:
                progress_callback("Restarting XOVI service...", 90)
            
            # Restart XOVI to load the new extension
            self.network_service.execute_command("systemctl reset-failed xochitl 2>/dev/null; systemctl restart xochitl")
            
            # Clean up temporary files
            try:
                os.remove(literm_local_path)
                os.remove(literm_xovi_path)
                os.remove(literm_qmd_path)
                os.rmdir(temp_dir)
            except:
                pass  # Clean up is not critical
            
            if progress_callback:
                progress_callback("rm-literm installation complete!", 100)
            
            self._logger.info("rm-literm installation completed successfully")
            return True
            
        except Exception as e:
            self._logger.error(f"rm-literm installation failed: {str(e)}")
            if progress_callback:
                progress_callback(f"Installation failed: {str(e)}", 0)
            return False
    


# Global installation service instance
_global_installation_service: Optional[InstallationService] = None


def get_installation_service() -> InstallationService:
    """
    Get the global installation service instance.
    
    Returns:
        Global InstallationService instance
        
    Raises:
        RuntimeError: If installation service hasn't been initialized
    """
    global _global_installation_service
    if _global_installation_service is None:
        raise RuntimeError("Installation service not initialized. Call init_installation_service() first.")
    return _global_installation_service


def init_installation_service(config: AppConfig, network_service: NetworkService,
                             file_service: FileService, device: Device) -> InstallationService:
    """
    Initialize the global installation service.
    
    Args:
        config: Application configuration
        network_service: Network service instance
        file_service: File service instance
        device: Target device instance
        
    Returns:
        Initialized InstallationService instance
    """
    global _global_installation_service
    
    _global_installation_service = InstallationService(
        config, network_service, file_service, device
    )
    return _global_installation_service


# Convenience functions

def start_installation(installation_type: InstallationType, **kwargs) -> bool:
    """Start installation (convenience function)."""
    return get_installation_service().start_installation(installation_type, **kwargs)
