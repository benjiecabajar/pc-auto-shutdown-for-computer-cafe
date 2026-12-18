from tkinter import BooleanVar, messagebox
from customtkinter import *
import os
import time
import json
import sys
import queue
import threading
import webbrowser
import requests
from pynput import mouse, keyboard

try:
    import sounddevice as sd
    import numpy as np
except ImportError:
    sd = None
    np = None

# store config in AppData to avoid permission issues
CONFIG_FILE = os.path.join(os.getenv("APPDATA", ""), "AutoShutdown", "autoshuwdown_config.json")
os.makedirs(os.path.dirname(CONFIG_FILE), exist_ok=True)

message_storage = {"default": "Welcome! Thank you for using Auto Shutdown. You can change this message in the settings anytime. The Default PIN is 0000"}
pin_storage = {"main": "0000"}
time_storage = {"shutdown": 20}
startup_state = {"enabled": False}
noise_detector_state = {"enabled": False}

VERSION = "1.6"
window_width, window_height = 460, 320

FONT = "Segoe UI"
BG, CARD, CARD_HOVER = "#1e1f22", "#2b2d31", "#3a3d43"
TEXT, MUTED = "#f2f3f5", "#9a9da5"
GREEN, GREEN_HOVER, RED = "#28a745", "#218838", "#e5484d"


def get_startup_shortcut_path():
    appdata = os.environ.get("APPDATA")
    if not appdata:
        return None
    return os.path.join(
        appdata,
        r"Microsoft\Windows\Start Menu\Programs\Startup",
        "AutoShutdown.lnk"
    )


class AutoShutdownApp:
    def __init__(self, ui):
        self.ui = ui
        self._settings_lock = threading.Lock()
        self._ui_queue = queue.Queue()
        self.ui.after(50, self._process_ui_queue)
        self.load_settings()

        self.center_window(window_width, window_height)
        self.ui.title("AutoShutdown")
        self.ui.attributes("-alpha", 0.96)
        self.ui.overrideredirect(True)
        self.ui.resizable(0, 0)
        self.ui.configure(fg_color=BG)
        self.ui.protocol("WM_DELETE_WINDOW", self.prevent_closing_app)
        self.info_text = message_storage["default"]
        self.shutdown_time_ms = time_storage["shutdown"] * 60 * 1000
        self.last_activity_time = time.time()
        self.noise_prevention_active = False

        self.create_main_ui()
        self.login_ui()
        self.settings_ui()
        self.login_countdown_after_id = None
        self.current_frame = None
        self.show_frame(self.main_frame)

        self.drag_data = {'x': 0, 'y': 0}
        self.ui.bind("<ButtonPress-1>", self.start_drag)
        self.ui.bind("<B1-Motion>", self.do_drag)

        # restore the saved noise alert setting
        if noise_detector_state["enabled"]:
            self.ui.after(500, self.toggle_noise_prevention)

        self.start_listeners()

    # ---------- activity tracking ----------
    def start_listeners(self):
        self.mouse_listener = mouse.Listener(
            on_move=lambda *a: self.update_activity_time(),
            on_click=lambda *a: self.update_activity_time(),
            on_scroll=lambda *a: self.update_activity_time()
        )
        self.keyboard_listener = keyboard.Listener(
            on_press=lambda *a: self.update_activity_time()
        )
        self.mouse_listener.start()
        self.keyboard_listener.start()
        self.check_if_active()

    def update_activity_time(self):
        now = time.time()
        if now - self.last_activity_time > 0.5:
            self.last_activity_time = now
            self.update_time_label()

    def update_time_label(self):
        remaining = self.shutdown_time_ms - (time.time() - self.last_activity_time) * 1000
        minutes, seconds = divmod(max(0, int(remaining // 1000)), 60)
        color = RED if remaining <= 60000 else GREEN
        self.time_label.configure(text=f"{minutes:02}:{seconds:02}", text_color=color)
        self.progress.configure(progress_color=color)
        self.progress.set(max(0, min(1, remaining / self.shutdown_time_ms)))

    def check_if_active(self):
        if (time.time() - self.last_activity_time) * 1000 > self.shutdown_time_ms:
            self.shutdown_computer()
        else:
            self.update_time_label()
            self.ui.after(1000, self.check_if_active)

    def shutdown_computer(self):
        os.system("shutdown /s /t 1")

    # ---------- settings file ----------
    def load_settings(self):
        try:
            if os.path.exists(CONFIG_FILE):
                with open(CONFIG_FILE, 'r') as f:
                    config = json.load(f)
                pin_storage["main"] = config.get("pin", "0000")
                message_storage["default"] = config.get("message", message_storage["default"])
                time_storage["shutdown"] = config.get("timeout", 20)
                startup_state["enabled"] = config.get("startup_enabled", False)
                noise_detector_state["enabled"] = config.get("noise_detector_enabled", False)
        except Exception as e:
            print(f"Error loading config: {e}")
        finally:
            if os.name == "nt":
                shortcut_path = get_startup_shortcut_path()
                startup_state["enabled"] = bool(
                    shortcut_path and os.path.exists(shortcut_path)
                )

    def save_settings(self, startup_enabled=None):
        with self._settings_lock:
            try:
                config = {
                    "pin": pin_storage["main"],
                    "message": message_storage["default"],
                    "timeout": time_storage["shutdown"],
                    "startup_enabled": startup_state["enabled"] if startup_enabled is None else startup_enabled,
                    "noise_detector_enabled": self.noise_prevention_active
                }
                # a hidden file can't be opened for writing on Windows
                if os.name == 'nt' and os.path.exists(CONFIG_FILE):
                    os.system(f'attrib -h "{CONFIG_FILE}"')
                with open(CONFIG_FILE, 'w') as f:
                    json.dump(config, f, indent=4)
                if os.name == 'nt':
                    os.system(f'attrib +h "{CONFIG_FILE}"')
                return True
            except Exception as e:
                print(f"Error saving config: {e}")
                return False

    def _process_ui_queue(self):
        try:
            while True:
                callback, args = self._ui_queue.get_nowait()
                callback(*args)
        except queue.Empty:
            pass
        self.ui.after(50, self._process_ui_queue)

    def _queue_ui_callback(self, callback, *args):
        self._ui_queue.put((callback, args))

    # ---------- window ----------
    def center_window(self, width, height):
        x = (self.ui.winfo_screenwidth() - width) // 2
        y = (self.ui.winfo_screenheight() - height) // 2
        self.ui.geometry(f"{width}x{height}+{x}+{y}")

    def show_frame(self, frame):
        self.cancel_login_countdown()
        for f in (self.main_frame, self.login_frame, self.settings_frame):
            f.pack_forget()
        frame.pack(fill="both", expand=True)
        self.current_frame = frame
        if frame is self.login_frame:
            self.start_login_countdown()
        elif frame is self.main_frame:
            self.pin_input.delete(0, "end")
            self.ui.focus_force()

    def cancel_login_countdown(self):
        if self.login_countdown_after_id is not None:
            self.ui.after_cancel(self.login_countdown_after_id)
            self.login_countdown_after_id = None

    def start_login_countdown(self):
        self.login_seconds_remaining = 10
        self.login_countdown_label.configure(
            text=f"Returning to main screen in {self.login_seconds_remaining} seconds"
        )
        self.login_countdown_after_id = self.ui.after(1000, self.update_login_countdown)

    def update_login_countdown(self):
        self.login_countdown_after_id = None
        if self.current_frame is not self.login_frame:
            return

        self.login_seconds_remaining -= 1
        if self.login_seconds_remaining <= 0:
            self.show_frame(self.main_frame)
            return

        self.login_countdown_label.configure(
            text=f"Returning to main screen in {self.login_seconds_remaining} seconds"
        )
        self.login_countdown_after_id = self.ui.after(1000, self.update_login_countdown)

    def start_drag(self, event):
        self.drag_data = {'x': event.x, 'y': event.y}

    def do_drag(self, event):
        x = self.ui.winfo_x() + event.x - self.drag_data['x']
        y = self.ui.winfo_y() + event.y - self.drag_data['y']
        self.ui.geometry(f"+{x}+{y}")

    def prevent_closing_app(self):
        messagebox.showinfo("You can't close this window!", "In Bisaya: Dili nimo pwede ma close salamat!")

    def end_program(self):
        try:
            self.mouse_listener.stop()
            self.keyboard_listener.stop()
        except Exception:
            pass
        self.ui.destroy()

    # ---------- UI ----------
    def make_button(self, parent, text, command, primary=False, **kw):
        kw.setdefault("height", 32)
        return CTkButton(parent, text=text, command=command, font=(FONT, 13, "bold"),
                         corner_radius=8, text_color=TEXT,
                         fg_color=GREEN if primary else CARD,
                         hover_color=GREEN_HOVER if primary else CARD_HOVER, **kw)

    def make_label(self, parent, text="", size=13, color=TEXT, weight="normal", **kw):
        return CTkLabel(parent, text=text, font=(FONT, size, weight), text_color=color, **kw)

    def create_main_ui(self):
        self.main_frame = CTkFrame(self.ui, fg_color=BG, corner_radius=0)

        header = CTkFrame(self.main_frame, fg_color="transparent")
        header.pack(fill="x", padx=20, pady=(14, 0))
        self.make_label(header, "AutoShutdown", 14, weight="bold").pack(side="left")
        self.make_button(header, "Settings", lambda: self.show_frame(self.login_frame),
                         width=80, height=28).pack(side="right")

        self.time_label = self.make_label(self.main_frame, "--:--", 64, GREEN, "bold")
        self.time_label.pack(pady=(8, 0))
        self.make_label(self.main_frame, "until this PC shuts down", color=MUTED).pack()

        self.progress = CTkProgressBar(self.main_frame, height=6, fg_color=CARD, progress_color=GREEN)
        self.progress.pack(fill="x", padx=40, pady=(10, 14))

        card = CTkFrame(self.main_frame, fg_color=CARD, corner_radius=10, height=80)
        card.pack(fill="x", padx=20)
        card.pack_propagate(False)
        self.info_label = self.make_label(card, self.info_text, wraplength=390)
        self.info_label.pack(expand=True, padx=12)

        self.make_label(self.main_frame, f"v{VERSION}, developed by Benjie Cabajar",
                        11, MUTED).pack(side="bottom", pady=6)

    def login_ui(self):
        self.login_frame = CTkFrame(self.ui, fg_color=BG, corner_radius=0)
        self.make_label(self.login_frame, "Enter your PIN", 20, weight="bold").pack(pady=(80, 12))
        self.pin_input = CTkEntry(self.login_frame, font=(FONT, 18), width=220, height=40,
                                  justify="center", show="•", fg_color=CARD, border_width=0)
        self.pin_input.pack()
        self.pin_input.bind("<Return>", lambda event: self.check_pin())
        self.login_countdown_label = self.make_label(
            self.login_frame, "Returning to main screen in 10 seconds", 11, MUTED
        )
        self.login_countdown_label.pack(pady=(8, 0))

        row = CTkFrame(self.login_frame, fg_color="transparent")
        row.pack(pady=16)
        self.make_button(row, "Back", lambda: self.show_frame(self.main_frame), width=106).pack(side="left", padx=4)
        self.make_button(row, "Unlock", self.check_pin, True, width=106).pack(side="left", padx=4)

    def check_pin(self):
        entered = self.pin_input.get()
        self.pin_input.delete(0, "end")
        if entered == pin_storage["main"]:
            self.show_frame(self.settings_frame)
        else:
            messagebox.showerror("Smart Shutdown", "Invalid PIN.")

    def settings_ui(self):
        self.settings_frame = f = CTkFrame(self.ui, fg_color=BG, corner_radius=0)
        f.grid_columnconfigure((0, 1), weight=1, uniform="col")

        header = CTkFrame(f, fg_color="transparent")
        header.grid(row=0, column=0, columnspan=2, sticky="ew", padx=20, pady=(14, 8))
        self.make_label(header, "Settings", 18, weight="bold").pack(side="left")
        self.make_button(header, "Exit app", self.end_program, width=80, height=28).pack(side="right")

        def field(column, title, value, **kw):
            self.make_label(f, title, 12, MUTED).grid(row=1, column=column, sticky="w", padx=20)
            entry = CTkEntry(f, font=(FONT, 14), fg_color=CARD, border_width=0, **kw)
            entry.insert(0, value)
            entry.grid(row=2, column=column, sticky="ew", padx=20)
            return entry

        self.entry_newpin = field(0, "PIN (4 digits)", pin_storage["main"], show="•")
        self.entry_newtime = field(1, "Shut down after (minutes)", str(time_storage["shutdown"]))

        self.make_label(f, "Message on main screen", 12, MUTED).grid(
            row=3, column=0, columnspan=2, sticky="w", padx=20, pady=(8, 0))
        self.new_info_label = CTkTextbox(f, font=(FONT, 13), height=60, fg_color=CARD,
                                         text_color=TEXT, wrap="word")
        self.new_info_label.grid(row=4, column=0, columnspan=2, sticky="ew", padx=20)
        self.new_info_label.insert("1.0", message_storage["default"])

        self.startup_var = BooleanVar(value=startup_state["enabled"])
        self.startup_switch = CTkSwitch(
            f, text="Start with Windows", variable=self.startup_var, font=(FONT, 13),
            text_color=TEXT, progress_color=GREEN, command=self.toggle_startup
        )
        self.startup_switch.grid(row=5, column=0, sticky="w", padx=20, pady=12)

        noise = CTkFrame(f, fg_color="transparent")
        noise.grid(row=5, column=1, sticky="e", padx=20)
        self.make_label(noise, "Noise alert").pack(side="left", padx=8)
        self.prevention_button = self.make_button(noise, "OFF", self.toggle_noise_prevention,
                                                  width=56, height=28)
        self.prevention_button.pack(side="left")

        row = CTkFrame(f, fg_color="transparent")
        row.grid(row=6, column=0, columnspan=2, sticky="ew", padx=20)
        self.make_button(row, "Back", lambda: self.show_frame(self.main_frame), width=70).pack(side="left")
        self.save_button = self.make_button(row, "Save changes", self.save_form, True, width=120)
        self.save_button.pack(side="right")
        self.make_button(row, "Check updates", self.check_updates, width=110).pack(side="right", padx=8)
        self.make_button(row, "Feedback", lambda: webbrowser.open("https://www.facebook.com/bnje.23"),
                         width=80).pack(side="right")

    def save_form(self):
        new_pin = self.entry_newpin.get()
        new_info = self.new_info_label.get("1.0", "end").strip()
        time_value = self.entry_newtime.get()

        if not all([new_pin, new_info, time_value]):
            messagebox.showerror("Error", "All fields must be filled out")
            return
        if not (new_pin.isdigit() and len(new_pin) == 4):
            messagebox.showerror("Error", "PIN must be 4 digits")
            return
        if not time_value.isdecimal() or int(time_value) <= 0:
            messagebox.showerror("Error", "Minutes must be a whole number above 0")
            return

        self.save_button.configure(text="Saving...", state="disabled")
        self.ui.after(100, lambda: self._save_form(new_pin, new_info, int(time_value)))

    def _save_form(self, new_pin, new_info, minutes):
        pin_storage["main"] = new_pin
        message_storage["default"] = self.info_text = new_info
        time_storage["shutdown"] = minutes
        self.shutdown_time_ms = minutes * 60 * 1000
        threading.Thread(
            target=self._save_form_worker,
            args=(new_info,),
            daemon=True
        ).start()

    def _save_form_worker(self, new_info):
        success = self.save_settings()
        self._queue_ui_callback(self._finish_save, success, new_info)

    def _finish_save(self, success, new_info):
        self.info_label.configure(text=new_info)
        self.save_button.configure(text="Save changes", state="normal")
        if not success:
            messagebox.showerror("Save Error", "Failed to save settings.")
            return
        self.show_frame(self.main_frame)
        messagebox.showinfo("Success", "Settings saved")

    def check_updates(self):
        repo = "benjiecabajar/pc-auto-shutdown-for-computer-cafe"
        try:
            response = requests.get(f"https://api.github.com/repos/{repo}/releases/latest", timeout=5)
            if response.status_code != 200:
                messagebox.showwarning("Update Check Failed", "Could not reach GitHub.")
                return
            release = response.json()
            latest = release.get("tag_name", "")
            if latest and latest != VERSION:
                if messagebox.askyesno("Update Available",
                                       f"A new version ({latest}) is available!\n\nDo you want to download it?"):
                    webbrowser.open(release.get("html_url", f"https://github.com/{repo}"))
            else:
                messagebox.showinfo("Update", "Your system is up to date!")
        except Exception as e:
            messagebox.showerror("Error", f"Update check failed:\n{e}")

    # ---------- noise alert ----------
    def set_noise_button(self, on):
        self.noise_prevention_active = on
        self.prevention_button.configure(text="ON" if on else "OFF",
                                         fg_color=GREEN if on else CARD,
                                         hover_color=GREEN_HOVER if on else CARD_HOVER)

    def toggle_noise_prevention(self):
        self.set_noise_button(not self.noise_prevention_active)
        if self.noise_prevention_active:
            if sd is None or np is None:
                messagebox.showerror("Missing Dependency", "Run: pip install sounddevice numpy")
                self.set_noise_button(False)
            else:
                self._noise_monitor_loop()
        self.save_settings()

    def _noise_monitor_loop(self):
        if not self.noise_prevention_active:
            return
        try:
            recording = sd.rec(44100, samplerate=44100, channels=1, dtype='float64')
            sd.wait()
            if np.max(np.abs(recording)) > 0.03:
                messagebox.showwarning("Noise Detected", "Loud noise detected! Please keep silence.")
        except Exception as e:
            messagebox.showerror("Error", f"Microphone error: {e}")
            self.set_noise_button(False)
            return
        self.ui.after(1200, self._noise_monitor_loop)

    # ---------- start with Windows ----------
    def toggle_startup(self):
        desired = self.startup_var.get()
        self.startup_switch.configure(
            text="Activating..." if desired else "Deactivating...",
            state="disabled"
        )
        self.ui.after(100, self._toggle_startup)

    def _toggle_startup(self):
        desired = self.startup_var.get()
        threading.Thread(
            target=self._toggle_startup_worker,
            args=(desired,),
            daemon=True
        ).start()

    def _toggle_startup_worker(self, desired):
        if os.name != 'nt':
            self._queue_ui_callback(
                self._finish_startup,
                False,
                "Unsupported",
                "Startup integration is only supported on Windows."
            )
            return
        try:
            import pythoncom
            from win32com.client import Dispatch
        except ImportError:
            self._queue_ui_callback(
                self._finish_startup,
                False,
                "Missing Dependency",
                "Run: pip install pywin32"
            )
            return

        previous_startup_enabled = startup_state["enabled"]
        try:
            pythoncom.CoInitialize()
            try:
                shortcut_path = get_startup_shortcut_path()
                if not shortcut_path:
                    raise OSError("APPDATA is unavailable.")
                os.makedirs(os.path.dirname(shortcut_path), exist_ok=True)
                script_path = os.path.abspath(sys.argv[0])

                if desired:
                    shortcut = Dispatch('WScript.Shell').CreateShortCut(shortcut_path)
                    if script_path.lower().endswith(".py"):
                        shortcut.Targetpath = sys.executable
                        shortcut.Arguments = f'"{script_path}"'
                        shortcut.IconLocation = sys.executable
                    else:
                        shortcut.Targetpath = script_path
                        shortcut.IconLocation = script_path
                    shortcut.WorkingDirectory = os.path.dirname(script_path)
                    shortcut.save()
                else:
                    if os.path.exists(shortcut_path):
                        os.remove(shortcut_path)
                startup_state["enabled"] = desired
                if not self.save_settings(startup_enabled=desired):
                    raise OSError("Failed to save startup setting.")
            finally:
                pythoncom.CoUninitialize()
        except Exception as e:
            startup_state["enabled"] = previous_startup_enabled
            self._queue_ui_callback(
                self._finish_startup,
                False,
                "Startup Error",
                f"Failed to update startup shortcut: {e}"
            )
            return

        message = "App will start with Windows." if desired else "App will NOT start with Windows."
        self._queue_ui_callback(self._finish_startup, True, "Startup", message)

    def _finish_startup(self, success, title, message):
        self.startup_switch.configure(text="Start with Windows", state="normal")
        if success:
            startup_state["enabled"] = self.startup_var.get()
            messagebox.showinfo(title, message)
        else:
            self.startup_var.set(startup_state["enabled"])
            if title == "Unsupported":
                messagebox.showwarning(title, message)
            else:
                messagebox.showerror(title, message)


if __name__ == "__main__":
    set_appearance_mode("dark")
    ui = CTk()
    app = AutoShutdownApp(ui)
    ui.mainloop()