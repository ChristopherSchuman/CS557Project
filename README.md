# Help-Desk Hub

## Project Overview

Help-Desk Hub is an IT support ticket management system developed as part of the COMPSCI 557 Database Systems group project at the University of Wisconsin–Milwaukee.

The application allows customers to create and track support tickets and technicians to manage, assign, update, and resolve tickets.

## Team Members — Group 5

- Isabella Switalski
- Christopher Schuman
- Hepsiba Madireddy
- Tyler Neitman
- Yuan Gao

## Technologies Used

- Python
- Django
- MySQL
- HTML
- CSS
- JavaScript
- Git and GitHub

## Main Features

- User registration and authentication
- Role-based access for customers and technicians
- Ticket creation, assignment, and resolution
- Ticket priority and status management
- Search and filtering
- Ticket comments and status history
- Dashboard and performance reports

## Database Design

The application uses five main relational database tables:

- Users
- Categories
- Tickets
- Ticket_Comments
- Status_History

Primary and foreign keys are used to maintain relationships and data integrity.

## Installation and Setup

### 1. Prerequisites

Make sure the following software is installed:

- Python 3.12 or later
- MySQL Server
- Git
- pip
- MySQL client development libraries and pkg-config
  (if required for mysqlclient installation)

### 2. Clone the Repository

```bash
git clone https://github.com/ChristopherSchuman/CS557Project.git
cd CS557Project
```

### 3. Create a Virtual Environment

```bash
python3 -m venv .venv
```

Activate the virtual environment.

macOS/Linux:

```bash
source .venv/bin/activate
```

Windows:

```bash
.venv\Scripts\activate
```

### 4. Install Dependencies

```bash
python -m pip install -r requirements.txt
```

### 5. Configure MySQL Database

Make sure the MySQL server is running.

Log in to MySQL:

```bash
mysql -u root -p
```

Create the database and database user:

```sql
CREATE DATABASE helpdesk_db
CHARACTER SET utf8mb4;

CREATE USER 'helpdesk_user'@'localhost'
IDENTIFIED BY 'your_password';

GRANT ALL PRIVILEGES ON helpdesk_db.*
TO 'helpdesk_user'@'localhost';

EXIT;
```

Replace `your_password` with a password of your choice.

If the database and user already exist, reuse them instead of creating them again.

### 6. Configure the Database Password

The application reads the database password from an environment variable.

macOS/Linux (Bash):

```bash
read -s -p "MySQL password: " HELPDESK_DB_PASSWORD
export HELPDESK_DB_PASSWORD
```

macOS (Zsh):

```bash
read -s "HELPDESK_DB_PASSWORD?MySQL password: "
export HELPDESK_DB_PASSWORD
```

Windows (PowerShell):

```powershell
$env:HELPDESK_DB_PASSWORD = "your_password"
```

Use the same password that was configured for the MySQL database user.
The HELPDESK_DB_PASSWORD environment variable must be set
again when opening a new terminal session.
Do not commit your database password to GitHub.

### 7. Apply Database Migrations

```bash
python manage.py migrate
```

This creates the required database tables.

### 8. Create Demo Data

Run the following command:

```bash
python manage.py seed_helpdesk
```

This command creates six ticket categories and two demo accounts.

#### Demo Login Credentials

| Role | Username | Password |
|---|---|---|
| Technician | technician1 | HelpDesk!tech |
| Help Desk Customer | customer1 | HelpDesk!user |

These accounts are provided for local demonstration and testing only.

#### Default Ticket Categories

- Hardware
- Software
- Network
- Account_Access
- Printer
- Other

If the demo accounts already exist, this command will not
reset their passwords or create duplicate accounts.

### 9. Run the Application

```bash
python manage.py runserver
```

Open the following URL in your browser:

http://127.0.0.1:8000/

## Application Usage

### Help Desk Customer

- Register or log in.
- Create a support ticket.
- Track ticket status.
- Add comments and view responses.

### Technician

- Log in as a technician.
- View and assign tickets.
- Update ticket priority and status.
- Respond to customer comments.
- View dashboard statistics and reports.

## Database Verification

To access the MySQL database:

```bash
mysql -u helpdesk_user -p helpdesk_db
```

Example SQL queries:

```sql
SHOW TABLES;

SELECT Id, Username, Role FROM Users;

SELECT id, Title, Priority, Status FROM Tickets;

SELECT Status, COUNT(*) AS Total
FROM Tickets
GROUP BY Status;
```

## Source Code

https://github.com/ChristopherSchuman/CS557Project

## Course Information

University of Wisconsin–Milwaukee

COMPSCI 557 — Database Systems

Group 5 — Fall 2026
