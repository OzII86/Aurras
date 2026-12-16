## Aurras File Structure
This system is a standalone studio workstation built around modular, HIVE-ready solo engines. The project root resides within `Desktop/Projects/Aurras/`.

Path:
Aurras/
│
├── core/                            # Standalone Backend Processing Engines (HIVE-Ready)
│   ├── __init__.py
│   ├── audio_engine.py              # Real-time duplex mic streaming, lock-free live channel DSP, varispeed playback (0.25x–4.0x), 80Hz HPF & stereo master mix export
│   ├── beat_engine.py               # Polyphonic pad sampler, pitch-shifter, live riff time-stretcher, BPM master clock, metronome, quantized overdub looper & text-to-beat compiler
│   ├── dsp.py                       # Stateful 4-Band Butterworth EQ (FourBandEQ), anti-pop VolumeFader, circular DelayEffect & zero-allocation VoiceModulatorDSP
│   ├── config_loader.py             # JSON configuration manager for 40-pad soundboard, grid modes, song scripts, and dual-layer numpad
│   ├── input_bindings.py            # Headless mouse gesture & global keyboard shortcut persistence engine (config/input_bindings.json)
│   ├── input_mapper.py              # Win32 low-level Num Lock state detector (VK_NUMLOCK) and dual-layer macro router
│   ├── keyboard_layout.py           # Staggered 4x10 physical QWERTY topology engine with finger-zone metadata and bidirectional key/slot lookup
│   ├── auth_manager.py              # Local SQLite user authentication (PBKDF2-HMAC-SHA256) and tiered HMAC-SHA256 product key entitlement engine
│   ├── system_profiler.py           # Self-identifying hardware/OS/GPU/CUDA & audio Host API discovery engine (config/system_profile.json)
│   ├── separator.py                 # Local Demucs AI stem separation engine (4-stem & 6-stem isolation)
│   ├── pack_generator.py            # Dynamic plugin orchestrator discovering and building sound packs per grid dimension
│   └── packs/                       # Modular Drop-In Sound Pack Synthesis Plugins
│       ├── __init__.py
│       ├── dsp_primitives.py        # Shared physical modeling waveguides (Karplus-Strong), filters, and scale math
│       ├── pack_starter.py          # Starter_Pack (808s, Crisp Snare, Hats, Industrial Bass, Piano C4, Dark Keys, Cyber Pluck)
│       ├── pack_pure_drums.py       # Pure_Acoustic_Drums (Studio Kick, Birch Snare, Rack/Floor Toms, Crash, Ride, Bell, Shaker)
│       ├── pack_pure_cello.py       # Pure_Cello_Ensemble (Bowed Cello sustains, Spiccato short bows, Pizzicato plucks, Timpani)
│       ├── pack_pure_brass.py       # Pure_Brass_Section (Lip-reed Trumpet, Muted Jazz Trumpet, Low Trombone, Marching Snare)
│       ├── pack_pure_piano.py       # Pure_Grand_Piano (3-Octave Concert Grand, Cm9 Chords, FM Electric Grand, Harpsichord)
│       ├── pack_cyber_industrial.py # Cyber_Industrial (Doom Kick, Gated Snare, Anvil Clank, Acid 303, Bitcrush Sub, Dystopian Horn)
│       ├── pack_gothic_cathedral.py # Gothic_Cathedral (War Taiko, Tubular Bell, Dungeon Chains, Pipe Organ Dm, Glass Harp)
│       ├── pack_lofi_midnight.py    # LoFi_Midnight (Dusty Kick, Lazy Rim, Rhodes FMaj7, Upright Bass, Vibraphone, Tape Flute)
│       ├── pack_dark_phonk_trap.py  # Dark_Phonk_Trap (Pitched 808 Cowbells, Clipped 808s, 1/32 Hi-Hat Rolls, Memphis Vox Chops)
│       ├── pack_metal_foundry.py    # Metal_Foundry (Palm-Muted Drop-C Guitar Chugs, Power Chords, Double Kick, Trash China)
│       ├── pack_retro_synthwave.py  # Retro_Synthwave (80s Gated Toms, Outrun PWM Bass, Juno Chorus Brass Stabs)
│       └── pack_chiptune_arcade.py  # Chiptune_Arcade (8-Bit NES Pulse Leads, Triangle Bass, Arcade Coin/Powerup Arps)
│
├── ui/                              # Graphical User Interface Modules
│   ├── __init__.py
│   ├── main_window.py               # Maximized full-screen studio shell, top menu bar, multi-workspace switcher, Settings launcher & JSON project save/load
│   ├── timeline_view.py             # Multi-track sequencer canvas, RAM waveform peak caching, zoom scaling, 4-case region trimming & 20-step undo history
│   ├── track_sidebar.py             # Track data model (TimelineTrack), M:SS.ss timecode helpers, and sidebar routing state
│   ├── sound_board.py               # Tabbed broadcast console with scrollable Audio Tab cards, dock host, Preset Manager & Custom Voice Mod builder
│   ├── led_meter.py                 # Zero-overhead native tk.Canvas 7-segment vertical LED peak meter widget
│   ├── hotkey_board.py              # Dual-bank 3x3 Numpad & Staggered 40-Key QWERTY Beat Workstation, Riff Stretch & Text-to-Song Sequencer
│   ├── settings_dialog.py           # Studio Settings modal for Audio I/O routing, sample rate, Mouse Gestures & Global Shortcuts
│   ├── vault_explorer.py            # VS Code-style project and audio asset file explorer with right-click context menus
│   └── controllers/                 # Modular Mixing Console Strip & Dock Components
│       ├── hardware_io.py           # Master Mic/Speakers/FX vertical strips, Fade/Pan mutes, Master Loop & Overwrite/New Track toggles
│       ├── channel_strip.py         # Per-track vertical strip (Pan, Preamp Gain, 4-Band EQ, Echo FX, 80Hz HPF, Mute, Fader, LED Meter)
│       ├── fx_insert_rack.py        # 2x4 DSP Grid (Pitch, Echo, Gain, Speed / Bass, Low, Mid, High), 3-way Stereo Pan (L | Both | R) & stackable FX Modifiers
│       └── resizable_dock.py        # Draggable & edge-resizable console section dock manager (ConsoleDockManager)
│
├── Vault/                           # Central Studio Asset & Preset Storage
│   ├── Projects/                    # Saved studio session JSON manifests
│   ├── Audio/                       # Standalone raw audio imports and exported Loops/
│   ├── Exports/                     # Exported stereo master WAV mixes
│   └── Presets/                     # Console, Voice & Beat Workstation Presets
│       ├── Genres/                  # Mixing console genre presets
│       ├── Voices/                  # Saved Custom Voice Modifiers + voice_sound_modifiers.json collection
│       ├── Customs/                 # User-saved per-track console presets
│       ├── Beats/                   # Promoted & auto-baked tweaked pad samples (e.g., kick_808_p+3_b+6dB_t-2dB.wav)
│       ├── 3x3/Packs/               # 9-Pad Dual-Bank Numpad Sound Packs + pack_manifest.json
│       └── Full_36/Packs/           # 40-Pad Full-Keyboard Sound Packs + pack_manifest.json
│
├── assets/                          # Runtime Workspace & Temporary Buffers (purged on exit)
│   ├── icons/
│   └── temp/                        # Runtime mic recordings (mic/), temp pad tweaks (beats/), split stems, region trims (trimmed/) & master mixes (mix/)
│
├── config/                          # User Mappings & Persistent State
│   ├── num_mapping.json             # 40-pad soundboard state, looper transport settings, song scripts & numpad layers
│   ├── input_bindings.json          # User-configured mouse gestures & global keyboard shortcuts
│   ├── audio_settings.json          # Saved hardware input/output device selections & sample rate
│   ├── system_profile.json          # Auto-generated hardware, GPU/CUDA & audio backend diagnostic snapshot
│   └── aurras_vault.db              # Local SQLite database storing salted user accounts, tier expirations & redeemed pack keys (git-ignored)
│
├── Milestones.md                    # Project Milestones and Completion Status
├── ProjectPlan.md                   # High-Level Development Roadmap
├── README.md                        # Architecture and System Documentation
├── main.py                          # Application entry point
├── requirements.txt                 # Python package dependencies
└── SoundForgeStudio.spec            # PyInstaller build specification

## Core Feature Architecture
* **Self-Identifying Hardware & Backend Profiler (`SystemProfiler`)**: Automatically detects OS, CPU logical cores, physical GPU architecture (including NVIDIA Blackwell `sm_120` RTX 50-series vs. active PyTorch CUDA/CPU builds), and lowest-latency audio Host APIs (`Windows WASAPI`, `DirectSound`, `Core Audio`) on startup, writing `config/system_profile.json` and auto-matching sample rates.

* **Tabbed Broadcast Mixing Console (`SoundBoardPanel`, `ConsoleDockManager`, `FXInsertRack`)**:
  * **Scrollable Audio Tabs**: Fixed-footprint `TrackTabCard` tabs with horizontal canvas scrolling, mouse-wheel navigation, inline track renaming, mute toggles, live `M:SS/M:SS` timecodes, and quick preset saving.
  * **Draggable & Edge-Resizable Dock**: Modular dock housing **Hardware I/O** (`Mic`, `Speakers`, `FX`, `Fade`, `Pan`, `Master Loop`, `Rec Mode`), the **2x4 DSP Grid** (`Pitch`, `Echo`, `Gain`, `Speed` on top; `Bass`, `Low`, `Mid`, `High` on bottom), a **3-Way Stereo Output Pan (`L | Both | R`)**, and **Stackable FX Modifiers**.
  * **Custom Voice Mod Builder**: Interactive modal allowing users to sweep Pitch (`-12` to `+12 st`), Sub-Octave rumble, Formant throat resonance (`0–3600 Hz`), Growl saturation, and 3-band EQ in real time, saving presets into `Vault/Presets/Voices/` and `voice_sound_modifiers.json`.
  * **High-FPS `tk.Canvas` LED Metering**: 7-segment peak meters updating only changed segments so main-thread UI frame times remain responsive during live playback and window resizing.

* **Multi-Track DAW Sequencer & Vault Explorer (`TimelineViewFrame`, `VaultExplorerSidebar`)**: Interactive timeline with 1:1 time-locked clip placement (`start_sec`), RAM-cached waveform envelopes, mouse-wheel zoom scaling (`0.25x`–`6.0x`), clip dragging, right-drag region highlighting, 4-case non-destructive region splitting/trimming, 20-step undo history, and configurable mouse/hotkey bindings via `SettingsDialog`.

* **Standalone Beat Workstation (`BeatEngine` & `HotkeyBoard`)**: Polyphonic sampler and quantized overdub looper supporting **3x3 Dual-Bank Numpad** mode (NumLock ON Bank A / NumLock OFF Bank B) and **Staggered 40-Key QWERTY** mode with finger-zone coloring, live **Riff Stretch** time elongation, a **Text-to-Song Sequencer**, 12 procedural sound pack plugins, and SQLite account/key entitlements (`AuthManager`).
