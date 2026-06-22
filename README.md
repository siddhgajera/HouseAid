# 🏠 HouseAid - Aid for all your household needs

A comprehensive Progressive Web Application (PWA) connecting household service seekers with professional service providers.

## 🚀 Tech Stack

- **Frontend**: HTML5, TailwindCSS, HTMX, Minimal JavaScript
- **Backend**: Django 5.0 (Python)
- **Database**: Supabase (PostgreSQL)
- **Real-time**: Django Channels, Redis
- **Payment**: Razorpay, Stripe
- **Notifications**: Twilio (SMS), Email

## 📋 Features

### Customer Module
- Registration & Login
- Service Search & Filtering
- Booking & Scheduling
- Payment Integration (UPI/Cards/Wallets/COD)
- Real-time Notifications
- Ratings & Reviews

### Service Provider Module
- KYC Verification
- Profile & Availability Management
- Booking Request Handling
- Earnings Tracking
- Calendar Management

### Admin Module
- User & Provider Management
- Booking Oversight
- Payment & Transaction Handling
- Analytics & Reports
- Dispute Resolution


## 🛠️ Installation

### Prerequisites
- Python 3.11+
- Supabase Account (PostgreSQL Database)
- Redis Server
- Node.js (for TailwindCSS compilation)

### Setup Steps

1. **Clone the repository**
```bash
git clone <repository-url>
cd houseaid
```

2. **Create virtual environment**
```bash
python -m venv venv
# Windows
venv\Scripts\activate
# Linux/Mac
source venv/bin/activate
```

3. **Install dependencies**
```bash
pip install -r requirements.txt
```

4. **Configure environment variables**
```bash
copy .env.example .env
# Edit .env with your configuration
```

5. **Setup Database (Supabase)**
Create a database in your Supabase project, then add your `DATABASE_URL` (or PostgreSQL connection details) to the `.env` file.

6. **Run migrations**
```bash
python manage.py makemigrations
python manage.py migrate
```

7. **Create superuser**
```bash
python manage.py createsuperuser
```

8. **Install TailwindCSS (for development)**
```bash
npm install -D tailwindcss
npx tailwindcss init
```

9. **Run development server**
```bash
python manage.py runserver
```

10. **Run Celery (for background tasks)**
```bash
celery -A houseaid worker -l info
celery -A houseaid beat -l info
```

## 📁 Project Structure

```
houseaid/
├── houseaid/               # Project settings
├── users/                  # User authentication
├── customers/              # Customer module
├── providers/              # Service provider module
├── bookings/               # Booking system
├── payments/               # Payment integration
├── admin_panel/            # Admin module
├── notifications/          # Notification system
├── static/                 # Static files
├── media/                  # User uploads
├── templates/              # HTML templates
└── manage.py
```

## 🌐 PWA Features

- Installable on mobile/desktop
- Offline capability
- Push notifications
- Fast loading with service workers

## 📱 Contact

**Developer**: Roll No. 222301607
**Institution**: IMCA
**Project Year**: 2025

## 📄 License

This project is for academic purposes (Final Year Project).
