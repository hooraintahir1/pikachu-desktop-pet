# ⚡ Pikachu Desktop Pet

<p align="center">
  <strong>A tiny Pokémon with a BIG personality! 💛</strong>
  <br />
  Your desktop companion that listens to music, reacts to your scrolling, gets sleepy, takes naps, and even has a strict bedtime!
</p>

<p align="center">
  <img src="sprites/pikachu.png" width="180" alt="Pikachu Desktop Pet" />
</p>

<p align="center">
  <img src="https://img.shields.io/badge/Python-3.x-blue?logo=python&logoColor=white" />
  <img src="https://img.shields.io/badge/Platform-Windows-0078D6?logo=windows&logoColor=white" />
  <img src="https://img.shields.io/badge/Status-Developed-yellow" />
</p>

---

## ⚡ Meet Your Desktop's Newest Resident!

Pikachu isn't just sitting on your screen looking cute. He has his own routine, reactions, and sleeping schedule!

He responds to your activities, gets tired when ignored, and knows exactly when it's time to call it a day.

## 💛 Pikachu's Personality & Behaviors

| Situation | Pikachu's Reaction |
|---|---|
| 🎵 Spotify is playing | Pikachu starts bouncing along to your music! |
| 📱 You're scrolling Reels | Pikachu jumps into action and closes the Reels tab! |
| 👀 Nothing is happening | Pikachu stays idle, quietly hanging out on your desktop. |
| 🥱 Nobody interacts with him | He gradually gets sleepy and takes a nap. |
| 😴 After his nap | He falls into a deeper sleep. |
| 🌙 12 AM – 8 AM | It's bedtime! Pikachu sleeps and cannot be disturbed. |

## 💤 A Pikachu With a Sleep Schedule

Even Pikachu needs his beauty sleep!

His daily routine follows a special schedule:

- **12:00 AM – Bedtime:** Pikachu goes to sleep.
- **12:00 AM – 8:00 AM – Do Not Disturb:** No poking, no interruptions. Let him sleep!
- **8:00 AM – Wake-up time:** Pikachu is ready to return to desktop life.

And remember: you can interrupt his nap, but you cannot interrupt bedtime. ⚡

## ✨ Features

- 🎵 **Spotify Music Reactions:** Pikachu bounces when music is playing.
- 📱 **Reels Detection:** Detects Reels scrolling and reacts by jumping and closing the tab.
- 💤 **Idle & Nap System:** Pikachu gets sleepy when left alone.
- 😴 **Deep Sleep:** After napping, he transitions into sleep.
- 🌙 **Scheduled Bedtime:** Sleeps undisturbed between midnight and 8 AM.
- 🎨 **Animated Sprites:** Multiple Pikachu states and animations.
- 🔊 **Sound Effects:** Custom Pikachu sounds.
- 🚀 **Windows Startup Integration:** Option to launch Pikachu automatically.

## 🛠️ Built With

- Python
- PyQt6
- JavaScript
- HTML & JSON
- Windows media session integration
- Animated sprites and custom audio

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
├── sprites/
├── install_startup.py
├── media_watcher.py
├── pet.py
├── reels_server.py
├── requirements.txt
└── start_pet.bat
```

## 🚀 Getting Started

### Requirements
- Windows 10/11
- Python 3
- pip

### Installation

**1. Clone the repository**

```bash
git clone https://github.com/hooraintahir1/pikachu-desktop-pet.git
cd pikachu-desktop-pet
```

**2. Install dependencies**

```bash
python -m pip install -r requirements.txt
```

**3. Launch Pikachu**

```bash
python pet.py
```

### Enable Automatic Startup

```bash
python install_startup.py
```

To remove automatic startup:

```bash
python install_startup.py --remove
```

## 💡 The Idea Behind the Project

The goal was to create more than a traditional desktop application: a small interactive companion that becomes part of your everyday operating system (OS) experience.

By integrating with Windows OS features, monitoring media activity, detecting browser interactions, managing background processes, and following a scheduled sleep routine, Pikachu responds to what's happening on your computer in real time.

He dances when you're listening to music, jumps into action when you're scrolling Reels, naps when you're ignoring him, and absolutely refuses to wake up before 8 AM.

**He's cute. He's energetic. He's also very serious about his bedtime.** 💛

---

<p align="center">
  Made with 💛, Python, and a little electricity ⚡
  <br />
  ⭐ Star this repository if Pikachu made you smile!
</p>
