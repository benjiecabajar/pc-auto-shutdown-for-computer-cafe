# 🖥️ AutoShutdown - Smart Shutdown for Computer Cafes

AutoShutdown is a Python-based application designed to automatically shut down a computer after a set period of inactivity. It’s ideal for computer cafes, schools, or shared PCs where managing idle time is important.  

---

## 🔹 Features
- **Automatic Shutdown**: Set a timeout after which the computer shuts down automatically.  
- **Inactivity Detection**: Tracks mouse and keyboard activity globally, even outside the app window.  
- **Custom Message**: Display a personalized message to users before shutdown.  
- **PIN Protection**: Protect settings with a 4-digit PIN.  
- **Noise Prevention (Optional)**: Detects loud noise and warns users (requires `sounddevice` and `numpy`).  
- **Start with Windows**: Option to launch app automatically when Windows starts.  
- **Update & Feedback Links**: Quick access to GitHub releases and developer contact.  

---

## 🔹 Installation

Download `AutoShutdown-1.6-Setup.exe` from the releases page and run it. The installer adds
AutoShutdown to the Windows Start Menu, offers to create a desktop shortcut, and enables
automatic startup by default. The startup option can be changed during installation or from
the app's **Start with Windows** switch.

To rebuild the installer from source, run:

```powershell
.\build_setup.ps1
```

This requires the project virtual environment, PyInstaller, and Inno Setup 6 or 7. The generated
installer is written to `release\AutoShutdown-1.6-Setup.exe`.
