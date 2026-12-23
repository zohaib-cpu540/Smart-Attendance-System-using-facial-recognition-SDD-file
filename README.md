# Face Recognition Attendance System

A Django-based attendance management system that uses real-time face recognition to automatically identify and mark student attendance via webcam.

---

## Desktop App (Tkinter)

Double-click `run_app.bat`, or run:

```
venv\Scripts\python run_tkinter.py
```

Works with 64-bit Python 3.10 to 3.14. The first run of `run_app.bat` creates `venv` and installs the libraries (no Visual Studio Build Tools needed).
No web server is used. Face recognition runs from the same `attendance/face_utils.py`, and the desktop app
shares `db.sqlite3` and `media/` with the web app.

Create a login account by double-clicking `create_account.bat`.

| File | Purpose |
|------|---------|
| `tk_app/app.py` | Windows and pages |
| `tk_app/services.py` | Logic from `attendance/views.py`, without HTTP |
| `tk_app/camera.py` | Webcam reader thread |
| `tk_app/widgets.py` | Theme and reusable widgets |

---

## Features

- **Face Registration** - Register students by capturing face images via webcam or uploading photos
- **Real-Time Attendance** - Automatically detect and mark attendance using live webcam feed
- **Dashboard** - View daily statistics (Present/Late/Absent) with a 7-day attendance trend chart
- **Attendance History** - Browse and filter attendance records with date range support
- **Export Reports** - Download attendance data as CSV or PDF
- **Calendar View** - Visual calendar showing attendance events color-coded by status
- **Student Management** - Full CRUD operations, activate/deactivate students
- **Authentication** - Secure login system to protect all features
- **Dark Theme UI** - Modern glassmorphism design with responsive sidebar navigation

---

## Tech Stack

| Component | Technology |
|-----------|-----------|
| Backend | Django 5.0+ (Python) |
| Face Recognition | face-recognition library (dlib) |
| Image Processing | OpenCV, Pillow |
| Database | SQLite3 |
| Frontend | Bootstrap 5.3, Chart.js, FullCalendar |
| PDF Export | ReportLab |
| Camera | WebRTC (browser-based) |

---

## Prerequisites

- Python 3.9 or higher (Python 3.11 recommended)
- Webcam (built-in or external) for face detection
- Windows / macOS / Linux
- Visual Studio Build Tools (Windows only - required for dlib compilation)

---

## Installation Guide (Step by Step)

### Step 1: Install Python

**Windows:**
1. Go to [python.org/downloads](https://www.python.org/downloads/)
2. Download Python 3.11 (recommended) or any version >= 3.9
3. Run the installer
4. **IMPORTANT:** Check the box that says **"Add Python to PATH"** before clicking Install
5. Click "Install Now"
6. Verify installation by opening Command Prompt and typing:
   ```
   python --version
   ```

**macOS:**
```bash
brew install python@3.11
```

**Linux (Ubuntu/Debian):**
```bash
sudo apt update
sudo apt install python3.11 python3.11-venv python3-pip
```

---

### Step 2: Install Visual Studio Build Tools (Windows Only)

The `dlib` library requires C++ compilation tools on Windows:

1. Download [Visual Studio Build Tools](https://visualstudio.microsoft.com/visual-cpp-build-tools/)
2. Run the installer
3. Select **"Desktop development with C++"** workload
4. Click Install and wait for completion
5. Restart your computer

> **Note:** On macOS/Linux, install CMake instead: `brew install cmake` or `sudo apt install cmake`

---

### Step 3: Clone or Download the Project

```bash
# If using Git
git clone <repository-url>
cd "Face Detection attendance System/facerecognitionsystem"

# Or extract the downloaded ZIP and navigate to the project folder
cd path/to/facerecognitionsystem
```

---

### Step 4: Create a Virtual Environment

```bash
# Create virtual environment
python -m venv venv

# Activate virtual environment
# Windows (Command Prompt):
venv\Scripts\activate

# Windows (PowerShell):
venv\Scripts\Activate.ps1

# macOS / Linux:
source venv/bin/activate
```

You should see `(venv)` at the beginning of your command line, indicating the virtual environment is active.

---

### Step 5: Install Dependencies

```bash
pip install --upgrade pip
pip install -r requirements.txt
```

> **Troubleshooting:** If `face-recognition` or `dlib` fails to install:
> - Ensure Visual Studio Build Tools are installed (Windows)
> - Try: `pip install dlib-bin` first, then `pip install face-recognition`
> - On Linux, install: `sudo apt install build-essential cmake libboost-all-dev`

---

### Step 6: Apply Database Migrations

```bash
python manage.py migrate
```

This creates the SQLite database and sets up all required tables.

---

### Step 7: Create an Admin/Superuser Account

```bash
python manage.py createsuperuser
```

Follow the prompts to enter:
- Username
- Email (optional)
- Password

This account is used to log into the system.

---

### Step 8: Run the Development Server

```bash
python manage.py runserver
```

The server will start at: **http://127.0.0.1:8000**

---

## How to Use

### 1. Log In
- Open your browser and go to `http://127.0.0.1:8000`
- Enter the superuser credentials you created in Step 7

### 2. Register a Student
- Click **"Register Student"** in the sidebar
- Fill in the student's name, ID, and email
- Use the webcam to capture their face photo (or upload an image)
- Click **Register** - the system will extract and store the face encoding

### 3. Mark Attendance
- Click **"Mark Attendance"** in the sidebar
- Click **"Start Session"** to activate the webcam
- The system automatically scans faces every 2 seconds
- When a registered face is detected, attendance is marked automatically
- A success popup shows the student's name and confidence score
- Click **"Stop Session"** when finished

### 4. View Dashboard
- Click **"Dashboard"** in the sidebar
- See today's attendance summary (Present, Late, Absent counts)
- View the 7-day attendance trend chart

### 5. Attendance History
- Click **"History"** in the sidebar
- Filter records by date range or student
- View detailed attendance entries with timestamps and confidence scores

### 6. Export Reports
- From the History page, click **"Export CSV"** or **"Export PDF"**
- Downloads the filtered attendance data in your chosen format

### 7. Calendar View
- Click **"Calendar"** in the sidebar
- Browse monthly attendance events
- Green = Present, Amber = Late
- Click any event to view the student's profile

### 8. Manage Students
- Click **"Students"** in the sidebar
- View all registered students
- Click a student to see their profile and attendance history
- Edit student details or deactivate/reactivate students
- Delete students if needed

---

## Project Structure

```
facerecognitionsystem/
├── attendance/              # Main app (all business logic)
│   ├── models.py           # Student & AttendanceRecord models
│   ├── views.py            # All view functions
│   ├── forms.py            # Registration & edit forms
│   ├── face_utils.py       # Face encoding & comparison utilities
│   ├── urls.py             # App URL routes
│   └── admin.py            # Django admin configuration
├── facerecognitionsystem/   # Django project settings
│   ├── settings.py         # Configuration
│   ├── urls.py             # Root URL routing
│   └── wsgi.py             # WSGI entry point
├── templates/               # HTML templates
│   ├── base.html           # Master layout
│   ├── attendance/         # App templates
│   └── registration/       # Auth templates
├── static/css/             # Custom CSS (dark theme)
├── media/student_faces/    # Uploaded face images
├── db.sqlite3              # SQLite database
├── manage.py               # Django management script
└── requirements.txt        # Python dependencies
```

---

## Configuration

| Setting | Value | File |
|---------|-------|------|
| Face Match Tolerance | 0.45 (lower = stricter) | `attendance/face_utils.py` |
| Frame Scan Interval | 2 seconds | `templates/attendance/mark_attendance.html` |
| Time Zone | Asia/Karachi | `facerecognitionsystem/settings.py` |
| Database | SQLite3 | `facerecognitionsystem/settings.py` |

---

## Common Issues & Solutions

| Problem | Solution |
|---------|----------|
| `dlib` won't install | Install Visual Studio Build Tools with C++ workload (Windows) or CMake (Mac/Linux) |
| Webcam not working | Allow camera access in browser settings; use HTTPS or localhost |
| Face not detected | Ensure good lighting, face the camera directly, remove obstructions |
| Low confidence matches | Re-register the student with a clearer photo in good lighting |
| "No face found in image" during registration | Make sure only one clear face is visible in the captured image |
| Port 8000 already in use | Run: `python manage.py runserver 8080` to use a different port |

---

## Important Notes

- This project uses `DEBUG = True` and is intended for **development/educational use only**
- For production deployment, update `SECRET_KEY`, set `DEBUG = False`, configure `ALLOWED_HOSTS`, and use a proper database (PostgreSQL recommended)
- The face recognition tolerance of 0.45 provides a good balance between accuracy and false positives. Lower values are stricter.
- Each student can only be marked once per day (duplicate prevention)

---

## License

This project is for educational purposes.
