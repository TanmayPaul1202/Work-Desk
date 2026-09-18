<p align="center">
  <img src="docs/thumbnail.png" alt="Task Management System" width="860">
</p>

# 📋 Task Management System

A modern, full-stack **Task Management System** built with **Django**. It ships
with drag-and-drop Kanban boards, live analytics dashboards, a built-in AI
assistant (no API key required), and a distinct, colorful theme for every user
role. The whole UI is custom-built (Bootstrap 5 + Font Awesome + Chart.js) — it
does **not** use the default Django admin templates for the app experience.

---

## ✨ Features

- **🎨 Role-based themes + unique dashboards** — Administrators (crimson/amber),
  Project Managers (violet/blue) and Team Members (teal/green) each get their own
  color scheme **and a completely different dashboard**:
  - **Admin** → system control center: users-by-role, recent users, global health.
  - **Manager** → team performance leaderboard, workload balancing, project health.
  - **Member** → personal focus: completion ring, my active tasks, my deadlines.
- **🔑 Real permissions** — Only Admins/Managers can create projects and create &
  assign tasks. Members (employees) work on assigned tasks, update status on the
  board, upload **files & notes**, and comment — but cannot create/edit tasks.
- **📎 File & note attachments** — Members submit work (files or text notes) on a
  task; everyone can review and comment.
- **🗂️ Kanban boards** — Real drag-and-drop between *To Do → In Progress →
  Review → Done* (SortableJS), with instant AJAX persistence.
- **📊 Live analytics** — Completion trend, status doughnut, priority bar,
  category polar chart and team workload (Chart.js), all fed by seeded data.
- **🤖 Built-in AI assistant (no API key)** — A local, rule-based engine that:
  - Suggests **priority** from wording + deadline
  - Auto-detects **category** (Frontend, Backend, Database, …)
  - Estimates **effort** in hours
  - Parses **natural-language dates** ("tomorrow", "next friday", "in 3 days")
  - Generates a **daily standup** and **workload balancing** advice
- **👥 Projects, tasks, comments & activity feed** with role-based visibility.
- **🔐 Custom authentication** — Sign up, log in, profile management, custom
  `User` model with roles, avatars and accent colors.
- **🧭 Public site with navbar** — Landing page, Features, About Us, Login and
  Sign Up — separate from the authenticated app shell.
- **📱 Fully responsive** — Works cleanly on desktop, tablet and mobile.
- **🖼️ Icon & image rich** — Font Awesome icons everywhere, gradient hero,
  auto-generated avatars (DiceBear), colorful cards and empty states.

---

## 🛠️ Tech Stack

| Layer      | Technology                                   |
|------------|----------------------------------------------|
| Backend    | Django 5.2 (Python 3.12+)                     |
| Database   | SQLite (default, zero-config)                 |
| Frontend   | Bootstrap 5.3, Font Awesome 6.5, Google Fonts |
| Charts     | Chart.js 4                                    |
| Drag & drop| SortableJS                                    |
| Images     | Pillow (avatar uploads)                        |

---

## 🚀 Getting Started

### 1. Prerequisites
- **Python 3.12+** installed
- (Recommended) a virtual environment

### 2. Set up the environment

**Windows (PowerShell):**
```powershell
# from the project root
python -m venv venv
.\venv\Scripts\Activate.ps1
pip install -r requirements.txt
```

**macOS / Linux:**
```bash
python3 -m venv venv
source venv/bin/activate
pip install -r requirements.txt
```

### 3. Set up the database
```bash
python manage.py migrate
```

### 4. Seed demo data (recommended)
This fills the app with privacy-safe demo users, projects, ~70 tasks, comments
and activity so every chart and board looks great instantly:
```bash
python manage.py seed_demo
```

### 5. Run the development server
```bash
python manage.py runserver
```

Now open **http://127.0.0.1:8000/** 🎉

---

## 🔑 Demo Accounts

After running `seed_demo`, log in with any of these (all use the same password):

| Username  | Password    | Role              | Theme            |
|-----------|-------------|-------------------|------------------|
| `admin`   | `demo12345` | Administrator     | Crimson / Amber  |
| `manager` | `demo12345` | Project Manager   | Violet / Blue    |
| `member`  | `demo12345` | Team Member       | Teal / Green     |

> On the login page you can **click a demo account to auto-fill** the form.

The **Admin Panel** (Django admin) is available at `/django-admin/` for the
`admin` user.

---

## 🔒 Privacy & Safety of Demo Data

All seeded data is **fictional and privacy-safe** — every account uses an
`@example.com` email address and the placeholder phone number `0000000000`.
No real personal identity is ever exposed, which keeps demo videos safe to
publish.

To re-seed at any time (this clears previous demo data first):
```bash
python manage.py seed_demo          # reset + seed
python manage.py seed_demo --keep   # add without clearing
```

---

## 📁 Project Structure

```
TaskManagementSystem/
├── config/            # Django project settings & root URLs
├── accounts/          # Custom User, auth, profiles, roles, seed_demo command
├── tasks/             # Projects, Tasks, Comments, Activity, Kanban board
├── dashboard/         # Analytics dashboard (charts & KPIs)
├── ai_assistant/      # Local rule-based AI engine (no API key)
├── templates/         # All HTML (base, public site, app shell, pages)
├── static/            # CSS design system, JS (board, charts, app)
├── manage.py
├── requirements.txt
└── README.md
```

---

## 🧠 How the AI Works (No API Key)

The assistant lives in `ai_assistant/engine.py`. It uses keyword dictionaries,
date math and simple scoring — everything runs **locally and offline**, so
there are no external API calls, keys or costs. Try it live on the
**AI Assistant** page or while creating a task (suggestions appear as you type).

---

## 🎥 Tips for Recording a Demo

1. Run `seed_demo`, then log in as **manager** to show projects + analytics.
2. Open a project board and **drag a card** across columns (auto-saves).
3. Create a task and watch the **AI suggestions** update as you type.
4. Log in as **admin** vs **member** to show the **theme switch** per role.
5. Visit **AI Assistant** to demo the standup + workload balancing.

---

## 📑 Project Report

A detailed **59-page project report** (with system architecture, DFDs, ER,
class, sequence, activity & deployment diagrams, database design, testing and
more) is included at:

```
report/Task_Management_System_Project_Report.docx
```

---

## 📄 License

Free to use for learning and your own projects. Built with ❤️ by Tanmay Paul
