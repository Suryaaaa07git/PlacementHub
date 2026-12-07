
import os
import mysql.connector

from dotenv import load_dotenv
from flask import Flask, jsonify, render_template, request, redirect, url_for, session, flash
from werkzeug.security import generate_password_hash, check_password_hash
from functools import wraps

load_dotenv()

app = Flask(__name__)

app.secret_key = os.getenv("SECRET_KEY")


def get_db_connection():
    return mysql.connector.connect(
        host=os.getenv("MYSQL_HOST"),
        port=int(os.getenv("MYSQL_PORT", "4000")),
        user=os.getenv("MYSQL_USER"),
        password=os.getenv("MYSQL_PASSWORD"),
        database=os.getenv("MYSQL_DATABASE"),
        ssl_ca=None,
        ssl_verify_cert=False
    )


def login_required(route_function):
    @wraps(route_function)
    def wrapper(*args, **kwargs):
        if "user_id" not in session:
            return redirect(url_for("login"))

        return route_function(*args, **kwargs)

    return wrapper


@app.route("/")
def home():
    if "user_id" in session:
        return render_template("index.html")

    return redirect(url_for("login"))


@app.route("/jobs")
def get_jobs():
    conn = get_db_connection()
    cursor = conn.cursor(dictionary=True)

    cursor.execute("""
        SELECT
            jobs.job_id,
            jobs.job_title,
            jobs.job_description,
            jobs.eligibility_cgpa,
            jobs.salary_lpa,
            jobs.job_location,
            jobs.application_deadline,
            companies.company_name
        FROM jobs
        JOIN companies
        ON jobs.company_id = companies.company_id
    """)

    jobs = cursor.fetchall()

    cursor.close()
    conn.close()

    return jsonify(jobs)


@app.route("/register", methods=["GET", "POST"])
def register():
    if request.method == "POST":
        full_name = request.form.get("full_name", "").strip()
        email = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "")
        branch = request.form.get("branch", "").strip()
        cgpa = request.form.get("cgpa", "")
        graduation_year = request.form.get("graduation_year", "")

        if not all([full_name, email, password, branch, cgpa, graduation_year]):
            flash("Please fill in all fields.")
            return redirect(url_for("register"))

        if len(password) < 8:
            flash("Password must be at least 8 characters long.")
            return redirect(url_for("register"))

        try:
            cgpa_value = float(cgpa)
            year_value = int(graduation_year)

            if not 0 <= cgpa_value <= 10:
                flash("CGPA must be between 0 and 10.")
                return redirect(url_for("register"))

        except ValueError:
            flash("Please enter a valid CGPA and graduation year.")
            return redirect(url_for("register"))

        password_hash = generate_password_hash(password)

        conn = get_db_connection()
        cursor = conn.cursor()

        try:
            cursor.execute("""
                INSERT INTO users
                (full_name, email, password_hash, branch, cgpa, graduation_year)
                VALUES (%s, %s, %s, %s, %s, %s)
            """, (
                full_name,
                email,
                password_hash,
                branch,
                cgpa_value,
                year_value
            ))

            conn.commit()

            flash("Registration successful! Please log in.")
            return redirect(url_for("login"))

        except mysql.connector.IntegrityError:
            flash("This email is already registered.")
            return redirect(url_for("register"))

        finally:
            cursor.close()
            conn.close()

    return render_template("register.html")


@app.route("/apply/<int:job_id>", methods=["POST"])
@login_required
def apply_job(job_id):
    user_id = session["user_id"]

    conn = get_db_connection()
    cursor = conn.cursor()

    try:
        # Check whether the job exists
        cursor.execute(
            "SELECT job_id FROM jobs WHERE job_id = %s",
            (job_id,)
        )

        job = cursor.fetchone()

        if not job:
            flash("This job does not exist.")
            return redirect(url_for("home"))

        # Insert the student's application
        cursor.execute("""
            INSERT INTO applications (user_id, job_id)
            VALUES (%s, %s)
        """, (user_id, job_id))

        conn.commit()

        flash("Application submitted successfully!")

    except mysql.connector.IntegrityError:
        conn.rollback()
        flash("You have already applied for this job.")

    finally:
        cursor.close()
        conn.close()

    return redirect(url_for("my_applications"))
def admin_required(route_function):
    @wraps(route_function)
    def wrapper(*args, **kwargs):
        if "user_id" not in session:
            return redirect(url_for("login"))

        if session.get("role") != "admin":
            flash("Access denied. Admin privileges required.", "error")
            return redirect(url_for("student_dashboard"))

        return route_function(*args, **kwargs)

    return wrapper

@app.route("/my-applications")
@login_required
def my_applications():
    conn = get_db_connection()
    cursor = conn.cursor(dictionary=True)

    cursor.execute("""
        SELECT
            applications.application_id,
            applications.application_date,
            applications.status,
            jobs.job_title,
            jobs.job_location,
            jobs.salary_lpa,
            companies.company_name
        FROM applications
        JOIN jobs ON applications.job_id = jobs.job_id
        JOIN companies ON jobs.company_id = companies.company_id
        WHERE applications.user_id = %s
        ORDER BY applications.application_date DESC
    """, (session["user_id"],))

    applications = cursor.fetchall()

    cursor.close()
    conn.close()

    return render_template(
        "my_applications.html",
        applications=applications
    )

@app.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        email = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "")

        conn = get_db_connection()
        cursor = conn.cursor(dictionary=True)

        cursor.execute(
            "SELECT * FROM users WHERE email = %s",
            (email,)
        )

        user = cursor.fetchone()

        cursor.close()
        conn.close()

        if user and check_password_hash(user["password_hash"], password):
            session.clear()
            session["user_id"] = user["user_id"]
            session["full_name"] = user["full_name"]
            session["role"] = user["role"]

            if session["role"] == "admin":
                return redirect(url_for("admin_dashboard"))
            else:
                return redirect(url_for("student_dashboard"))
        flash("Invalid email or password.")

    return render_template("login.html")


@app.route("/student-dashboard")
@login_required
def student_dashboard():
    conn = get_db_connection()
    cursor = conn.cursor(dictionary=True)

    cursor.execute("""
        SELECT
            user_id,
            full_name,
            email,
            branch,
            cgpa,
            graduation_year
        FROM users
        WHERE user_id = %s
    """, (session["user_id"],))

    student = cursor.fetchone()

    cursor.close()
    conn.close()

    if not student:
        session.clear()
        flash("Student account not found. Please log in again.")
        return redirect(url_for("login"))

    return render_template(
        "student_dashboard.html",
        student=student
    )

@app.route("/logout")
def logout():
    session.clear()
    flash("You have been logged out.")
    return redirect(url_for("login"))
@app.route("/admin-dashboard")
@admin_required
def admin_dashboard():
    conn = get_db_connection()
    cursor = conn.cursor(dictionary=True)

    cursor.execute("SELECT COUNT(*) AS total_users FROM users")
    total_users = cursor.fetchone()["total_users"]

    cursor.execute("SELECT COUNT(*) AS total_companies FROM companies")
    total_companies = cursor.fetchone()["total_companies"]

    cursor.execute("SELECT COUNT(*) AS total_jobs FROM jobs")
    total_jobs = cursor.fetchone()["total_jobs"]

    cursor.execute("SELECT COUNT(*) AS total_applications FROM applications")
    total_applications = cursor.fetchone()["total_applications"]

    cursor.execute("""
        SELECT
            applications.application_id,
            users.full_name AS student_name,
            companies.company_name,
            jobs.job_title,
            applications.status,
            applications.application_date
        FROM applications
        JOIN users ON applications.user_id = users.user_id
        JOIN jobs ON applications.job_id = jobs.job_id
        JOIN companies ON jobs.company_id = companies.company_id
        ORDER BY applications.application_date DESC
        LIMIT 10
    """)

    recent_applications = cursor.fetchall()

    cursor.close()
    conn.close()

    return render_template(
        "admin_dashboard.html",
        total_users=total_users,
        total_companies=total_companies,
        total_jobs=total_jobs,
        total_applications=total_applications,
        recent_applications=recent_applications
    )

@app.route("/admin/update-application/<int:application_id>", methods=["POST"])
@admin_required
def update_application_status(application_id):
    new_status = request.form.get("status")

    allowed_statuses = ["Pending", "Shortlisted", "Rejected", "Selected"]

    if new_status not in allowed_statuses:
        flash("Invalid application status.", "error")
        return redirect(url_for("admin_dashboard"))

    conn = get_db_connection()
    cursor = conn.cursor()

    cursor.execute(
        "UPDATE applications SET status = %s WHERE application_id = %s",
        (new_status, application_id)
    )

    conn.commit()

    if cursor.rowcount > 0:
        flash("Application status updated successfully!", "success")
    else:
        flash("Application not found.", "error")

    cursor.close()
    conn.close()

    return redirect(url_for("admin_dashboard"))
@app.route("/admin/jobs", methods=["GET", "POST"])
@admin_required
def manage_jobs():
    conn = get_db_connection()
    cursor = conn.cursor(dictionary=True)

    if request.method == "POST":
        company_id = request.form.get("company_id")
        job_title = request.form.get("job_title")
        job_description = request.form.get("job_description")
        eligibility_cgpa = request.form.get("eligibility_cgpa")
        salary_lpa = request.form.get("salary_lpa")
        job_location = request.form.get("job_location")
        application_deadline = request.form.get("application_deadline")

        cursor.execute("""
            INSERT INTO jobs (
                company_id, job_title, job_description,
                eligibility_cgpa, salary_lpa, job_location,
                application_deadline
            )
            VALUES (%s, %s, %s, %s, %s, %s, %s)
        """, (
            company_id, job_title, job_description,
            eligibility_cgpa, salary_lpa, job_location,
            application_deadline
        ))

        conn.commit()
        flash("New job added successfully!", "success")

        cursor.close()
        conn.close()

        return redirect(url_for("manage_jobs"))

    cursor.execute("SELECT * FROM companies ORDER BY company_name")
    companies = cursor.fetchall()

    cursor.execute("""
        SELECT jobs.*, companies.company_name
        FROM jobs
        JOIN companies ON jobs.company_id = companies.company_id
        ORDER BY jobs.created_at DESC
    """)
    jobs = cursor.fetchall()

    cursor.close()
    conn.close()

    return render_template(
        "admin_jobs.html",
        companies=companies,
        jobs=jobs
    )
@app.route("/admin/delete-job/<int:job_id>", methods=["POST"])
@admin_required
def delete_job(job_id):
    conn = get_db_connection()
    cursor = conn.cursor()

    try:
        cursor.execute(
            "DELETE FROM jobs WHERE job_id = %s",
            (job_id,)
        )
        conn.commit()

        if cursor.rowcount > 0:
            flash("Job deleted successfully!", "success")
        else:
            flash("Job not found.", "error")

    except mysql.connector.IntegrityError:
        conn.rollback()
        flash(
            "Cannot delete this job because students have already applied.",
            "error"
        )

    finally:
        cursor.close()
        conn.close()

    return redirect(url_for("manage_jobs"))

@app.route("/admin/edit-job/<int:job_id>", methods=["GET", "POST"])
@admin_required
def edit_job(job_id):
    conn = get_db_connection()
    cursor = conn.cursor(dictionary=True)

    if request.method == "POST":
        company_id = request.form.get("company_id")
        job_title = request.form.get("job_title")
        job_description = request.form.get("job_description")
        eligibility_cgpa = request.form.get("eligibility_cgpa")
        salary_lpa = request.form.get("salary_lpa")
        job_location = request.form.get("job_location")
        application_deadline = request.form.get("application_deadline")

        cursor.execute("""
            UPDATE jobs
            SET company_id = %s,
                job_title = %s,
                job_description = %s,
                eligibility_cgpa = %s,
                salary_lpa = %s,
                job_location = %s,
                application_deadline = %s
            WHERE job_id = %s
        """, (
            company_id,
            job_title,
            job_description,
            eligibility_cgpa,
            salary_lpa,
            job_location,
            application_deadline,
            job_id
        ))

        conn.commit()
        cursor.close()
        conn.close()

        flash("Job updated successfully!", "success")
        return redirect(url_for("manage_jobs"))

    cursor.execute("SELECT * FROM jobs WHERE job_id = %s", (job_id,))
    job = cursor.fetchone()

    cursor.execute("SELECT * FROM companies ORDER BY company_name")
    companies = cursor.fetchall()

    cursor.close()
    conn.close()

    if not job:
        flash("Job not found.", "error")
        return redirect(url_for("manage_jobs"))

    return render_template("edit_job.html", job=job, companies=companies)

if __name__ == "__main__":
    app.run(debug=True)
