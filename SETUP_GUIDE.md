# 🚀 HouseAid Setup Guide

## Step-by-Step Installation Instructions

### 1️⃣ Install Python Dependencies

Open PowerShell/Command Prompt in the project directory and run:

```powershell
# Create virtual environment
python -m venv venv

# Activate virtual environment (Windows)
.\venv\Scripts\activate

# Install all Python packages
pip install -r requirements.txt
```

### 2️⃣ Install MySQL

1. Download MySQL 8.0+ from: https://dev.mysql.com/downloads/installer/
2. Install and set up MySQL Server
3. Remember your root password
4. Open MySQL Command Line Client or MySQL Workbench

```sql
-- Create database
CREATE DATABASE houseaid_db CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;

-- Create a dedicated user (optional but recommended)
CREATE USER 'houseaid_user'@'localhost' IDENTIFIED BY 'your_password';
GRANT ALL PRIVILEGES ON houseaid_db.* TO 'houseaid_user'@'localhost';
FLUSH PRIVILEGES;
```

### 3️⃣ Install Redis (for real-time features)

**Windows:**
1. Download Redis from: https://github.com/microsoftarchive/redis/releases
2. Install and run Redis server
3. Or use WSL: `sudo apt-get install redis-server`

**Check if Redis is running:**
```powershell
redis-cli ping
# Should return: PONG
```

### 4️⃣ Install Node.js and TailwindCSS

1. Download Node.js from: https://nodejs.org/ (LTS version)
2. Install Node.js
3. In project directory, run:

```powershell
# Install TailwindCSS and dependencies
npm install

# This will install:
# - tailwindcss
# - autoprefixer
# - postcss
```

### 5️⃣ Configure Environment Variables

1. Copy `.env.example` to `.env`:
```powershell
copy .env.example .env
```

2. Edit `.env` file with your settings:
```
SECRET_KEY=your-generated-secret-key
DEBUG=True
ALLOWED_HOSTS=localhost,127.0.0.1

DB_NAME=houseaid_db
DB_USER=root
DB_PASSWORD=your-mysql-password
DB_HOST=localhost
DB_PORT=3306
```

**Generate a Django secret key:**
```python
python -c "from django.core.management.utils import get_random_secret_key; print(get_random_secret_key())"
```

### 6️⃣ Create Django Project Structure

```powershell
# Create Django project
django-admin startproject houseaid .

# Create Django apps
python manage.py startapp users
python manage.py startapp customers
python manage.py startapp providers
python manage.py startapp bookings
python manage.py startapp payments
python manage.py startapp admin_panel
python manage.py startapp notifications
```

### 7️⃣ Run Database Migrations

```powershell
# Create migrations
python manage.py makemigrations

# Apply migrations
python manage.py migrate
```

### 8️⃣ Create Superuser (Admin)

```powershell
python manage.py createsuperuser
# Enter username, email, and password
```

### 9️⃣ Create Required Directories

```powershell
# Create directories for static files and media
mkdir static\src
mkdir static\dist
mkdir media
mkdir templates
```

### 🔟 Run Development Servers

**Terminal 1 - Django Server:**
```powershell
python manage.py runserver
```

**Terminal 2 - TailwindCSS Compiler (auto-watch):**
```powershell
npm run dev
```

**Terminal 3 - Celery Worker (for background tasks):**
```powershell
celery -A houseaid worker -l info
```

**Terminal 4 - Celery Beat (for scheduled tasks):**
```powershell
celery -A houseaid beat -l info
```

### ✅ Access the Application

- **Frontend**: http://localhost:8000
- **Admin Panel**: http://localhost:8000/admin
- **API Endpoints**: http://localhost:8000/api

---

## 📦 VS Code Extensions (Recommended)

Install these extensions for better development experience:

1. **Python** (ms-python.python)
2. **Pylance** (ms-python.vscode-pylance)
3. **Django** (batisteo.vscode-django)
4. **Tailwind CSS IntelliSense** (bradlc.vscode-tailwindcss)
5. **HTMX Attributes** (otovo-oss.htmx-tags)
6. **HTML CSS Support** (ecmel.vscode-html-css)
7. **Auto Rename Tag** (formulahendry.auto-rename-tag)
8. **Prettier** (esbenp.prettier-vscode)
9. **GitLens** (eamodio.gitlens)
10. **MySQL** (cweijan.vscode-mysql-client2)

### Install extensions via command:
```
code --install-extension ms-python.python
code --install-extension ms-python.vscode-pylance
code --install-extension batisteo.vscode-django
code --install-extension bradlc.vscode-tailwindcss
code --install-extension otovo-oss.htmx-tags
code --install-extension ecmel.vscode-html-css
code --install-extension formulahendry.auto-rename-tag
code --install-extension esbenp.prettier-vscode
code --install-extension eamodio.gitlens
code --install-extension cweijan.vscode-mysql-client2
```

---

## 🐛 Troubleshooting

### MySQL Connection Error
```
Error: Can't connect to MySQL server
```
**Solution**: Make sure MySQL service is running in Windows Services.

### Redis Connection Error
```
Error: Error 10061 connecting to localhost:6379. Connection refused.
```
**Solution**: Start Redis server or install it.

### TailwindCSS not compiling
```
Error: Cannot find module 'tailwindcss'
```
**Solution**: Run `npm install` again.

### Module not found errors
```
ModuleNotFoundError: No module named 'django'
```
**Solution**: Make sure virtual environment is activated and run `pip install -r requirements.txt`.

---

## 📞 Need Help?

Check the main README.md or consult Django documentation:
- Django Docs: https://docs.djangoproject.com/
- TailwindCSS Docs: https://tailwindcss.com/docs
- HTMX Docs: https://htmx.org/docs/

Good luck with your project! 🚀
