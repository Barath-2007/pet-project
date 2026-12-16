document.addEventListener("DOMContentLoaded", () => {
    const doctor = document.getElementById("doctor-select");
    const day = document.getElementById("appointment-date");
    const slot = document.getElementById("appointment-time");
    const message = document.getElementById("availability-message");

    if (!doctor || !day || !slot || !message) return;

    const refreshSlots = async () => {
        slot.replaceChildren(new Option("Loading available times…", ""));
        slot.disabled = true;
        if (!doctor.value || !day.value) {
            slot.replaceChildren(new Option("Choose doctor and date first", ""));
            message.textContent = "";
            return;
        }
        try {
            const query = new URLSearchParams({ doctor_id: doctor.value, date: day.value });
            const response = await fetch(`/clinic-availability?${query}`, {
                headers: { Accept: "application/json" },
            });
            if (!response.ok) throw new Error("Unable to load availability.");
            const data = await response.json();
            slot.replaceChildren(new Option("Select a time", ""));
            data.slots.forEach((value) => slot.add(new Option(value, value)));
            slot.disabled = data.slots.length === 0;
            message.textContent = data.slots.length
                ? `${data.slots.length} available time slot(s)`
                : "No available times for this doctor on that date.";
        } catch (error) {
            slot.replaceChildren(new Option("Availability unavailable", ""));
            message.textContent = error.message;
        }
    };

    doctor.addEventListener("change", refreshSlots);
    day.addEventListener("change", refreshSlots);
});
