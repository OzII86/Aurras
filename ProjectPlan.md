# Aurras Studio Suite — Development Roadmap & HIVE Architecture Plan

**Phase 1: Core Audio, DSP & Self-Identifying Hardware Engines (Completed)**
Build the real-time duplex microphone streamer and varispeed playback engine (`AudioEngine`), stateful 4-band Butterworth EQ, anti-pop fader, and vocal modulator (`dsp.py`), and automatic hardware/OS/GPU/audio topology profiler (`SystemProfiler`) to guarantee clean capture, low-latency routing, and zero-lock parameter updates.

**Phase 2: Broadcast Mixing Console, Resizable Dock & UI Frame-Time Optimization (Completed)**
Deliver a maximized full-screen CustomTkinter workstation featuring scrollable `TrackTabCard` audio tabs, draggable/edge-resizable console sections (`ConsoleDockManager`), a 2x4 DSP grid (`Pitch`, `Echo`, `Gain` + `80Hz HPF`, `Speed`, `Bass`, `Low`, `Mid`, `High`), 3-way `L | Both | R` stereo pan switching, stackable FX modifiers with a live Custom Voice Mod builder, and dirty-checked `tk.Canvas` LED peak meters.

**Phase 3: Multi-Track DAW Sequencer & Configurable Input Routing (Completed)**
Build `TimelineViewFrame` with 1:1 `start_sec` clip locking, RAM waveform peak caching, mouse-wheel zoom (`0.25x`–`6.0x`), right-drag region selection, 4-case non-destructive region splitting/trimming, 20-step undo history, JSON project persistence, and user-customizable mouse/hotkey bindings (`InputBindingsEngine` + `SettingsDialog`).

**Phase 4: Standalone Beat Workstation, 40-Key Topology & Plugin Pack Ecosystem (Completed)**
Architect `BeatEngine`, `KeyboardLayoutEngine`, `PackGenerator`, and `AuthManager` as independent HIVE-ready modules supporting 3x3 Dual-Bank Numpad and staggered 40-key QWERTY pad matrices, live Riff Stretch, Text-to-Song sequencing, 12 procedural instrument/genre packs, and local SQLite account/key licensing.

**Phase 5: GPU Stem Separation, Drum Transient Slicing & HIVE Archiving (Active / Next)**
Complete the RTX 5060 `cu128` PyTorch environment upgrade, finalize `core/separator.py` for 4-stem (`htdemucs`) and 6-stem (`htdemucs_6s`) isolation plus transient drum hit slicing into timeline tracks and beat pads, surface `SystemProfiler` diagnostics inside `SettingsDialog`, and archive standalone engines (`AudioEngine`, `BeatEngine`, `FourBandEQ`, `VoiceModulatorDSP`, `KeyboardLayoutEngine`, `InputBindingsEngine`, `SystemProfiler`) into the HIVE/EMA repository.