"""Administrator authentication and management routes."""

import math
import re
import sqlite3
from datetime import date, datetime, timedelta
from functools import wraps
from urllib.parse import urlsplit

import click
from flask import Blueprint, abort, flash, redirect, render_template, request, session, url_for
from werkzeug.security import check_password_hash, generate_password_hash

from database.business import (
    available_doctor_slots,
    boarding_capacity_available,
    login_is_throttled,
    record_login_attempt,
    valid_time,
)
from database.db import get_db


admin_bp = Blueprint("admin", __name__, url_prefix="/admin")
EMAIL_PATTERN = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
PET_SPECIES = {"Dog", "Cat", "Bird", "Rabbit", "Other"}
BOOKING_STATUSES = {"Pending", "Confirmed", "Completed", "Cancelled"}
BOARDING_STATUSES = {"Pending", "Confirmed", "Checked in", "Checked out", "Cancelled"}
ORDER_STATUSES = {
    "Pending confirmation", "Processing", "Ready for pickup", "Shipped",
    "Completed", "Cancelled",
}


def admin_csrf_token():
    token = session.get("csrf_token")
    if not token:
        import secrets

        token = secrets.token_hex(32)
        session["csrf_token"] = token
    return token


def valid_admin_csrf():
    import secrets

    submitted = request.form.get("csrf_token", "")
    expected = session.get("csrf_token", "")
    return bool(submitted and expected and secrets.compare_digest(submitted, expected))


def admin_required(view):
    @wraps(view)
    def wrapped(*args, **kwargs):
        admin_id = session.get("admin_id")
        if not admin_id:
            flash("Administrator sign-in is required.", "error")
            return redirect(url_for("admin.login", next=request.path))
        admin = get_db().execute(
            "SELECT id, email, full_name FROM admins WHERE id = ? AND is_active = 1",
            (admin_id,),
        ).fetchone()
        if not admin:
            session.pop("admin_id", None)
            flash("Administrator access is no longer active.", "error")
            return redirect(url_for("admin.login"))
        return view(*args, **kwargs)
    return wrapped


@admin_bp.app_context_processor
def inject_admin_context():
    admin_id = session.get("admin_id")
    admin = None
    if admin_id:
        admin = get_db().execute(
            "SELECT id, email, full_name FROM admins WHERE id = ? AND is_active = 1",
            (admin_id,),
        ).fetchone()
    return {"admin_user": admin, "admin_csrf_token": admin_csrf_token}


def _integer(value, minimum=0, maximum=None):
    try:
        number = int(value)
    except (TypeError, ValueError):
        return None
    if number < minimum or (maximum is not None and number > maximum):
        return None
    return number


def _money(value):
    try:
        amount = float(value)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(amount) or amount < 0 or amount > 1_000_000:
        return None
    return round(amount, 2)


def _image_reference(value):
    value = (value or "").strip()
    if not value:
        return ""
    if value.startswith("/static/images/") and ".." not in value:
        return value
    parsed = urlsplit(value)
    if parsed.scheme == "https" and parsed.netloc and not parsed.username and not parsed.password:
        return value
    return None


@admin_bp.route("/login", methods=["GET", "POST"])
def login():
    if session.get("admin_id"):
        return redirect(url_for("admin.dashboard"))
    if request.method == "POST":
        if not valid_admin_csrf():
            abort(403)
        email = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "")
        remote_addr = request.remote_addr or ""
        db = get_db()
        if login_is_throttled(db, "admin", email, remote_addr):
            flash("Too many administrator login attempts. Try again in 15 minutes.", "error")
            return render_template("admin/login.html"), 429
        admin = db.execute(
            "SELECT * FROM admins WHERE email = ? AND is_active = 1", (email,)
        ).fetchone()
        valid = bool(admin and check_password_hash(admin["password_hash"], password))
        record_login_attempt(db, "admin", email, remote_addr, valid)
        if not valid:
            flash("Email or password is incorrect.", "error")
        else:
            session.clear()
            session["admin_id"] = admin["id"]
            session["csrf_token"] = admin_csrf_token()
            session.permanent = True
            destination = request.args.get("next", "")
            if not destination.startswith("/admin/") or destination.startswith("//"):
                destination = url_for("admin.dashboard")
            return redirect(destination)
    return render_template("admin/login.html")


@admin_bp.route("/logout", methods=["POST"])
@admin_required
def logout():
    if not valid_admin_csrf():
        abort(403)
    session.clear()
    flash("Administrator session ended.", "success")
    return redirect(url_for("admin.login"))


@admin_bp.route("/")
@admin_required
def dashboard():
    db = get_db()
    stats = {
        "customers": db.execute("SELECT COUNT(*) FROM users").fetchone()[0],
        "pets": db.execute("SELECT COUNT(*) FROM pets").fetchone()[0],
        "appointments": db.execute("SELECT COUNT(*) FROM appointments").fetchone()[0],
        "grooming": db.execute("SELECT COUNT(*) FROM grooming_bookings").fetchone()[0],
        "boarding": db.execute("SELECT COUNT(*) FROM boarding_reservations").fetchone()[0],
        "products": db.execute("SELECT COUNT(*) FROM products").fetchone()[0],
        "orders": db.execute("SELECT COUNT(*) FROM orders").fetchone()[0],
        "low_stock": db.execute(
            "SELECT COUNT(*) FROM products WHERE is_active = 1 AND stock <= low_stock_threshold"
        ).fetchone()[0],
    }
    return render_template("admin/dashboard.html", stats=stats)


@admin_bp.route("/customers")
@admin_required
def customers():
    query = request.args.get("q", "").strip()
    sql = "SELECT id, full_name, email, phone, created_at FROM users"
    params = []
    if query:
        sql += " WHERE full_name LIKE ? OR email LIKE ? OR phone LIKE ?"
        pattern = f"%{query}%"
        params.extend([pattern, pattern, pattern])
    sql += " ORDER BY full_name LIMIT 250"
    rows = get_db().execute(sql, params).fetchall()
    return render_template("admin/customers.html", customers=rows, query=query)


@admin_bp.route("/customers/<int:user_id>", methods=["GET", "POST"])
@admin_required
def customer_detail(user_id):
    db = get_db()
    customer = db.execute(
        "SELECT id, full_name, email, phone, created_at FROM users WHERE id = ?",
        (user_id,),
    ).fetchone()
    if not customer:
        abort(404)
    if request.method == "POST":
        if not valid_admin_csrf():
            abort(403)
        action = request.form.get("action")
        if action == "delete_pet":
            db.execute(
                "DELETE FROM pets WHERE id = ? AND user_id = ?",
                (request.form.get("pet_id"), user_id),
            )
            db.commit()
            flash("Customer pet removed.", "success")
        else:
            pet_id = _integer(request.form.get("pet_id"), 1) if action == "update_pet" else None
            name = request.form.get("name", "").strip()
            species = request.form.get("species", "").strip().title()
            breed = request.form.get("breed", "").strip()
            age = _integer(request.form.get("age_years"), 0, 100) if request.form.get("age_years") else None
            try:
                weight = float(request.form["weight_kg"]) if request.form.get("weight_kg") else None
            except ValueError:
                weight = -1
            if (
                not name or species not in PET_SPECIES
                or (request.form.get("age_years") and age is None)
                or (weight is not None and not 0 < weight <= 1000)
            ):
                flash("Enter valid pet details.", "error")
            elif action == "add_pet":
                db.execute(
                    "INSERT INTO pets (user_id, name, species, breed, age_years, weight_kg) VALUES (?, ?, ?, ?, ?, ?)",
                    (user_id, name, species, breed or None, age, weight),
                )
                db.commit()
                flash("Pet added to customer account.", "success")
            elif action == "update_pet" and pet_id:
                updated = db.execute(
                    """
                    UPDATE pets SET name = ?, species = ?, breed = ?,
                        age_years = ?, weight_kg = ?
                    WHERE id = ? AND user_id = ?
                    """,
                    (name, species, breed or None, age, weight, pet_id, user_id),
                )
                db.commit()
                flash("Pet updated." if updated.rowcount else "Pet not found.", "success" if updated.rowcount else "error")
            else:
                flash("Unknown pet management action.", "error")
    pets = db.execute(
        "SELECT * FROM pets WHERE user_id = ? ORDER BY name", (user_id,)
    ).fetchall()
    return render_template("admin/customer_detail.html", customer=customer, pets=pets)


@admin_bp.route("/doctors", methods=["GET", "POST"])
@admin_required
def doctors():
    db = get_db()
    if request.method == "POST":
        if not valid_admin_csrf():
            abort(403)
        action = request.form.get("action")
        doctor_id = _integer(request.form.get("doctor_id"), 1)
        try:
            if action == "save_doctor":
                name = request.form.get("full_name", "").strip()
                email = request.form.get("email", "").strip().lower()
                phone = request.form.get("phone", "").strip()
                specialty = request.form.get("specialty", "").strip()
                if len(name) < 2 or not EMAIL_PATTERN.match(email) or len(phone) < 7 or not specialty:
                    flash("Enter a valid name, email, phone and specialty.", "error")
                elif doctor_id:
                    db.execute(
                        "UPDATE doctors SET full_name = ?, email = ?, phone = ?, specialty = ? WHERE id = ?",
                        (name, email, phone, specialty, doctor_id),
                    )
                    db.commit()
                    flash("Doctor updated.", "success")
                else:
                    db.execute(
                        "INSERT INTO doctors (full_name, email, phone, specialty) VALUES (?, ?, ?, ?)",
                        (name, email, phone, specialty),
                    )
                    db.commit()
                    flash("Doctor added.", "success")
            elif action == "toggle_doctor" and doctor_id:
                db.execute(
                    "UPDATE doctors SET is_active = CASE is_active WHEN 1 THEN 0 ELSE 1 END WHERE id = ?",
                    (doctor_id,),
                )
                db.commit()
                flash("Doctor status updated.", "success")
            elif action == "add_availability" and doctor_id:
                weekday = _integer(request.form.get("weekday"), 0, 6)
                opens_at = request.form.get("opens_at", "")
                closes_at = request.form.get("closes_at", "")
                slot_minutes = _integer(request.form.get("slot_minutes"), 10, 240)
                if (
                    weekday is None or not valid_time(opens_at) or not valid_time(closes_at)
                    or opens_at >= closes_at or slot_minutes is None
                ):
                    flash("Enter a valid weekday, opening interval and slot length.", "error")
                else:
                    overlap = db.execute(
                        """
                        SELECT 1 FROM doctor_availability
                        WHERE doctor_id = ? AND weekday = ? AND is_active = 1
                          AND opens_at < ? AND closes_at > ?
                        """,
                        (doctor_id, weekday, closes_at, opens_at),
                    ).fetchone()
                    if overlap:
                        flash("Availability intervals may not overlap.", "error")
                    else:
                        db.execute(
                            """
                            INSERT INTO doctor_availability
                                (doctor_id, weekday, opens_at, closes_at, slot_minutes)
                            VALUES (?, ?, ?, ?, ?)
                            """,
                            (doctor_id, weekday, opens_at, closes_at, slot_minutes),
                        )
                        db.commit()
                        flash("Availability added.", "success")
            elif action == "remove_availability":
                db.execute(
                    "DELETE FROM doctor_availability WHERE id = ? AND doctor_id = ?",
                    (_integer(request.form.get("availability_id"), 1), doctor_id),
                )
                db.commit()
                flash("Availability removed.", "success")
            else:
                flash("Invalid doctor management action.", "error")
        except sqlite3.IntegrityError:
            db.rollback()
            flash("That doctor email or availability already exists.", "error")
        return redirect(url_for("admin.doctors"))

    doctors_list = db.execute("SELECT * FROM doctors ORDER BY full_name").fetchall()
    availability = db.execute(
        """
        SELECT a.*, d.full_name AS doctor_name FROM doctor_availability a
        JOIN doctors d ON d.id = a.doctor_id ORDER BY d.full_name, a.weekday, a.opens_at
        """
    ).fetchall()
    weekdays = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]
    return render_template(
        "admin/doctors.html", doctors=doctors_list, availability=availability,
        weekdays=weekdays,
    )


@admin_bp.route("/clinic-services", methods=["GET", "POST"])
@admin_required
def clinic_services():
    db = get_db()
    if request.method == "POST":
        if not valid_admin_csrf():
            abort(403)
        action = request.form.get("action")
        service_id = _integer(request.form.get("service_id"), 1)
        if action == "toggle" and service_id:
            db.execute(
                "UPDATE clinic_services SET is_active = 1 - is_active WHERE id = ?",
                (service_id,),
            )
            db.commit()
            flash("Clinic service status updated.", "success")
        elif action == "save":
            name = request.form.get("name", "").strip()
            description = request.form.get("description", "").strip()
            fee = _money(request.form.get("consultation_fee"))
            if not name or fee is None:
                flash("Enter a service name and valid fee.", "error")
            else:
                try:
                    if service_id:
                        db.execute(
                            "UPDATE clinic_services SET name = ?, description = ?, consultation_fee = ? WHERE id = ?",
                            (name, description, fee, service_id),
                        )
                    else:
                        db.execute(
                            "INSERT INTO clinic_services (name, description, consultation_fee) VALUES (?, ?, ?)",
                            (name, description, fee),
                        )
                    db.commit()
                    flash("Clinic service saved.", "success")
                except sqlite3.IntegrityError:
                    db.rollback()
                    flash("A clinic service with that name already exists.", "error")
        else:
            flash("Invalid clinic service action.", "error")
        return redirect(url_for("admin.clinic_services"))
    services = db.execute("SELECT * FROM clinic_services ORDER BY name").fetchall()
    return render_template("admin/clinic_services.html", services=services)


@admin_bp.route("/appointments", methods=["GET", "POST"])
@admin_required
def appointments():
    db = get_db()
    if request.method == "POST":
        if not valid_admin_csrf():
            abort(403)
        appointment_id = _integer(request.form.get("appointment_id"), 1)
        status = request.form.get("status", "")
        doctor_id = _integer(request.form.get("doctor_id"), 1)
        if not appointment_id or status not in BOOKING_STATUSES:
            flash("Choose a valid appointment and status.", "error")
        else:
            appointment = db.execute(
                "SELECT * FROM appointments WHERE id = ?", (appointment_id,)
            ).fetchone()
            if not appointment:
                abort(404)
            db.execute("BEGIN IMMEDIATE")
            effective_doctor_id = doctor_id or appointment["doctor_id"]
            if status != "Cancelled" and effective_doctor_id:
                doctor = db.execute(
                    "SELECT id FROM doctors WHERE id = ? AND is_active = 1",
                    (effective_doctor_id,),
                ).fetchone()
                free_slots = available_doctor_slots(
                    db, effective_doctor_id, appointment["appointment_date"],
                    exclude_appointment_id=appointment_id,
                )
                if not doctor or appointment["appointment_time"] not in free_slots:
                    db.rollback()
                    flash("The selected doctor is unavailable at this time.", "error")
                    return redirect(url_for("admin.appointments"))
            db.execute(
                "UPDATE appointments SET status = ?, doctor_id = COALESCE(?, doctor_id) WHERE id = ?",
                (status, doctor_id, appointment_id),
            )
            db.commit()
            flash("Appointment updated.", "success")
        return redirect(url_for("admin.appointments"))
    rows = db.execute(
        """
        SELECT a.*, u.full_name AS customer_name, p.name AS pet_name,
               d.full_name AS doctor_name
        FROM appointments a
        JOIN users u ON u.id = a.user_id
        LEFT JOIN pets p ON p.id = a.pet_id
        LEFT JOIN doctors d ON d.id = a.doctor_id
        ORDER BY a.appointment_date DESC, a.appointment_time
        """
    ).fetchall()
    doctors_list = db.execute(
        "SELECT id, full_name FROM doctors WHERE is_active = 1 ORDER BY full_name"
    ).fetchall()
    return render_template(
        "admin/appointments.html", appointments=rows, doctors=doctors_list,
        statuses=sorted(BOOKING_STATUSES),
    )


@admin_bp.route("/grooming-services", methods=["GET", "POST"])
@admin_required
def grooming_services():
    db = get_db()
    if request.method == "POST":
        if not valid_admin_csrf():
            abort(403)
        action = request.form.get("action")
        service_id = _integer(request.form.get("service_id"), 1)
        if action == "toggle" and service_id:
            db.execute(
                "UPDATE grooming_services SET is_active = 1 - is_active WHERE id = ?",
                (service_id,),
            )
            db.commit()
            flash("Grooming service status updated.", "success")
        elif action == "save":
            name = request.form.get("name", "").strip()
            description = request.form.get("description", "").strip()
            price = _money(request.form.get("price"))
            duration = _integer(request.form.get("duration_minutes"), 10, 600)
            if not name or price is None or duration is None:
                flash("Enter a package name, valid price and duration.", "error")
            else:
                try:
                    if service_id:
                        db.execute(
                            "UPDATE grooming_services SET name = ?, description = ?, price = ?, duration_minutes = ? WHERE id = ?",
                            (name, description, price, duration, service_id),
                        )
                    else:
                        db.execute(
                            "INSERT INTO grooming_services (name, description, price, duration_minutes) VALUES (?, ?, ?, ?)",
                            (name, description, price, duration),
                        )
                    db.commit()
                    flash("Grooming package saved.", "success")
                except sqlite3.IntegrityError:
                    db.rollback()
                    flash("A package with that name already exists.", "error")
        else:
            flash("Invalid grooming service action.", "error")
        return redirect(url_for("admin.grooming_services"))
    services = db.execute("SELECT * FROM grooming_services ORDER BY name").fetchall()
    return render_template("admin/grooming_services.html", services=services)


@admin_bp.route("/grooming-bookings", methods=["GET", "POST"])
@admin_required
def grooming_bookings():
    db = get_db()
    if request.method == "POST":
        if not valid_admin_csrf():
            abort(403)
        booking_id = _integer(request.form.get("booking_id"), 1)
        status = request.form.get("status", "")
        if not booking_id or status not in BOOKING_STATUSES:
            flash("Choose a valid grooming booking status.", "error")
        else:
            db.execute(
                "UPDATE grooming_bookings SET status = ? WHERE id = ?",
                (status, booking_id),
            )
            db.commit()
            flash("Grooming booking updated.", "success")
        return redirect(url_for("admin.grooming_bookings"))
    rows = db.execute(
        """
        SELECT g.*, u.full_name AS customer_name, p.name AS pet_name
        FROM grooming_bookings g JOIN users u ON u.id = g.user_id
        LEFT JOIN pets p ON p.id = g.pet_id
        ORDER BY g.booking_date DESC, g.booking_time
        """
    ).fetchall()
    return render_template(
        "admin/grooming_bookings.html", bookings=rows,
        statuses=sorted(BOOKING_STATUSES),
    )


@admin_bp.route("/boarding-facilities", methods=["GET", "POST"])
@admin_required
def boarding_facilities():
    db = get_db()
    if request.method == "POST":
        if not valid_admin_csrf():
            abort(403)
        action = request.form.get("action")
        facility_id = _integer(request.form.get("facility_id"), 1)
        if action == "toggle" and facility_id:
            db.execute(
                "UPDATE boarding_facilities SET is_active = 1 - is_active WHERE id = ?",
                (facility_id,),
            )
            db.commit()
            flash("Facility status updated.", "success")
        elif action == "save":
            name = request.form.get("name", "").strip()
            accommodation = request.form.get("accommodation_type", "").strip()
            description = request.form.get("description", "").strip()
            daily_rate = _money(request.form.get("daily_rate"))
            capacity = _integer(request.form.get("capacity"), 1, 10000)
            if not name or not accommodation or daily_rate is None or capacity is None:
                flash("Enter a name, accommodation type, non-negative rate and capacity.", "error")
            else:
                db.execute("BEGIN IMMEDIATE")
                if facility_id and not _capacity_fits_existing(db, facility_id, capacity):
                    db.rollback()
                    flash("Capacity cannot be lower than current reservations.", "error")
                else:
                    try:
                        if facility_id:
                            db.execute(
                                """
                                UPDATE boarding_facilities
                                SET name = ?, accommodation_type = ?, description = ?,
                                    daily_rate = ?, capacity = ?
                                WHERE id = ?
                                """,
                                (name, accommodation, description, daily_rate, capacity, facility_id),
                            )
                        else:
                            db.execute(
                                """
                                INSERT INTO boarding_facilities
                                    (name, accommodation_type, description, daily_rate, capacity)
                                VALUES (?, ?, ?, ?, ?)
                                """,
                                (name, accommodation, description, daily_rate, capacity),
                            )
                        db.commit()
                        flash("Boarding facility saved.", "success")
                    except sqlite3.IntegrityError:
                        db.rollback()
                        flash("A facility with that name already exists.", "error")
        else:
            flash("Invalid facility action.", "error")
        return redirect(url_for("admin.boarding_facilities"))
    facilities = db.execute("SELECT * FROM boarding_facilities ORDER BY name").fetchall()
    return render_template("admin/boarding_facilities.html", facilities=facilities)


def _capacity_fits_existing(db, facility_id, capacity):
    rows = db.execute(
        """
        SELECT check_in, check_out FROM boarding_reservations
        WHERE facility_id = ?
          AND status IN ('Pending', 'Confirmed', 'Checked in')
        """,
        (facility_id,),
    ).fetchall()
    days = set()
    for row in rows:
        try:
            start = date.fromisoformat(row["check_in"])
            end = date.fromisoformat(row["check_out"])
        except ValueError:
            return False
        while start < end:
            days.add(start.isoformat())
            start += timedelta(days=1)
    for day in days:
        occupied = db.execute(
            """
            SELECT COUNT(*) FROM boarding_reservations
            WHERE facility_id = ? AND check_in <= ? AND check_out > ?
              AND status IN ('Pending', 'Confirmed', 'Checked in')
            """,
            (facility_id, day, day),
        ).fetchone()[0]
        if occupied > capacity:
            return False
    return True


@admin_bp.route("/boarding-bookings", methods=["GET", "POST"])
@admin_required
def boarding_bookings():
    db = get_db()
    if request.method == "POST":
        if not valid_admin_csrf():
            abort(403)
        booking_id = _integer(request.form.get("booking_id"), 1)
        facility_id = _integer(request.form.get("facility_id"), 1)
        status = request.form.get("status", "")
        booking = db.execute(
            "SELECT * FROM boarding_reservations WHERE id = ?", (booking_id,)
        ).fetchone() if booking_id else None
        if not booking or status not in BOARDING_STATUSES:
            flash("Choose a valid boarding reservation and status.", "error")
        elif status in {"Pending", "Confirmed", "Checked in"} and not facility_id:
            flash("Select a facility before confirming a reservation.", "error")
        else:
            db.execute("BEGIN IMMEDIATE")
            if status in {"Pending", "Confirmed", "Checked in"} and not boarding_capacity_available(
                db, facility_id, booking["check_in"], booking["check_out"],
                exclude_reservation_id=booking_id,
            ):
                db.rollback()
                flash("The facility has insufficient capacity for those dates.", "error")
                return redirect(url_for("admin.boarding_bookings"))
            facility = db.execute(
                "SELECT * FROM boarding_facilities WHERE id = ?", (facility_id,)
            ).fetchone() if facility_id else None
            if status in {"Pending", "Confirmed", "Checked in"} and not facility:
                db.rollback()
                flash("Select a valid boarding facility.", "error")
                return redirect(url_for("admin.boarding_bookings"))
            charge = booking["estimated_charge"]
            room_type = booking["room_type"]
            if facility:
                nights = (date.fromisoformat(booking["check_out"]) - date.fromisoformat(booking["check_in"])).days
                charge = nights * facility["daily_rate"]
                room_type = facility["accommodation_type"]
            actual_check_in = booking["actual_check_in"]
            actual_check_out = booking["actual_check_out"]
            if status == "Checked in" and not actual_check_in:
                actual_check_in = datetime.now().isoformat(timespec="seconds")
            if status == "Checked out":
                actual_check_out = datetime.now().isoformat(timespec="seconds")
            db.execute(
                """
                UPDATE boarding_reservations
                SET status = ?, facility_id = COALESCE(?, facility_id),
                    room_type = ?, estimated_charge = ?,
                    actual_check_in = ?, actual_check_out = ?
                WHERE id = ?
                """,
                (
                    status, facility_id, room_type, charge,
                    actual_check_in, actual_check_out, booking_id,
                ),
            )
            db.commit()
            flash("Boarding reservation updated.", "success")
        return redirect(url_for("admin.boarding_bookings"))
    rows = db.execute(
        """
        SELECT b.*, u.full_name AS customer_name, p.name AS pet_name,
               f.name AS facility_name
        FROM boarding_reservations b JOIN users u ON u.id = b.user_id
        LEFT JOIN pets p ON p.id = b.pet_id
        LEFT JOIN boarding_facilities f ON f.id = b.facility_id
        ORDER BY b.check_in DESC
        """
    ).fetchall()
    facilities = db.execute(
        "SELECT id, name FROM boarding_facilities WHERE is_active = 1 ORDER BY name"
    ).fetchall()
    return render_template(
        "admin/boarding_bookings.html", bookings=rows, facilities=facilities,
        statuses=sorted(BOARDING_STATUSES),
    )


@admin_bp.route("/categories", methods=["GET", "POST"])
@admin_required
def categories():
    db = get_db()
    if request.method == "POST":
        if not valid_admin_csrf():
            abort(403)
        action = request.form.get("action")
        category_id = _integer(request.form.get("category_id"), 1)
        if action == "toggle" and category_id:
            db.execute(
                "UPDATE product_categories SET is_active = 1 - is_active WHERE id = ?",
                (category_id,),
            )
            db.commit()
            flash("Category status updated.", "success")
        elif action == "save":
            name = request.form.get("name", "").strip()
            if not name or len(name) > 80:
                flash("Enter a category name (maximum 80 characters).", "error")
            else:
                try:
                    if category_id:
                        db.execute(
                            "UPDATE product_categories SET name = ? WHERE id = ?",
                            (name, category_id),
                        )
                        db.execute(
                            "UPDATE products SET category = ? WHERE category_id = ?",
                            (name, category_id),
                        )
                    else:
                        db.execute(
                            "INSERT INTO product_categories (name) VALUES (?)", (name,)
                        )
                    db.commit()
                    flash("Product category saved.", "success")
                except sqlite3.IntegrityError:
                    db.rollback()
                    flash("That category name already exists.", "error")
        else:
            flash("Invalid category action.", "error")
        return redirect(url_for("admin.categories"))
    rows = db.execute(
        """
        SELECT c.*, COUNT(p.id) AS product_count FROM product_categories c
        LEFT JOIN products p ON p.category_id = c.id
        GROUP BY c.id ORDER BY c.name
        """
    ).fetchall()
    return render_template("admin/categories.html", categories=rows)


@admin_bp.route("/products", methods=["GET", "POST"])
@admin_required
def products():
    db = get_db()
    if request.method == "POST":
        if not valid_admin_csrf():
            abort(403)
        action = request.form.get("action")
        product_id = _integer(request.form.get("product_id"), 1)
        if action == "toggle" and product_id:
            db.execute(
                "UPDATE products SET is_active = 1 - is_active WHERE id = ?",
                (product_id,),
            )
            db.commit()
            flash("Product availability updated.", "success")
        elif action == "save":
            name = request.form.get("name", "").strip()
            category_id = _integer(request.form.get("category_id"), 1)
            description = request.form.get("description", "").strip()
            price = _money(request.form.get("price"))
            stock = _integer(request.form.get("stock"), 0, 1_000_000)
            threshold = _integer(request.form.get("low_stock_threshold"), 0, 1_000_000)
            image_url = _image_reference(request.form.get("image_url"))
            featured = int(request.form.get("is_featured") == "1")
            category = db.execute(
                "SELECT name FROM product_categories WHERE id = ? AND is_active = 1",
                (category_id,),
            ).fetchone()
            if (
                not name or len(name) > 150 or not category or price is None
                or stock is None or threshold is None or image_url is None
            ):
                flash("Enter valid product details, active category, price, stock and safe image URL.", "error")
            else:
                if product_id:
                    db.execute(
                        """
                        UPDATE products SET name = ?, category = ?, category_id = ?,
                            description = ?, price = ?, stock = ?, low_stock_threshold = ?,
                            image_url = ?, is_featured = ?
                        WHERE id = ?
                        """,
                        (
                            name, category["name"], category_id, description,
                            price, stock, threshold, image_url, featured, product_id,
                        ),
                    )
                else:
                    db.execute(
                        """
                        INSERT INTO products
                            (name, category, category_id, description, price, stock,
                             low_stock_threshold, image_url, is_featured)
                        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                        """,
                        (
                            name, category["name"], category_id, description,
                            price, stock, threshold, image_url, featured,
                        ),
                    )
                db.commit()
                flash("Product saved.", "success")
        else:
            flash("Invalid product action.", "error")
        return redirect(url_for("admin.products"))
    products_list = db.execute(
        """
        SELECT p.*, c.name AS category_name FROM products p
        LEFT JOIN product_categories c ON c.id = p.category_id
        ORDER BY p.name
        """
    ).fetchall()
    categories_list = db.execute(
        "SELECT id, name FROM product_categories WHERE is_active = 1 ORDER BY name"
    ).fetchall()
    return render_template(
        "admin/products.html", products=products_list, categories=categories_list
    )


@admin_bp.route("/orders", methods=["GET", "POST"])
@admin_required
def orders():
    db = get_db()
    if request.method == "POST":
        if not valid_admin_csrf():
            abort(403)
        order_id = _integer(request.form.get("order_id"), 1)
        status = request.form.get("status", "")
        if not order_id or status not in ORDER_STATUSES:
            flash("Choose a valid order status.", "error")
        else:
            db.execute("BEGIN IMMEDIATE")
            order = db.execute(
                "SELECT * FROM orders WHERE id = ?", (order_id,)
            ).fetchone()
            if not order:
                db.rollback()
                abort(404)
            items = db.execute(
                "SELECT product_id, quantity FROM order_items WHERE order_id = ?",
                (order_id,),
            ).fetchall()
            if status == "Cancelled" and order["status"] != "Cancelled" and not order["inventory_restocked"]:
                for item in items:
                    if item["product_id"]:
                        db.execute(
                            "UPDATE products SET stock = stock + ? WHERE id = ?",
                            (item["quantity"], item["product_id"]),
                        )
                restocked = 1
            elif order["status"] == "Cancelled" and status != "Cancelled" and order["inventory_restocked"]:
                can_reactivate = True
                for item in items:
                    if item["product_id"]:
                        updated = db.execute(
                            "UPDATE products SET stock = stock - ? WHERE id = ? AND stock >= ?",
                            (item["quantity"], item["product_id"], item["quantity"]),
                        )
                        can_reactivate = can_reactivate and updated.rowcount == 1
                if not can_reactivate:
                    db.rollback()
                    flash("Insufficient stock to reopen this cancelled order.", "error")
                    return redirect(url_for("admin.orders"))
                restocked = 0
            else:
                restocked = order["inventory_restocked"]
            db.execute(
                "UPDATE orders SET status = ?, inventory_restocked = ? WHERE id = ?",
                (status, restocked, order_id),
            )
            db.commit()
            flash("Order status updated.", "success")
        return redirect(url_for("admin.orders"))
    rows = db.execute(
        """
        SELECT o.*, u.full_name AS customer_name, u.email AS customer_email
        FROM orders o JOIN users u ON u.id = o.user_id
        ORDER BY o.created_at DESC
        """
    ).fetchall()
    return render_template(
        "admin/orders.html", orders=rows, statuses=sorted(ORDER_STATUSES)
    )


def register_admin_cli(app):
    @app.cli.command("provision-admin")
    def provision_admin():
        """Create an administrator using hidden interactive prompts."""
        email = click.prompt("Administrator email").strip().lower()
        full_name = click.prompt("Administrator full name").strip()
        password = click.prompt(
            "Administrator password", hide_input=True, confirmation_prompt=True
        )
        if not EMAIL_PATTERN.match(email) or len(full_name) < 2:
            raise click.ClickException("Enter a valid email address and full name.")
        if len(password) < 12 or len(password) > 128:
            raise click.ClickException("Administrator password must be 12-128 characters.")
        db = get_db()
        try:
            db.execute(
                "INSERT INTO admins (email, full_name, password_hash) VALUES (?, ?, ?)",
                (email, full_name, generate_password_hash(password)),
            )
            db.commit()
        except sqlite3.IntegrityError as exc:
            db.rollback()
            raise click.ClickException("An administrator with that email already exists.") from exc
        click.echo(f"Administrator provisioned: {email}")
