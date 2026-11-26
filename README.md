# ⚡ Pikachu Desktop Pet

<p align="center">
  <strong>Your favorite Pokémon, right on your desktop!</strong>
  <br />
  A tiny electric companion that brings personality, animations, and a little Pikachu magic to your everyday computer experience. 💛
</p>

<p align="center">
  <img src="sprites/pikachu.png" width="180" alt="Pikachu Desktop Pet" />
</p>

<p align="center">
  <img src="https://img.shields.io/badge/Python-3.x-blue?logo=python&logoColor=white" />
  <img src="https://img.shields.io/badge/Platform-Windows-0078D6?logo=windows&logoColor=white" />
  <img src="https://img.shields.io/badge/GUI-PyQt6-41CD52" />
  <img src="https://img.shields.io/badge/Status-Developed-yellow" />
</p>

---

## ✨ Meet Your New Desktop Companion

Ever wished your desktop had a little more personality?

**Pikachu Desktop Pet** brings an animated Pikachu to your Windows desktop. Instead of being just another application, Pikachu is a little companion that stays around while you work, study, browse, or listen to music.

With animated sprites, sound effects, media awareness, and a browser extension, this project combines desktop automation with a fun interactive experience.

## ⚡ Features

| Feature | Description |
|---|---|
| ⚡ Animated Pikachu | Enjoy different sprite animations and expressions. |
| 🎵 Sound Effects | Pikachu sounds bring your desktop companion to life. |
| 🎧 Media Awareness | Detects Windows media playback, including Spotify sessions. |
| 🌐 Browser Extension | Includes a companion browser extension. |
| 🚀 Auto Startup | Optionally launch Pikachu automatically when Windows starts. |
| 💤 Multiple States | Includes different visual states such as happy, sleeping, and running. |

## 🖥️ Tech Stack

- **Python** – Core application logic
- **PyQt6** – Desktop interface and rendering
- **Pillow** – Image and sprite handling
- **Windows Runtime (WinRT)** – Media session detection
- **JavaScript** – Browser extension functionality
- **HTML & JSON** – Browser extension structure

## 📁 Project Structure

```text
pikachu-desktop-pet/
│
├── pikachu-extension/
│   ├── background.js
│   ├── content.js
│   └── manifest.json
│
├── sound/
│   ├── pika-pika.mp3
│   └── pikachu.mp3
│
├── sprites/
│   ├── happy.png
│   ├── nap.png
│   ├── napPikachu.jpg
│   ├── pikachu.png
│   ├── running.gif
│   └── sleepingP.png
│
├── install_startup.py
├── media_watcher.py
├── pet.py
├── reels_server.py
├── requirements.txt
└── start_pet.bat
```

## 🛠️ Getting Started

### Requirements

- Windows 10/11
- Python 3
- pip

### 1. Clone the repository

```bash
git clone https://github.com/hooraintahir1/pikachu-desktop-pet.git
```

### 2. Enter the project directory

```bash
cd pikachu-desktop-pet
```

### 3. Install dependencies

```bash
python -m pip install -r requirements.txt
```

### 4. Launch Pikachu

```bash
python pet.py
```

And that's it! Your desktop companion is ready. ⚡

## 🚀 Launch Pikachu Automatically

Want Pikachu to greet you whenever you log in to Windows?

Run:

```bash
python install_startup.py
```

To disable automatic startup later:

```bash
python install_startup.py --remove
```

## 🎨 What's Inside?

The project includes several sprite assets and animations:

- Happy Pikachu
- Sleeping Pikachu
- Running Pikachu
- Animated GIF assets
- Custom Pikachu sound effects

## 💡 Why This Project?

This project was built to explore how Python can be used beyond traditional command-line applications.

It brings together desktop GUI development, image animation, background processes, Windows media integration, and browser extension development in one playful project.

Because sometimes, your desktop needs a little more electricity. ⚡

---

<p align="center">
  <strong>Made with 💛 and a little electricity ⚡</strong>
  <br />
  <sub>Thanks for stopping by! Give the repository a ⭐ if you like the project.</sub>
</p>
