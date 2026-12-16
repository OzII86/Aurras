import customtkinter as ctk
from typing import List, Optional


class ResizableSectionWrapper(ctk.CTkFrame):
    """
    Wraps a console section (Hardware I/O, 2x4 DSP Grid, FX Modifiers) with:
      - Top drag handle: Left-Hold + Drag horizontally to reorder sections in the dock
      - Right & Bottom edge handles: Left-Hold + Drag to resize section width/height
    """

    def __init__(
        self,
        dock: "ConsoleDockManager",
        title: str,
        default_width: int,
        default_height: int = 356,
        min_width: int = 160,
        min_height: int = 260,
        **kwargs
    ):
        super().__init__(
            dock,
            fg_color="#181b22",
            corner_radius=6,
            border_width=1,
            border_color="#2c3344",
            width=default_width,
            height=default_height,
            **kwargs
        )
        self.pack_propagate(False)
        self.dock = dock
        self.title = title
        self.min_width = min_width
        self.min_height = min_height
        self._cur_w = default_width
        self._cur_h = default_height

        # 1. Top Drag-to-Move Grip Bar
        self.grip_bar = ctk.CTkFrame(self, fg_color="#212631", height=18, corner_radius=4)
        self.grip_bar.pack(fill="x", padx=2, pady=(2, 0))
        self.grip_bar.pack_propagate(False)

        self.grip_lbl = ctk.CTkLabel(
            self.grip_bar,
            text=f"⋮⋮ {title}",
            font=("Arial", 8, "bold"),
            text_color="#8a99b5",
            cursor="fleur",
        )
        self.grip_lbl.pack(side="left", padx=6)

        for w in (self.grip_bar, self.grip_lbl):
            w.bind("<Button-1>", self._on_move_press)
            w.bind("<B1-Motion>", self._on_move_drag)
            w.bind("<ButtonRelease-1>", self._on_move_release)

        # 2. Inner Body + Right Resize Edge
        mid_frame = ctk.CTkFrame(self, fg_color="transparent")
        mid_frame.pack(fill="both", expand=True, padx=1, pady=0)

        self.right_edge = ctk.CTkFrame(mid_frame, fg_color="#2a3140", width=4, cursor="sb_h_double_arrow")
        self.right_edge.pack(side="right", fill="y", pady=2)
        self.right_edge.bind("<Button-1>", self._on_resize_h_press)
        self.right_edge.bind("<B1-Motion>", self._on_resize_h_drag)

        # True Tkinter parent container for the inner module
        self.body_container = ctk.CTkFrame(mid_frame, fg_color="transparent")
        self.body_container.pack(side="left", fill="both", expand=True)

        # 3. Bottom Resize Edge
        self.bottom_edge = ctk.CTkFrame(self, fg_color="#2a3140", height=4, cursor="sb_v_double_arrow")
        self.bottom_edge.pack(fill="x", padx=2, pady=(0, 1))
        self.bottom_edge.bind("<Button-1>", self._on_resize_v_press)
        self.bottom_edge.bind("<B1-Motion>", self._on_resize_v_drag)

    def mount(self, content_widget: ctk.CTkBaseClass):
        content_widget.pack(fill="both", expand=True)

    def _on_move_press(self, event):
        self._drag_start_root_x = event.x_root
        self.configure(border_color="#00ffcc")

    def _on_move_drag(self, event):
        dx = event.x_root - getattr(self, "_drag_start_root_x", event.x_root)
        if abs(dx) > 60:
            direction = 1 if dx > 0 else -1
            self.dock.shift_section(self, direction)
            self._drag_start_root_x = event.x_root

    def _on_move_release(self, event):
        self.configure(border_color="#2c3344")

    def _on_resize_h_press(self, event):
        self._res_start_x = event.x_root
        self._res_orig_w = self._cur_w

        self._pending_w: int = self._cur_w
        self._resize_h_job: str | None = None

    def _on_resize_h_drag(self, event):
        dx = event.x_root - getattr(self, "_res_start_x", event.x_root)
        self._pending_w = max(self.min_width, self._res_orig_w + dx)
        if self._resize_h_job is None:
            self._resize_h_job = self.after(25, self._apply_resize_h)

    def _apply_resize_h(self):
        self._resize_h_job = None
        if self.winfo_exists() and self._pending_w != self._cur_w:
            self._cur_w = self._pending_w
            self.configure(width=self._cur_w)

    def _on_resize_v_press(self, event):
        self._res_start_y = event.y_root
        self._res_orig_h = self._cur_h
        self._pending_h: int = self._cur_h
        self._resize_v_job: str | None = None

    def _on_resize_v_drag(self, event):
        dy = event.y_root - getattr(self, "_res_start_y", event.y_root)
        self._pending_h = max(self.min_height, self._res_orig_h + dy)
        if self._resize_v_job is None:
            self._resize_v_job = self.after(25, self._apply_resize_v)

    def _apply_resize_v(self):
        self._resize_v_job = None
        if self.winfo_exists() and self._pending_h != self._cur_h:
            self._cur_h = self._pending_h
            self.dock.set_all_heights(self._cur_h)


class ConsoleDockManager(ctk.CTkFrame):
    """Horizontal dock holding movable, edge-resizable studio console sections with zero dead space."""

    def __init__(self, master, default_height: int = 356, **kwargs):
        super().__init__(master, fg_color="#141414", height=default_height, **kwargs)
        self.sections: List[ResizableSectionWrapper] = []

    def create_section(
        self,
        title: str,
        default_width: int,
        default_height: int = 356,
        min_width: int = 160,
    ) -> ResizableSectionWrapper:
        wrapper = ResizableSectionWrapper(
            self,
            title=title,
            default_width=default_width,
            default_height=default_height,
            min_width=min_width,
        )
        self.sections.append(wrapper)
        self._repack_sections()
        return wrapper

    def shift_section(self, section: ResizableSectionWrapper, direction: int):
        if section not in self.sections:
            return
        idx = self.sections.index(section)
        new_idx = max(0, min(len(self.sections) - 1, idx + direction))
        if new_idx != idx:
            self.sections.pop(idx)
            self.sections.insert(new_idx, section)
            self._repack_sections()

    def set_all_heights(self, new_height: int):
        self.configure(height=new_height)
        for sec in self.sections:
            sec._cur_h = new_height
            sec.configure(height=new_height)

    def _repack_sections(self):
        for sec in self.sections:
            sec.pack_forget()
        for sec in self.sections:
            sec.pack(side="left", fill="y", padx=3, pady=2)