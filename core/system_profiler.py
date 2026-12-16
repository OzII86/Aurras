# core/system_profiler.py
"""
Standalone Headless Engine (HIVE / EMA Archive Ready):
Self-identifies host hardware, OS, CPU/RAM, GPU/CUDA compute capability,
and audio Host API/device topology on startup so Aurras engines automatically
route compute (CUDA vs MPS vs CPU) and duplex audio without manual setup.
"""
import os
import json
import platform
import subprocess
from dataclasses import dataclass, asdict
from typing import Optional, Dict, Any, List

ENGINE_MANIFEST = {
    "module_name": "system_profiler",
    "version": "1.0.0",
    "category": "hardware_discovery",
    "dependencies": ["stdlib_only", "optional:torch,sounddevice"],
    "hive_read_access": True,
    "exports": ["SystemProfile", "SystemProfiler"],
}

PROFILE_CACHE_PATH = os.path.join("config", "system_profile.json")


@dataclass
class SystemProfile:
    os_name: str
    os_release: str
    arch: str
    cpu_cores: int
    gpu_hardware_name: str
    compute_device: str          # "cuda", "mps", or "cpu"
    torch_version: str
    cuda_available: bool
    cuda_arch_tag: str           # e.g. "sm_120 (Blackwell)", "sm_89", or "none"
    recommended_torch_index: str # e.g. "https://download.pytorch.org/whl/cu128"
    cuda_upgrade_available: bool
    preferred_hostapi: str
    recommended_sample_rate: int
    detected_inputs: List[str]
    detected_outputs: List[str]


class SystemProfiler:
    """Probes host hardware once at startup and exposes validated routing decisions."""

    def __init__(self, cache_path: str = PROFILE_CACHE_PATH):
        self.cache_path = cache_path
        self.profile: SystemProfile = self.scan()

    def _detect_physical_gpu_name(self) -> str:
        """Queries OS-level GPU name even if PyTorch is currently a +cpu build."""
        try:
            import torch
            if torch.cuda.is_available():
                return str(torch.cuda.get_device_name(0))
        except Exception:
            pass

        if platform.system() == "Windows":
            try:
                out = subprocess.check_output(
                    ["nvidia-smi", "--query-gpu=name", "--format=csv,noheader"],
                    stderr=subprocess.DEVNULL,
                    timeout=2,
                ).decode("utf-8", errors="ignore").strip()
                if out:
                    return out.splitlines()[0].strip()
            except Exception:
                pass
            try:
                out = subprocess.check_output(
                    ["powershell", "-NoProfile", "-Command", "(Get-CimInstance Win32_VideoController).Name"],
                    stderr=subprocess.DEVNULL,
                    timeout=3,
                ).decode("utf-8", errors="ignore").strip()
                for line in out.splitlines():
                    clean = line.strip()
                    if any(k in clean.upper() for k in ("NVIDIA", "RTX", "GTX", "RADEON", "ARC")):
                        return clean
            except Exception:
                pass
        return "Integrated / CPU Only"

    def _probe_compute(self, gpu_hw_name: str) -> tuple[str, str, bool, str, str, bool]:
        """Returns (compute_device, torch_ver, cuda_ok, arch_tag, wheel_url, upgrade_available)."""
        torch_ver = "not-installed"
        cuda_ok = False
        compute_device = "cpu"
        arch_tag = "none"
        wheel_url = ""
        upgrade_available = False

        try:
            import torch
            torch_ver = str(torch.__version__)
            if torch.cuda.is_available():
                cuda_ok = True
                compute_device = "cuda"
                major, minor = torch.cuda.get_device_capability(0)
                arch_tag = f"sm_{major}{minor}"
            elif hasattr(torch.backends, "mps") and torch.backends.mps.is_available():
                compute_device = "mps"
                arch_tag = "apple_mps"
        except Exception:
            pass

        upper_gpu = gpu_hw_name.upper()
        if "NVIDIA" in upper_gpu or "RTX" in upper_gpu or "GTX" in upper_gpu:
            # Blackwell (RTX 50-series) requires CUDA 12.8 (cu128); RTX 30/40 use cu124+
            if any(tag in upper_gpu for tag in ("5060", "5070", "5080", "5090")):
                wheel_url = "https://download.pytorch.org/whl/cu128"
                if not cuda_ok:
                    arch_tag = "sm_120 (Blackwell - CPU Torch active)"
            else:
                wheel_url = "https://download.pytorch.org/whl/cu124"
                if not cuda_ok:
                    arch_tag = "CUDA capable (CPU Torch active)"

            if not cuda_ok:
                upgrade_available = True

        return compute_device, torch_ver, cuda_ok, arch_tag, wheel_url, upgrade_available

    def _probe_audio_topology(self) -> tuple[str, int, List[str], List[str]]:
        """Identifies lowest-latency Windows Host API and valid duplex sample rate."""
        preferred_api = "Default"
        rec_sr = 44100
        inputs: List[str] = []
        outputs: List[str] = []

        try:
            import sounddevice as sd
            hostapis = sd.query_hostapis()
            priority = ("Windows WASAPI", "Windows DirectSound", "MME", "Core Audio")
            for p_name in priority:
                for api in hostapis:
                    if p_name.lower() in str(api.get("name", "")).lower():
                        preferred_api = str(api["name"])
                        break
                if preferred_api != "Default":
                    break

            skip_prefixes = ("Microsoft Sound Mapper", "Primary Sound")
            for dev in sd.query_devices():
                name = str(dev.get("name", "")).strip()
                if not name or name.startswith(skip_prefixes):
                    continue
                if dev.get("max_input_channels", 0) > 0 and name not in inputs:
                    inputs.append(name)
                if dev.get("max_output_channels", 0) > 0 and name not in outputs:
                    outputs.append(name)

            def_in = sd.default.device[0]
            if isinstance(def_in, int) and def_in >= 0:
                sr = int(sd.query_devices(def_in).get("default_samplerate", 44100))
                if sr in (44100, 48000):
                    rec_sr = sr
        except Exception as e:
            print(f"[SystemProfiler] Audio probe warning: {e}")

        return preferred_api, rec_sr, inputs, outputs

    def scan(self) -> SystemProfile:
        gpu_hw = self._detect_physical_gpu_name()
        compute_dev, torch_ver, cuda_ok, arch_tag, wheel_url, upgrade_avail = self._probe_compute(gpu_hw)
        hostapi, rec_sr, inputs, outputs = self._probe_audio_topology()

        prof = SystemProfile(
            os_name=platform.system(),
            os_release=platform.release(),
            arch=platform.machine(),
            cpu_cores=max(1, os.cpu_count() or 4),
            gpu_hardware_name=gpu_hw,
            compute_device=compute_dev,
            torch_version=torch_ver,
            cuda_available=cuda_ok,
            cuda_arch_tag=arch_tag,
            recommended_torch_index=wheel_url,
            cuda_upgrade_available=upgrade_avail,
            preferred_hostapi=hostapi,
            recommended_sample_rate=rec_sr,
            detected_inputs=inputs,
            detected_outputs=outputs,
        )
        self._save_cache(prof)
        return prof

    def _save_cache(self, prof: SystemProfile):
        try:
            os.makedirs(os.path.dirname(self.cache_path) or ".", exist_ok=True)
            with open(self.cache_path, "w", encoding="utf-8") as f:
                json.dump(asdict(prof), f, indent=4)
        except Exception as e:
            print(f"[SystemProfiler] Cache write warning: {e}")

    def summary_text(self) -> str:
        p = self.profile
        gpu_line = f"{p.gpu_hardware_name} [{p.compute_device.upper()} • {p.cuda_arch_tag}]"
        if p.cuda_upgrade_available:
            gpu_line += f"\n⚠ GPU detected, but PyTorch is {p.torch_version}. Run: pip install --pre torch torchaudio --index-url {p.recommended_torch_index}"
        return (
            f"OS / CPU: {p.os_name} {p.os_release} ({p.arch}) • {p.cpu_cores} Logical Cores\n"
            f"Compute / GPU: {gpu_line}\n"
            f"Audio Backend: {p.preferred_hostapi} @ {p.recommended_sample_rate} Hz "
            f"({len(p.detected_inputs)} In / {len(p.detected_outputs)} Out)"
        )